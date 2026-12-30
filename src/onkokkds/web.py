"""HTTP katmanı: hekim ve hasta sayfaları. İş kuralları services.py içindedir."""

from __future__ import annotations

import hmac
import json
import secrets
import shutil
import tempfile
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from .bt_yukleme import BtYuklemeHatasi, bt_analiz_et, yuklemeyi_kaydet
from .config import KURULUM_KODU_MIN_LEN
from .hasta_bilgi import ACIL_NOT, GENEL_UYARI, KONULAR, konu_bul
from .isi_gorunum import isi_tablosu_gorunumu
from .kamu import kamu_sonucu, vaka_bul, vaka_degerlendir
from .klinik_olcum import ALANLAR, TUR_ADLARI, OlcumHatasi, olcum_dogrula, olcum_yorumu
from .klinik_veri import yukle_klinik_csv
from .models import (
    AccessCode,
    BtIsiGorseli,
    BtSonucu,
    Doctor,
    HekimKarari,
    KlinikOlcum,
    MolekulerBulgu,
    Patient,
    PaylasilanSonuc,
    utcnow,
)
from .molekuler import (
    ALAN_KURAL_ADI,
    ALAN_SECENEKLERI,
    TUM_SONUCLAR,
    MolekulerHatasi,
    bulgu_dogrula,
    degerlendir,
    kural_degeri,
)
from .services import (
    DomainError,
    active_access_code_by_id,
    active_code,
    as_utc,
    audit,
    authenticate_access_code,
    authenticate_doctor,
    create_patient,
    delete_patient,
    get_patient_for_doctor,
    list_patients,
    register_doctor,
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
        "bt_sonuclari": _bt_rows(db, patient),
        "olcum_alanlari": list(ALANLAR.keys()),
        "olcumler": _olcum_rows(db, patient),
        "molekuler_alanlari": list(ALAN_SECENEKLERI.keys()),
        "molekuler_sonuclari": TUM_SONUCLAR,
        "molekuler": _molekuler_rows(db, patient),
    }
    ctx.update(extra)
    return ctx


def _bt_rows(db: Session, patient: Patient) -> list[dict[str, Any]]:
    """Hastanın BT sonuçlarını, en yenisi önce olacak biçimde şablon satırlarına çevirir."""
    kayitlar = db.scalars(
        select(BtSonucu)
        .where(BtSonucu.patient_id == patient.id)
        .order_by(BtSonucu.created_at.desc(), BtSonucu.id.desc())
    ).all()
    rows: list[dict[str, Any]] = []
    paylasilan = _paylasilan_anahtarlar(db, patient)
    gorselli = set(
        db.scalars(
            select(BtIsiGorseli.bt_sonucu_id).where(
                BtIsiGorseli.bt_sonucu_id.in_([kayit.id for kayit in kayitlar])
            )
        ).all()
    )
    for kayit in kayitlar:
        ozellik = json.loads(kayit.ozellikler_json)
        birinci = ozellik.get("birinci_derece", {})
        rows.append(
            {
                "tarih": fmt_date(kayit.created_at),
                "segment": kayit.segment_adi,
                "dilim": kayit.dilim_sayisi,
                "piksel": kayit.piksel_mm,
                "dilim_mm": kayit.dilim_mm,
                "hacim_mm3": birinci.get("hacim_mm3"),
                "ortalama_hu": birinci.get("ortalama_hu"),
                "std_hu": birinci.get("std_hu"),
                "entropi_bit": birinci.get("entropi_bit"),
                "glcm": ozellik.get("glcm_2b_dilim_ortalamasi", {}),
                "id": kayit.id,
                "paylasildi": ("bt", kayit.id) in paylasilan,
                "isi": isi_tablosu_gorunumu(ozellik.get("dilim_isi")),
                "gorsel": kayit.id in gorselli,
                "not": ozellik.get("not", ""),
            }
        )
    return rows


PAYLASIM_KAYNAKLARI = {"olcum", "bt"}


