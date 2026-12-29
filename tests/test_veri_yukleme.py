"""Kamu veri ve sonuç dosyası yükleme: giriş, doğrulama ve dosyanın doğru yere yazılması."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
from helpers import csrf, kamu_csv, vaka_satiri

from onkokkds.services import register_doctor

PAROLA = "cok-guclu-parola-2026"
EMAIL = "dr.veri@ornek.com"
URL = "/doktor/veri-yukle"


def _giris(app, client: TestClient) -> None:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        register_doctor(db, EMAIL, "Dr. Veri", PAROLA)
    sayfa = client.get("/doktor/giris")
    client.post(
        "/doktor/giris",
        data={"email": EMAIL, "password": PAROLA, "csrf_token": csrf(sayfa.text)},
    )


def _app(make_app, tmp_path):  # type: ignore[no-untyped-def]
    return make_app(
        kamu_klinik_csv=str(tmp_path / "veri" / "klinik.csv"),
        sonuc_dizini=str(tmp_path / "veri" / "sonuclar"),
    )


def _csrf_al(client: TestClient) -> str:
    return csrf(client.get(URL).text)


def test_giris_yoksa_sayfa_acilmaz(make_app, tmp_path):  # type: ignore[no-untyped-def]
    app = _app(make_app, tmp_path)
    client = TestClient(app, follow_redirects=False)
    response = client.get(URL)
    assert response.status_code == 303
    assert response.headers["location"] == "/doktor/giris"


def test_gecerli_csv_kaydedilir(make_app, tmp_path):  # type: ignore[no-untyped-def]
    app = _app(make_app, tmp_path)
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    metin = kamu_csv([vaka_satiri("R01-001"), vaka_satiri("R01-002")])
    response = client.post(
        URL,
        data={"csrf_token": _csrf_al(client)},
        files={"klinik_csv": ("klinik.csv", metin.encode("utf-8"), "text/csv")},
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/doktor/veri-yukle?ok=1"
    hedef = tmp_path / "veri" / "klinik.csv"
    assert hedef.is_file()
    assert "R01-001" in hedef.read_text(encoding="utf-8")


def test_bozuk_csv_reddedilir(make_app, tmp_path):  # type: ignore[no-untyped-def]
    app = _app(make_app, tmp_path)
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    response = client.post(
        URL,
        data={"csrf_token": _csrf_al(client)},
        files={"klinik_csv": ("klinik.csv", b"bu bir tablo degil", "text/csv")},
    )
    assert response.status_code == 400
    assert not (tmp_path / "veri" / "klinik.csv").exists()


def test_vakasiz_csv_reddedilir(make_app, tmp_path):  # type: ignore[no-untyped-def]
    app = _app(make_app, tmp_path)
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    response = client.post(
        URL,
        data={"csrf_token": _csrf_al(client)},
        files={"klinik_csv": ("klinik.csv", kamu_csv([]).encode("utf-8"), "text/csv")},
    )
    assert response.status_code == 400
    assert "geçerli vaka bulunamadı" in response.text


def test_gecerli_analiz_json_kaydedilir(make_app, tmp_path):  # type: ignore[no-untyped-def]
    app = _app(make_app, tmp_path)
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    veri = json.dumps({"veri_seti": "kamu", "sayilar": {"n": 211}}).encode("utf-8")
    response = client.post(
        URL,
        data={"csrf_token": _csrf_al(client)},
        files={"analiz_json": ("analiz.json", veri, "application/json")},
    )
    assert response.status_code == 303
    hedef = tmp_path / "veri" / "sonuclar" / "analiz.json"
    assert json.loads(hedef.read_text(encoding="utf-8"))["sayilar"]["n"] == 211


def test_bozuk_json_reddedilir(make_app, tmp_path):  # type: ignore[no-untyped-def]
    app = _app(make_app, tmp_path)
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    response = client.post(
        URL,
        data={"csrf_token": _csrf_al(client)},
        files={"analiz_json": ("analiz.json", b"{bozuk", "application/json")},
    )
    assert response.status_code == 400
    assert not (tmp_path / "veri" / "sonuclar" / "analiz.json").exists()


def test_nesne_olmayan_json_reddedilir(make_app, tmp_path):  # type: ignore[no-untyped-def]
    app = _app(make_app, tmp_path)
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    response = client.post(
        URL,
        data={"csrf_token": _csrf_al(client)},
        files={"analiz_json": ("analiz.json", b"[1, 2, 3]", "application/json")},
    )
    assert response.status_code == 400
    assert "bir nesne" in response.text


def test_hic_dosya_secilmezse_hata_verir(make_app, tmp_path):  # type: ignore[no-untyped-def]
    app = _app(make_app, tmp_path)
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    response = client.post(URL, data={"csrf_token": _csrf_al(client)})
    assert response.status_code == 400
    assert "En az bir dosya" in response.text


def test_csrf_yanlissa_reddedilir(make_app, tmp_path):  # type: ignore[no-untyped-def]
    app = _app(make_app, tmp_path)
    client = TestClient(app, follow_redirects=False)
    _giris(app, client)
    _csrf_al(client)
    response = client.post(
        URL,
        data={"csrf_token": "yanlis"},
        files={"klinik_csv": ("klinik.csv", b"x", "text/csv")},
    )
    assert response.status_code == 403
    assert not (tmp_path / "veri" / "klinik.csv").exists()
