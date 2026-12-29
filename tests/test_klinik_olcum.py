"""EKG ve kan ölçümleri: değer kontrolü, hekim erişimi ve kaydın hasta sayfasında görünmesi."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from helpers import csrf
from sqlalchemy import select

from onkokkds.klinik_olcum import OlcumHatasi, olcum_dogrula
from onkokkds.models import KlinikOlcum
from onkokkds.services import register_doctor

PAROLA = "cok-guclu-parola-2026"
EMAIL = "dr.olcum@ornek.com"


# --- Birim testleri: değer kontrolü -----------------------------------------


def test_gecerli_deger_kabul_edilir():
    temiz = olcum_dogrula("Trombosit (10^9/L)", "412")
    assert temiz.tur == "kan"
    assert temiz.birim == "10^9/L"
    assert temiz.deger == 412.0


def test_virgullu_ondalik_kabul_edilir():
    assert olcum_dogrula("Kreatinin (mg/dL)", "1,2").deger == pytest.approx(1.2)


def test_aralik_disi_deger_reddedilir():
    # 7 yerine 70 yazılmış gibi: yazım hatasını yakalamalı.
    with pytest.raises(OlcumHatasi, match="arasında olmalı"):
        olcum_dogrula("QTc (ms)", "70")


def test_bilinmeyen_alan_reddedilir():
    with pytest.raises(OlcumHatasi, match="listede yok"):
        olcum_dogrula("Serbest metin", "5")


@pytest.mark.parametrize("hatali", ["abc", "", "nan", "inf"])
def test_sayi_olmayan_deger_reddedilir(hatali):
    with pytest.raises(OlcumHatasi):
        olcum_dogrula("Hemoglobin (g/dL)", hatali)


# --- Web testleri: giriş, hasta sahipliği ve kayıt ----------------------------


def _giris(app, client: TestClient) -> None:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        register_doctor(db, EMAIL, "Dr. Ölçüm", PAROLA)
    sayfa = client.get("/doktor/giris")
    client.post(
        "/doktor/giris",
        data={"email": EMAIL, "password": PAROLA, "csrf_token": csrf(sayfa.text)},
    )


def _hasta_olustur(client: TestClient) -> int:
    sayfa = client.get("/doktor/hastalar")
    response = client.post(
        "/doktor/hastalar",
        data={"display_name": "Test Hastası Ölçüm", "csrf_token": csrf(sayfa.text)},
    )
    eslesme = re.search(r"/doktor/hasta/(\d+)", response.headers["location"])
    assert eslesme
    return int(eslesme.group(1))


def test_hekim_olcum_ekler_ve_hasta_sayfasinda_gorunur(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    hasta_id = _hasta_olustur(client)

    sayfa = client.get(f"/doktor/hasta/{hasta_id}")
    response = client.post(
        f"/doktor/hasta/{hasta_id}/olcum",
        data={"alan": "QTc (ms)", "deger": "420", "csrf_token": csrf(sayfa.text)},
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"/doktor/hasta/{hasta_id}?olcum=1"

    with app.state.session_factory() as db:
        kayitlar = db.scalars(select(KlinikOlcum)).all()
        assert len(kayitlar) == 1
        assert kayitlar[0].olcum_turu == "ekg"
        assert kayitlar[0].deger == 420.0

    detay = client.get(f"/doktor/hasta/{hasta_id}")
    assert "QTc (ms)" in detay.text
    assert "yalnızca yapay test hastalarının" in detay.text


def test_gecersiz_deger_kaydedilmez(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    hasta_id = _hasta_olustur(client)

    sayfa = client.get(f"/doktor/hasta/{hasta_id}")
    response = client.post(
        f"/doktor/hasta/{hasta_id}/olcum",
        data={"alan": "QTc (ms)", "deger": "70", "csrf_token": csrf(sayfa.text)},
    )
    assert response.status_code == 400
    assert "arasında olmalı" in response.text
    with app.state.session_factory() as db:
        assert db.scalars(select(KlinikOlcum)).all() == []


def test_baska_hekimin_hastasina_olcum_eklenemez(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    sahip = TestClient(app, follow_redirects=False)
    _giris(app, sahip)
    hasta_id = _hasta_olustur(sahip)

    with app.state.session_factory() as db:
        register_doctor(db, "diger@ornek.com", "Dr. Diğer", PAROLA)
    baskasi = TestClient(app, follow_redirects=False)
    sayfa = baskasi.get("/doktor/giris")
    baskasi.post(
        "/doktor/giris",
        data={"email": "diger@ornek.com", "password": PAROLA, "csrf_token": csrf(sayfa.text)},
    )
    giris_sayfasi = baskasi.get("/doktor/hastalar")
    response = baskasi.post(
        f"/doktor/hasta/{hasta_id}/olcum",
        data={"alan": "QTc (ms)", "deger": "420", "csrf_token": csrf(giris_sayfasi.text)},
    )
    assert response.status_code == 404
    with app.state.session_factory() as db:
        assert db.scalars(select(KlinikOlcum)).all() == []


def test_csrf_yanlissa_reddedilir(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    hasta_id = _hasta_olustur(client)
    response = client.post(
        f"/doktor/hasta/{hasta_id}/olcum",
        data={"alan": "QTc (ms)", "deger": "420", "csrf_token": "yanlis"},
    )
    assert response.status_code == 403