def _paylasilan_anahtarlar(db: Session, patient: Patient) -> set[tuple[str, int]]:
    """Hekimin panele açtığı sonuçları (tür, kayıt no) çiftleri olarak döndürür."""
    kayitlar = db.scalars(
        select(PaylasilanSonuc).where(PaylasilanSonuc.patient_id == patient.id)
    ).all()
    return {(kayit.kaynak, kayit.kaynak_id) for kayit in kayitlar}


def _hasta_paylasimlari(db: Session, patient: Patient) -> dict[str, list[dict[str, Any]]]:
    """Hasta paneli için yalnızca hekimin paylaştığı EKG, kan ve BT sonuçlarını hazırlar."""
    paylasilan = _paylasilan_anahtarlar(db, patient)
    olcum_ids = [kayit_no for tur, kayit_no in paylasilan if tur == "olcum"]
    bt_ids = [kayit_no for tur, kayit_no in paylasilan if tur == "bt"]
    olcumler: list[dict[str, Any]] = []
    if olcum_ids:
        kayitlar = db.scalars(
            select(KlinikOlcum)
            .where(KlinikOlcum.patient_id == patient.id, KlinikOlcum.id.in_(olcum_ids))
            .order_by(KlinikOlcum.created_at.desc(), KlinikOlcum.id.desc())
        ).all()
        olcumler = [
            {
                "tarih": fmt_date(kayit.created_at),
                "tur": TUR_ADLARI.get(kayit.olcum_turu, kayit.olcum_turu),
                "alan": kayit.alan,
                "deger": kayit.deger,
                "birim": kayit.birim,
            }
            for kayit in kayitlar
        ]
    bt: list[dict[str, Any]] = []
    if bt_ids:
        bt_kayitlari = db.scalars(
            select(BtSonucu)
            .where(BtSonucu.patient_id == patient.id, BtSonucu.id.in_(bt_ids))
            .order_by(BtSonucu.created_at.desc(), BtSonucu.id.desc())
        ).all()
        for kayit in bt_kayitlari:
            birinci = json.loads(kayit.ozellikler_json).get("birinci_derece", {})
            bt.append(
                {
                    "tarih": fmt_date(kayit.created_at),
                    "dilim": kayit.dilim_sayisi,
                    "hacim_mm3": birinci.get("hacim_mm3"),
                }
            )
    return {"olcumler": olcumler, "bt": bt}


def _olcum_rows(db: Session, patient: Patient) -> list[dict[str, Any]]:
    """Hastanın EKG ve kan ölçümlerini, en yenisi önce olacak biçimde satırlara çevirir."""
    kayitlar = db.scalars(
        select(KlinikOlcum)
        .where(KlinikOlcum.patient_id == patient.id)
        .order_by(KlinikOlcum.created_at.desc(), KlinikOlcum.id.desc())
    ).all()
    paylasilan = _paylasilan_anahtarlar(db, patient)
    satirlar: list[dict[str, Any]] = []
    for kayit in kayitlar:
        yorum = olcum_yorumu(kayit.alan, kayit.deger)
        satirlar.append(
            {
                "id": kayit.id,
                "tarih": fmt_date(kayit.created_at),
                "tur": TUR_ADLARI.get(kayit.olcum_turu, kayit.olcum_turu),
                "alan": kayit.alan,
                "deger": kayit.deger,
                "birim": kayit.birim,
                "paylasildi": ("olcum", kayit.id) in paylasilan,
                "yorum": yorum.etiket,
                "dikkat": yorum.dikkat,
                "yorum_aciklama": yorum.aciklama,
            }
        )
    return satirlar


