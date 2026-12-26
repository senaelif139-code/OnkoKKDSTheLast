"""HTTP katmanı: hekim ve hasta sayfaları. İş kuralları services.py içindedir."""

from __future__ import annotations

import hmac
import json
import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from .kamu import kamu_sonucu, vaka_bul, vaka_degerlendir
from .models import AccessCode, Doctor, HekimKarari, Patient
from .services import (
    DomainError,
    active_access_code_by_id,
    active_code,
    as_utc,
    audit,
    authenticate_access_code,
    authenticate_doctor,
    create_patient,
    get_patient_for_doctor,
    list_patients,
    reissue_code,
    reveal_active_code,
)

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
router = APIRouter()

RATE_LIMIT_MSG = "Çok fazla deneme yapıldı. Lütfen birkaç dakika sonra tekrar deneyin."
DOCTOR_LOGIN_ERROR = "E-posta veya parola hatalı."
PATIENT_LOGIN_ERROR = "Kod geçersiz, süresi dolmuş ya da iptal edilmiş olabilir."


class LoginRequired(Exception):
    """Oturum yok ya da geçersiz. role değeri 'doctor' veya 'patient' olur."""

    def __init__(self, role: str) -> None:
        super().__init__(role)
        self.role = role


async def login_required_handler(request: Request, exc: LoginRequired) -> RedirectResponse:
    target = "/doktor/giris" if exc.role == "doctor" else "/hasta/giris"
    return RedirectResponse(target, status_code=303)


def get_db(request: Request) -> Iterator[Session]:
    db: Session = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


# --- CSRF ------------------------------------------------------------------


