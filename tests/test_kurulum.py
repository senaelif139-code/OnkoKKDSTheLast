"""İlk hekim kurulum sayfası: kapalı durumlar, kod kontrolü ve tek kullanımlık açılış."""

from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import csrf
from sqlalchemy import select

from onkokkds.models import Doctor
from onkokkds.services import register_doctor

KOD = "ilk-kurulum-kodu-2026"
PAROLA = "cok-guclu-parola-2026"
EMAIL = "hekim.ilk@ornek.com"
AD = "Dr. İlk Hekim"


def _hekim_sayisi(app) -> int:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        return len(db.scalars(select(Doctor.id)).all())


def _form(page_html: str, **degisen: str) -> dict[str, str]:
    veri = {
        "csrf_token": csrf(page_html),
        "kurulum_kodu": KOD,
        "email": EMAIL,
        "name": AD,
        "password": PAROLA,
        "password_tekrar": PAROLA,
    }
    veri.update(degisen)
    return veri


def test_kurulum_kodu_yoksa_sayfa_kapali(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    client = TestClient(app, follow_redirects=False)
    assert client.get("/doktor/kurulum").status_code == 404
    assert client.post("/doktor/kurulum", data={"csrf_token": "x"}).status_code == 404


def test_kisa_kurulum_kodu_sayfayi_kapali_tutar(make_app):  # type: ignore[no-untyped-def]
    app = make_app(kurulum_kodu="kisa")
    client = TestClient(app, follow_redirects=False)
    assert client.get("/doktor/kurulum").status_code == 404


def test_kurulum_acikken_form_gorunur(make_app):  # type: ignore[no-untyped-def]
    app = make_app(kurulum_kodu=KOD)
    client = TestClient(app, follow_redirects=False)
    response = client.get("/doktor/kurulum")
    assert response.status_code == 200
    assert 'name="kurulum_kodu"' in response.text
    assert response.headers["Cache-Control"] == "no-store"


def test_hekim_varsa_sayfa_hic_acilmaz(make_app):  # type: ignore[no-untyped-def]
    app = make_app(kurulum_kodu=KOD)
    with app.state.session_factory() as db:
        register_doctor(db, "var.olan@ornek.com", "Dr. Var", PAROLA)
    client = TestClient(app, follow_redirects=False)
    assert client.get("/doktor/kurulum").status_code == 404


def test_yanlis_kurulum_kodu_hesap_acmaz(make_app):  # type: ignore[no-untyped-def]
    app = make_app(kurulum_kodu=KOD)
    client = TestClient(app, follow_redirects=False)
    page = client.get("/doktor/kurulum")
    response = client.post(
        "/doktor/kurulum", data=_form(page.text, kurulum_kodu="yanlis-kod-yanlis-kod")
    )
    assert response.status_code == 401
    assert "Kurulum kodu hatalı." in response.text
    assert _hekim_sayisi(app) == 0


def test_parolalar_eslesmezse_hesap_acilmaz(make_app):  # type: ignore[no-untyped-def]
    app = make_app(kurulum_kodu=KOD)
    client = TestClient(app, follow_redirects=False)
    page = client.get("/doktor/kurulum")
    response = client.post(
        "/doktor/kurulum", data=_form(page.text, password_tekrar="baska-parola-2026")
    )
    assert response.status_code == 400
    assert _hekim_sayisi(app) == 0


def test_csrf_yoksa_istek_reddedilir(make_app):  # type: ignore[no-untyped-def]
    app = make_app(kurulum_kodu=KOD)
    client = TestClient(app, follow_redirects=False)
    client.get("/doktor/kurulum")
    veri = {
        "csrf_token": "yanlis",
        "kurulum_kodu": KOD,
        "email": EMAIL,
        "name": AD,
        "password": PAROLA,
        "password_tekrar": PAROLA,
    }
    response = client.post("/doktor/kurulum", data=veri)
    assert response.status_code == 403
    assert _hekim_sayisi(app) == 0


def test_dogru_kodla_hesap_acilir_ve_giris_yapilir(make_app):  # type: ignore[no-untyped-def]
    app = make_app(kurulum_kodu=KOD)
    client = TestClient(app, follow_redirects=False)
    page = client.get("/doktor/kurulum")
    response = client.post("/doktor/kurulum", data=_form(page.text))
    assert response.status_code == 303
    assert response.headers["location"] == "/doktor/giris"
    assert _hekim_sayisi(app) == 1

    giris = client.get("/doktor/giris")
    response = client.post(
        "/doktor/giris",
        data={"email": EMAIL, "password": PAROLA, "csrf_token": csrf(giris.text)},
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/doktor/hastalar"


def test_ilk_hekim_acildiktan_sonra_sayfa_kapanir(make_app):  # type: ignore[no-untyped-def]
    app = make_app(kurulum_kodu=KOD)
    client = TestClient(app, follow_redirects=False)
    page = client.get("/doktor/kurulum")
    client.post("/doktor/kurulum", data=_form(page.text))

    assert client.get("/doktor/kurulum").status_code == 404
    # Doğru kod gönderilse bile ikinci hekim bu sayfadan açılamaz.
    ikinci = _form(page.text, email="ikinci@ornek.com")
    assert client.post("/doktor/kurulum", data=ikinci).status_code == 404
    assert _hekim_sayisi(app) == 1