def _molekuler_rows(db: Session, patient: Patient) -> dict[str, Any]:
    """Hekimin girdiği histoloji ve moleküler bulguları ve bunların kural eşleşmelerini döner.

    Bu bilgi yalnızca hekim sayfasında gösterilir. Hasta paneline gönderilmez.
    """
    kayitlar = db.scalars(
        select(MolekulerBulgu)
        .where(MolekulerBulgu.patient_id == patient.id)
        .order_by(MolekulerBulgu.created_at.desc(), MolekulerBulgu.id.desc())
    ).all()
    bulgular = [
        {
            "id": kayit.id,
            "tarih": fmt_date(kayit.created_at),
            "alan": kayit.alan,
            "deger": kayit.deger,
        }
        for kayit in kayitlar
    ]
    # Aynı alan için en yeni kayıt geçerlidir. Liste en yeniden eskiye sıralıdır.
    son: dict[str, str] = {}
    for kayit in kayitlar:
        kural_alan = ALAN_KURAL_ADI.get(kayit.alan)
        deger = kural_degeri(kayit.alan, kayit.deger)
        if kural_alan and deger and kural_alan not in son:
            son[kural_alan] = deger
    return {"bulgular": bulgular, "oneriler": degerlendir(son) if son else []}


# --- Genel ------------------------------------------------------------------


@router.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return render(request, "index.html")


@router.get("/kvkk", response_class=HTMLResponse)
def kvkk(request: Request) -> HTMLResponse:
    return render(request, "kvkk.html")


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


# --- İlk hekim kurulumu -----------------------------------------------------

SETUP_CODE_ERROR = "Kurulum kodu hatalı."


def _kurulum_acik(request: Request, db: Session) -> bool:
    """Sayfa yalnızca kurulum kodu yeterince uzunsa ve henüz hiç hekim yokken açıktır."""
    kod = request.app.state.settings.kurulum_kodu or ""
    if len(kod) < KURULUM_KODU_MIN_LEN:
        return False
    return db.scalar(select(Doctor.id).limit(1)) is None