def get_csrf(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


def check_csrf(request: Request, submitted: str) -> None:
    expected = request.session.get("csrf")
    if not expected or not hmac.compare_digest(
        expected.encode("utf-8"), (submitted or "").encode("utf-8")
    ):
        raise HTTPException(
            status_code=403,
            detail="Form süresi dolmuş olabilir. Sayfayı yenileyip tekrar deneyin.",
        )


# --- Yardımcılar -----------------------------------------------------------


def render(
    request: Request,
    name: str,
    context: dict[str, Any] | None = None,
    status_code: int = 200,
    no_store: bool = False,
) -> HTMLResponse:
    ctx: dict[str, Any] = {"csrf": get_csrf(request)}
    ctx.update(context or {})
    response = templates.TemplateResponse(request, name, ctx, status_code=status_code)
    if no_store:
        # Erişim kodu içeren sayfalar tarayıcı önbelleğine alınmaz.
        response.headers["Cache-Control"] = "no-store"
    return response


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "bilinmiyor"


def fmt_date(value: Any) -> str:
    return as_utc(value).strftime("%d.%m.%Y")


def current_doctor(request: Request, db: Session = Depends(get_db)) -> Doctor:
    doctor_id = request.session.get("doctor_id")
    doctor = db.get(Doctor, doctor_id) if isinstance(doctor_id, int) else None
    if doctor is None:
        request.session.pop("doctor_id", None)
        raise LoginRequired("doctor")
    return doctor


def current_patient(request: Request, db: Session = Depends(get_db)) -> AccessCode:
    access_code_id = request.session.get("access_code_id")
    code_row = (
        active_access_code_by_id(db, access_code_id) if isinstance(access_code_id, int) else None
    )
    if code_row is None:
        request.session.pop("access_code_id", None)
        raise LoginRequired("patient")
    return code_row


def _owned_patient(db: Session, doctor: Doctor, patient_id: int) -> Patient:
    patient = get_patient_for_doctor(db, doctor, patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Hasta bulunamadı.")
    return patient


def _patient_rows(db: Session, doctor: Doctor) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for patient in list_patients(db, doctor):
        code_row = active_code(db, patient)
        rows.append(
            {
                "id": patient.id,
                "name": patient.display_name,
                "expires": fmt_date(code_row.expires_at) if code_row else None,
            }
        )
    return rows


def _detail_context(db: Session, patient: Patient, **extra: Any) -> dict[str, Any]:
    code_row = active_code(db, patient)
    ctx: dict[str, Any] = {
        "patient": patient,
        "has_active": code_row is not None,
        "active_expires": fmt_date(code_row.expires_at) if code_row else None,
        "code": None,
        "message": None,
        "error": None,
    }
    ctx.update(extra)
    return ctx


# --- Genel ------------------------------------------------------------------


@router.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return render(request, "index.html")


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots_txt() -> PlainTextResponse:
    return PlainTextResponse("User-agent: *\nDisallow: /\n")


# --- Hekim ------------------------------------------------------------------


@router.get("/doktor/giris", response_class=HTMLResponse)
def doctor_login_form(request: Request) -> HTMLResponse:
    return render(request, "doctor_login.html")


@router.post("/doktor/giris", response_model=None)
def doctor_login(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    csrf_field: str = Form("", alias="csrf_token"),
    db: Session = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    check_csrf(request, csrf_field)
    if not request.app.state.doctor_limiter.hit(client_ip(request)):
        return render(
            request, "doctor_login.html", {"error": RATE_LIMIT_MSG, "email": email}, status_code=429
        )
    doctor = authenticate_doctor(db, email, password)
    if doctor is None:
        return render(
            request,
            "doctor_login.html",
            {"error": DOCTOR_LOGIN_ERROR, "email": email},
            status_code=401,
        )
    request.session.clear()
    request.session["doctor_id"] = doctor.id
    return RedirectResponse("/doktor/hastalar", status_code=303)


@router.post("/doktor/cikis")
def doctor_logout(
    request: Request, csrf_field: str = Form("", alias="csrf_token")
) -> RedirectResponse:
    check_csrf(request, csrf_field)
    request.session.clear()
    return RedirectResponse("/", status_code=303)


@router.get("/doktor/hastalar", response_class=HTMLResponse)
def doctor_patients(
    request: Request,
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    return render(
        request,
        "doctor_patients.html",
        {"doctor": doctor, "rows": _patient_rows(db, doctor), "error": None, "display_name": ""},
        no_store=True,
    )


@router.post("/doktor/hastalar", response_model=None)
def doctor_create_patient(
    request: Request,
    display_name: str = Form(""),
    csrf_field: str = Form("", alias="csrf_token"),
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    check_csrf(request, csrf_field)
    try:
        patient = create_patient(db, request.app.state.vault, doctor, display_name)
    except DomainError as exc:
        return render(
            request,
            "doctor_patients.html",
            {
                "doctor": doctor,
                "rows": _patient_rows(db, doctor),
                "error": str(exc),
                "display_name": display_name,
            },
            status_code=400,
            no_store=True,
        )
    return RedirectResponse(f"/doktor/hasta/{patient.id}?yeni=1", status_code=303)


@router.get("/doktor/hasta/{patient_id}", response_class=HTMLResponse)
def doctor_patient_detail(
    patient_id: int,
    request: Request,
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    patient = _owned_patient(db, doctor, patient_id)
    message = (
        "Hasta oluşturuldu. Kodu görmek için 'Kodu göster' düğmesini kullanın."
        if request.query_params.get("yeni")
        else None
    )
    return render(
        request,
        "doctor_patient_detail.html",
        _detail_context(db, patient, message=message),
        no_store=True,
    )


@router.post("/doktor/hasta/{patient_id}/kod-goster", response_class=HTMLResponse)
def doctor_reveal_code(
    patient_id: int,
    request: Request,
    csrf_field: str = Form("", alias="csrf_token"),
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    check_csrf(request, csrf_field)
    patient = _owned_patient(db, doctor, patient_id)
    try:
        code = reveal_active_code(db, request.app.state.vault, doctor, patient)
    except DomainError as exc:
        return render(
            request,
            "doctor_patient_detail.html",
            _detail_context(db, patient, error=str(exc)),
            no_store=True,
        )
    return render(
        request,
        "doctor_patient_detail.html",
        _detail_context(db, patient, code=code),
        no_store=True,
    )


@router.post("/doktor/hasta/{patient_id}/kod-yenile", response_class=HTMLResponse)
def doctor_reissue_code(
    patient_id: int,
    request: Request,
    csrf_field: str = Form("", alias="csrf_token"),
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    check_csrf(request, csrf_field)
    patient = _owned_patient(db, doctor, patient_id)
    code = reissue_code(db, request.app.state.vault, doctor, patient)
    return render(
        request,
        "doctor_patient_detail.html",
        _detail_context(
            db,
            patient,
            code=code,
            message="Yeni kod üretildi. Eski kod artık geçersiz ve bağlı oturumlar kapatıldı.",
        ),
        no_store=True,
    )


# --- Hasta ------------------------------------------------------------------


@router.get("/hasta/giris", response_class=HTMLResponse)
def patient_login_form(request: Request) -> HTMLResponse:
    return render(request, "patient_login.html")


@router.post("/hasta/giris", response_model=None)
def patient_login(
    request: Request,
    code: str = Form(""),
    csrf_field: str = Form("", alias="csrf_token"),
    db: Session = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    check_csrf(request, csrf_field)
    if not request.app.state.patient_limiter.hit(client_ip(request)):
        return render(request, "patient_login.html", {"error": RATE_LIMIT_MSG}, status_code=429)
    code_row = authenticate_access_code(db, request.app.state.vault, code)
    if code_row is None:
        return render(
            request, "patient_login.html", {"error": PATIENT_LOGIN_ERROR}, status_code=401
        )
    request.session.clear()
    request.session["access_code_id"] = code_row.id
    return RedirectResponse("/hasta/panel", status_code=303)


@router.get("/hasta/panel", response_class=HTMLResponse)
def patient_panel(
    request: Request,
    code_row: AccessCode = Depends(current_patient),
) -> HTMLResponse:
    patient = code_row.patient
    return render(
        request,
        "patient_panel.html",
        {"patient": patient, "expires": fmt_date(code_row.expires_at)},
        no_store=True,
    )


@router.post("/hasta/cikis")
def patient_logout(
    request: Request, csrf_field: str = Form("", alias="csrf_token")
) -> RedirectResponse:
    check_csrf(request, csrf_field)
    request.session.clear()
    return RedirectResponse("/", status_code=303)


# --- Sonuçlar (herkese açık, yalnızca toplu sayılar) ---------------------------

KARAR_SECENEKLERI = {"kabul": "Kabul ediyorum", "reddet": "Reddediyorum", "ertele": "Ertelendi"}
NOT_UZUNLUGU_SINIRI = 500


def _sonuc_dizini(request: Request) -> Path:
    return Path(request.app.state.settings.sonuc_dizini)


def _analiz_sonucu(request: Request) -> dict[str, Any] | None:
    dosya = _sonuc_dizini(request) / "analiz.json"
    if not dosya.is_file():
        return None
    try:
        return json.loads(dosya.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


@router.get("/sonuclar", response_class=HTMLResponse)
def sonuclar(request: Request) -> HTMLResponse:
    return render(request, "sonuclar.html", {"analiz": _analiz_sonucu(request)})


@router.get("/sonuclar/rapor", response_class=HTMLResponse)
def sonuclar_rapor(request: Request) -> HTMLResponse:
    dosya = _sonuc_dizini(request) / "rapor.html"
    if not dosya.is_file():
        raise HTTPException(status_code=404, detail="Rapor henüz üretilmedi.")
    return HTMLResponse(dosya.read_text(encoding="utf-8"))


# --- Kamu vakaları (hekim) ----------------------------------------------------


def _kamu_vaka_or_404(request: Request, vaka_no: str) -> Any:
    sonuc = kamu_sonucu(request.app.state.settings.kamu_klinik_csv)
    if sonuc is None:
        raise HTTPException(status_code=404, detail="Kamu veri seti yüklenmemiş.")
    kayit = vaka_bul(sonuc, vaka_no)
    if kayit is None:
        raise HTTPException(status_code=404, detail="Vaka bulunamadı.")
    return kayit


@router.get("/doktor/kamu-vakalari", response_class=HTMLResponse)
def kamu_vakalari(
    request: Request,
    doctor: Doctor = Depends(current_doctor),
) -> HTMLResponse:
    sonuc = kamu_sonucu(request.app.state.settings.kamu_klinik_csv)
    satirlar: list[dict[str, Any]] = []
    if sonuc is not None:
        for kayit in sonuc.kayitlar:
            oneriler, _ = vaka_degerlendir(kayit)
            satirlar.append(
                {
                    "vaka_no": kayit.hasta_no,
                    "histoloji": kayit.histoloji or "eksik",
                    "egfr": kayit.egfr or "eksik",
                    "kras": kayit.kras or "eksik",
                    "alk": kayit.alk or "eksik",
                    "durum": kayit.durum or "eksik",
                    "oneri_sayisi": len(oneriler),
                }
            )
    return render(
        request,
        "kamu_vakalari.html",
        {"doctor": doctor, "satirlar": satirlar, "veri_var": sonuc is not None},
        no_store=True,
    )


@router.get("/doktor/kamu-vakalari/{vaka_no}", response_class=HTMLResponse)
def kamu_vaka_detay(
    vaka_no: str,
    request: Request,
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    kayit = _kamu_vaka_or_404(request, vaka_no)
    oneriler, durumlar = vaka_degerlendir(kayit)
    kararlar = list(
        db.scalars(
            select(HekimKarari)
            .where(HekimKarari.doctor_id == doctor.id, HekimKarari.vaka_no == vaka_no)
            .order_by(HekimKarari.created_at.desc())
        )
    )
    return render(
        request,
        "kamu_vaka_detay.html",
        {
            "doctor": doctor,
            "kayit": kayit,
            "oneriler": oneriler,
            "durumlar": durumlar,
            "kararlar": kararlar,
            "secenekler": KARAR_SECENEKLERI,
            "kaydedildi": bool(request.query_params.get("kayit")),
            "karar_hatasi": None,
        },
        no_store=True,
    )


@router.post("/doktor/kamu-vakalari/{vaka_no}/karar", response_model=None)
def kamu_vaka_karar(
    vaka_no: str,
    request: Request,
    kural_id: str = Form(""),
    karar: str = Form(""),
    not_metni: str = Form(""),
    csrf_field: str = Form("", alias="csrf_token"),
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    check_csrf(request, csrf_field)
    kayit = _kamu_vaka_or_404(request, vaka_no)
    oneriler, _ = vaka_degerlendir(kayit)
    if kural_id not in {o.kural_id for o in oneriler}:
        raise HTTPException(status_code=400, detail="Bu vaka için böyle bir öneri yok.")
    if karar not in KARAR_SECENEKLERI:
        raise HTTPException(status_code=400, detail="Geçersiz karar.")
    if len(not_metni) > NOT_UZUNLUGU_SINIRI:
        raise HTTPException(status_code=400, detail="Not en fazla 500 karakter olabilir.")

    temiz_not = not_metni.strip() or None
    db.add(
        HekimKarari(
            doctor_id=doctor.id,
            vaka_no=vaka_no,
            kural_id=kural_id,
            karar=karar,
            not_metni=temiz_not,
        )
    )
    audit(db, f"doktor:{doctor.id}", "hekim_karari", f"vaka:{vaka_no}", f"{kural_id}:{karar}")
    db.commit()
    return RedirectResponse(f"/doktor/kamu-vakalari/{vaka_no}?kayit=1", status_code=303)