@router.get("/doktor/kurulum", response_class=HTMLResponse)
def doctor_setup_form(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    if not _kurulum_acik(request, db):
        raise HTTPException(status_code=404)
    return render(request, "doctor_setup.html", no_store=True)


@router.post("/doktor/kurulum", response_model=None)
def doctor_setup(
    request: Request,
    kurulum_kodu: str = Form(""),
    email: str = Form(""),
    name: str = Form(""),
    password: str = Form(""),
    password_tekrar: str = Form(""),
    csrf_field: str = Form("", alias="csrf_token"),
    db: Session = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    if not _kurulum_acik(request, db):
        raise HTTPException(status_code=404)
    check_csrf(request, csrf_field)
    form_ctx = {"email": email, "name": name}
    if not request.app.state.doctor_limiter.hit(client_ip(request)):
        return render(
            request,
            "doctor_setup.html",
            {**form_ctx, "error": RATE_LIMIT_MSG},
            status_code=429,
            no_store=True,
        )
    beklenen = request.app.state.settings.kurulum_kodu.encode("utf-8")
    if not hmac.compare_digest(beklenen, kurulum_kodu.encode("utf-8")):
        return render(
            request,
            "doctor_setup.html",
            {**form_ctx, "error": SETUP_CODE_ERROR},
            status_code=401,
            no_store=True,
        )
    if password != password_tekrar:
        return render(
            request,
            "doctor_setup.html",
            {**form_ctx, "error": "Parolalar eşleşmiyor."},
            status_code=400,
            no_store=True,
        )
    try:
        register_doctor(db, email, name, password)
    except DomainError as exc:
        return render(
            request,
            "doctor_setup.html",
            {**form_ctx, "error": str(exc)},
            status_code=400,
            no_store=True,
        )
    return RedirectResponse("/doktor/giris", status_code=303)


# --- Kamu veri ve sonuç dosyaları (yalnızca hekim) ---------------------------

KAMU_DOSYA_MAX_BAYT = 5 * 1024 * 1024


def _veri_durumu(request: Request) -> dict[str, bool]:
    ayar = request.app.state.settings
    return {
        "klinik": Path(ayar.kamu_klinik_csv).is_file(),
        "analiz": (Path(ayar.sonuc_dizini) / "analiz.json").is_file(),
    }


def _dosya_secildi(dosya: UploadFile | None) -> bool:
    return dosya is not None and bool(dosya.filename)


def _hedefe_kopyala(kaynak: Path, hedef: Path) -> None:
    """Dosyayı önce yan dosya olarak yazar, sonra adını değiştirir. Yarım dosya kalmaz."""
    hedef.parent.mkdir(parents=True, exist_ok=True)
    gecici = hedef.with_name(hedef.name + ".tmp")
    shutil.copyfile(kaynak, gecici)
    gecici.replace(hedef)


@router.get("/doktor/veri-yukle", response_class=HTMLResponse)
def doctor_data_form(
    request: Request,
    ok: str = "",
    doctor: Doctor = Depends(current_doctor),
) -> HTMLResponse:
    return render(
        request,
        "doctor_veri.html",
        {"durum": _veri_durumu(request), "basarili": ok == "1"},
        no_store=True,
    )


@router.post("/doktor/veri-yukle", response_model=None)
def doctor_data_upload(
    request: Request,
    klinik_csv: UploadFile | None = File(None),
    analiz_json: UploadFile | None = File(None),
    csrf_field: str = Form("", alias="csrf_token"),
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    check_csrf(request, csrf_field)
    ayar = request.app.state.settings
    hata: str | None = None
    if not _dosya_secildi(klinik_csv) and not _dosya_secildi(analiz_json):
        hata = "En az bir dosya seçin."

    kopyalar: list[tuple[Path, Path]] = []
    with tempfile.TemporaryDirectory(prefix="okkds_veri_") as gecici:
        if hata is None and klinik_csv is not None and _dosya_secildi(klinik_csv):
            kaynak = Path(gecici) / "klinik.csv"
            try:
                yuklemeyi_kaydet(klinik_csv.file, kaynak, KAMU_DOSYA_MAX_BAYT)
                sonuc = yukle_klinik_csv(kaynak)
            except BtYuklemeHatasi as exc:
                hata = str(exc)
            except (ValueError, KeyError):
                hata = "CSV okunamadı. Dosya kamu veri setinin biçiminde olmalı."
            else:
                if not sonuc.kayitlar:
                    hata = "CSV içinde geçerli vaka bulunamadı."
                else:
                    kopyalar.append((kaynak, Path(ayar.kamu_klinik_csv)))

        if hata is None and analiz_json is not None and _dosya_secildi(analiz_json):
            kaynak = Path(gecici) / "analiz.json"
            try:
                yuklemeyi_kaydet(analiz_json.file, kaynak, KAMU_DOSYA_MAX_BAYT)
                veri = json.loads(kaynak.read_text(encoding="utf-8"))
            except BtYuklemeHatasi as exc:
                hata = str(exc)
            except (OSError, ValueError):
                hata = "analiz.json okunamadı. Dosya geçerli bir JSON olmalı."
            else:
                if not isinstance(veri, dict):
                    hata = "analiz.json bir nesne içermeli."
                else:
                    kopyalar.append((kaynak, Path(ayar.sonuc_dizini) / "analiz.json"))

        if hata is not None:
            return render(
                request,
                "doctor_veri.html",
                {"durum": _veri_durumu(request), "error": hata},
                status_code=400,
                no_store=True,
            )
        for kaynak, hedef in kopyalar:
            _hedefe_kopyala(kaynak, hedef)

    audit(
        db,
        f"doktor:{doctor.id}",
        "veri_yukle",
        "sistem",
        detail=f"dosya_sayisi={len(kopyalar)}",
    )
    db.commit()
    return RedirectResponse("/doktor/veri-yukle?ok=1", status_code=303)


@router.get("/doktor/hastalar", response_class=HTMLResponse)
def doctor_patients(
    request: Request,
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    message = (
        "Hasta ve bağlı tüm kayıtları silindi." if request.query_params.get("silindi") else None
    )
    return render(
        request,
        "doctor_patients.html",
        {
            "doctor": doctor,
            "rows": _patient_rows(db, doctor),
            "error": None,
            "display_name": "",
            "message": message,
        },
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
    message = None
    if request.query_params.get("yeni"):
        message = "Hasta oluşturuldu. Kodu görmek için 'Kodu göster' düğmesini kullanın."
    elif request.query_params.get("bt"):
        message = "BT analizi tamamlandı ve kaydedildi."
    elif request.query_params.get("olcum"):
        message = "Ölçüm eklendi."
    elif request.query_params.get("paylasim") == "paylas":
        message = "Sonuç hasta paneline eklendi."
    elif request.query_params.get("paylasim") == "geri_al":
        message = "Sonuç hasta panelinden kaldırıldı."
    return render(
        request,
        "doctor_patient_detail.html",
        _detail_context(db, patient, message=message),
        no_store=True,
    )


@router.post("/doktor/hasta/{patient_id}/sil", response_model=None)
def doctor_delete_patient(
    patient_id: int,
    request: Request,
    onay: str = Form(""),
    csrf_field: str = Form("", alias="csrf_token"),
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    check_csrf(request, csrf_field)
    patient = _owned_patient(db, doctor, patient_id)
    # Yanlış hastayı silmeyi önlemek için takma adın aynen yazılması istenir.
    if " ".join(onay.split()) != patient.display_name:
        return render(
            request,
            "doctor_patient_detail.html",
            _detail_context(
                db,
                patient,
                sil_error="Silmek için hasta takma adını aynen yazın. Hiçbir kayıt silinmedi.",
            ),
            status_code=400,
            no_store=True,
        )
    delete_patient(db, doctor, patient)
    return RedirectResponse("/doktor/hastalar?silindi=1", status_code=303)


@router.post("/doktor/hasta/{patient_id}/olcum", response_model=None)
def doctor_add_olcum(
    patient_id: int,
    request: Request,
    alan: str = Form(""),
    deger: str = Form(""),
    csrf_field: str = Form("", alias="csrf_token"),
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    check_csrf(request, csrf_field)
    patient = _owned_patient(db, doctor, patient_id)
    try:
        temiz = olcum_dogrula(alan, deger)
    except OlcumHatasi as exc:
        return render(
            request,
            "doctor_patient_detail.html",
            _detail_context(db, patient, olcum_error=str(exc)),
            status_code=400,
            no_store=True,
        )
    db.add(
        KlinikOlcum(
            patient_id=patient.id,
            created_at=utcnow(),
            olcum_turu=temiz.tur,
            alan=temiz.alan,
            deger=temiz.deger,
            birim=temiz.birim,
        )
    )
    audit(
        db,
        f"doktor:{doctor.id}",
        "olcum_ekle",
        f"hasta:{patient.id}",
        detail=f"{temiz.tur}:{temiz.alan}",
    )
    db.commit()
    return RedirectResponse(f"/doktor/hasta/{patient.id}?olcum=1", status_code=303)


@router.post("/doktor/hasta/{patient_id}/molekuler", response_model=None)
def doctor_add_molekuler(
    patient_id: int,
    request: Request,
    alan: str = Form(""),
    sonuc: str = Form(""),
    csrf_field: str = Form("", alias="csrf_token"),
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    check_csrf(request, csrf_field)
    patient = _owned_patient(db, doctor, patient_id)
    try:
        bulgu_dogrula(alan, sonuc)
    except MolekulerHatasi as exc:
        return render(
            request,
            "doctor_patient_detail.html",
            _detail_context(db, patient, molekuler_error=str(exc)),
            status_code=400,
            no_store=True,
        )
    db.add(
        MolekulerBulgu(
            patient_id=patient.id,
            created_at=utcnow(),
            alan=alan,
            deger=sonuc,
        )
    )
    audit(
        db,
        f"doktor:{doctor.id}",
        "molekuler_ekle",
        f"hasta:{patient.id}",
        detail=alan,
    )
    db.commit()
    return RedirectResponse(f"/doktor/hasta/{patient.id}?molekuler=1", status_code=303)


@router.post("/doktor/hasta/{patient_id}/paylasim", response_model=None)
def doctor_share_result(
    patient_id: int,
    request: Request,
    kaynak: str = Form(""),
    kayit_no: int = Form(0, alias="kaynak_id"),
    islem: str = Form(""),
    csrf_field: str = Form("", alias="csrf_token"),
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    check_csrf(request, csrf_field)
    patient = _owned_patient(db, doctor, patient_id)
    if kaynak not in PAYLASIM_KAYNAKLARI or islem not in {"paylas", "geri_al"}:
        raise HTTPException(status_code=400, detail="Geçersiz istek.")
    model = KlinikOlcum if kaynak == "olcum" else BtSonucu
    kayit = db.get(model, kayit_no)
    if kayit is None or kayit.patient_id != patient.id:
        raise HTTPException(status_code=404, detail="Sonuç bulunamadı.")
    mevcut = db.scalars(
        select(PaylasilanSonuc).where(
            PaylasilanSonuc.patient_id == patient.id,
            PaylasilanSonuc.kaynak == kaynak,
            PaylasilanSonuc.kaynak_id == kayit_no,
        )
    ).first()
    if islem == "paylas" and mevcut is None:
        db.add(
            PaylasilanSonuc(
                patient_id=patient.id,
                doctor_id=doctor.id,
                kaynak=kaynak,
                kaynak_id=kayit_no,
                created_at=utcnow(),
            )
        )
    elif islem == "geri_al" and mevcut is not None:
        db.delete(mevcut)
    audit(
        db,
        f"doktor:{doctor.id}",
        f"sonuc_{islem}",
        f"hasta:{patient.id}",
        detail=f"{kaynak}:{kayit_no}",
    )
    db.commit()
    return RedirectResponse(f"/doktor/hasta/{patient.id}?paylasim={islem}", status_code=303)


@router.get("/doktor/bt/{bt_id}/isi.png", response_class=Response)
def doctor_bt_heat_image(
    bt_id: int,
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> Response:
    kayit = db.get(BtSonucu, bt_id)
    if kayit is None:
        raise HTTPException(status_code=404, detail="Sonuç bulunamadı.")
    _owned_patient(db, doctor, kayit.patient_id)
    gorsel = db.scalars(select(BtIsiGorseli).where(BtIsiGorseli.bt_sonucu_id == bt_id)).first()
    if gorsel is None:
        raise HTTPException(status_code=404, detail="Görsel bulunamadı.")
    return Response(
        content=gorsel.png,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/doktor/hasta/{patient_id}/bt-yukle", response_model=None)
def doctor_upload_bt(
    patient_id: int,
    request: Request,
    dosya: UploadFile = File(...),
    segment_adi: str = Form(""),
    csrf_field: str = Form("", alias="csrf_token"),
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    """Hekim, kamu veri setinin bir hastasının CT ve SEG dosyalarını zip olarak yükler.

    Görüntü geçici klasörde işlenir, sunucuda yalnızca özet sayılar saklanır.
    """
    check_csrf(request, csrf_field)
    patient = _owned_patient(db, doctor, patient_id)
    with tempfile.TemporaryDirectory(prefix="okkds_yukle_") as gecici:
        zip_yolu = Path(gecici) / "yukleme.zip"
        try:
            yuklemeyi_kaydet(dosya.file, zip_yolu)
            sonuc = bt_analiz_et(zip_yolu, segment_adi)
        except BtYuklemeHatasi as hata:
            return render(
                request,
                "doctor_patient_detail.html",
                _detail_context(db, patient, error=str(hata)),
                status_code=400,
                no_store=True,
            )
    kayit = BtSonucu(
        patient_id=patient.id,
        created_at=utcnow(),
        segment_adi=sonuc["segment_adi"],
        dilim_sayisi=sonuc["dilim_sayisi"],
        piksel_mm=sonuc["piksel_mm"],
        dilim_mm=sonuc["dilim_mm"],
        ozellikler_json=json.dumps(sonuc["ozellikler"], ensure_ascii=False, default=float),
    )
    db.add(kayit)
    db.flush()
    db.add(BtIsiGorseli(bt_sonucu_id=kayit.id, created_at=utcnow(), png=sonuc["isi_png"]))
    audit(
        db,
        f"doktor:{doctor.id}",
        "bt_yukle",
        f"hasta:{patient.id}",
        detail=f"dilim={sonuc['dilim_sayisi']}; segment={sonuc['segment_adi']}",
    )
    db.commit()
    return RedirectResponse(f"/doktor/hasta/{patient.id}?bt=1", status_code=303)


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
    db: Session = Depends(get_db),
) -> HTMLResponse:
    patient = code_row.patient
    return render(
        request,
        "patient_panel.html",
        {
            "patient": patient,
            "expires": fmt_date(code_row.expires_at),
            "paylasimlar": _hasta_paylasimlari(db, patient),
        },
        no_store=True,
    )


@router.get("/hasta/bilgi", response_class=HTMLResponse)
def patient_info_index(
    request: Request,
    code_row: AccessCode = Depends(current_patient),
) -> HTMLResponse:
    return render(
        request,
        "hasta_bilgi_liste.html",
        {"konular": KONULAR, "acil_not": ACIL_NOT, "genel_uyari": GENEL_UYARI},
        no_store=True,
    )


@router.get("/hasta/bilgi/{slug}", response_class=HTMLResponse)
def patient_info_topic(
    slug: str,
    request: Request,
    code_row: AccessCode = Depends(current_patient),
) -> HTMLResponse:
    konu = konu_bul(slug)
    if konu is None:
        raise HTTPException(status_code=404, detail="Bilgi sayfası bulunamadı.")
    return render(
        request,
        "hasta_bilgi_konu.html",
        {"konu": konu, "acil_not": ACIL_NOT, "genel_uyari": GENEL_UYARI},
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


@lru_cache(maxsize=1)
def _hata_karsilastirma() -> dict[str, Any]:
    """Hata analizi ve dış karşılaştırma verisi. Depoda tutulan, kamu veriden üretilmiş sayılar."""
    return json.loads((BASE_DIR / "analiz" / "hata_karsilastirma.json").read_text(encoding="utf-8"))


@router.get("/sonuclar", response_class=HTMLResponse)
def sonuclar(request: Request) -> HTMLResponse:
    return render(
        request,
        "sonuclar.html",
        {"analiz": _analiz_sonucu(request), "karsilastirma": _hata_karsilastirma()},
    )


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


@router.get("/doktor/kamu-vakalari/{vaka_no}/form", response_class=HTMLResponse)
def kamu_vaka_form(
    vaka_no: str,
    request: Request,
    doctor: Doctor = Depends(current_doctor),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Yazdırılabilir hekim formu: öneriler, hekimin son kararları ve imza satırı."""
    kayit = _kamu_vaka_or_404(request, vaka_no)
    oneriler, _ = vaka_degerlendir(kayit)
    kararlar = db.scalars(
        select(HekimKarari)
        .where(HekimKarari.doctor_id == doctor.id, HekimKarari.vaka_no == vaka_no)
        .order_by(HekimKarari.created_at.desc())
    )
    son_karar: dict[str, HekimKarari] = {}
    for karar in kararlar:
        son_karar.setdefault(karar.kural_id, karar)
    return render(
        request,
        "kamu_vaka_form.html",
        {
            "doctor": doctor,
            "kayit": kayit,
            "oneriler": oneriler,
            "son_karar": son_karar,
            "secenekler": KARAR_SECENEKLERI,
        },
        no_store=True,
    )
