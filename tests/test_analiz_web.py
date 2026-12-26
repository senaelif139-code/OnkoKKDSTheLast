"""Web: sonuç sayfası, kamu vaka listesi, hekim kararı kaydı ve yetki kontrolleri."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from helpers import csrf, kamu_csv, vaka_satiri
from sqlalchemy import select

from onkokkds.analiz.demo import calistir
from onkokkds.models import AuditLog, HekimKarari
from onkokkds.services import register_doctor

PAROLA = "cok-guclu-parola-2026"


def _istemci(app):  # type: ignore[no-untyped-def]
    return TestClient(app, follow_redirects=False)


def _csv_dosyasi(tmp_path: Path) -> Path:
    """Sentetik vakalar: her iki EGFR grubunda da çapraz doğrulamaya yetecek kadar vaka var."""
    satirlar = [
        vaka_satiri("R01-001", egfr="Mutant", sigara="Nonsmoker", cinsiyet="Female"),
        vaka_satiri("R01-002", egfr="Unknown", sigara="Former", cinsiyet="Male"),
        vaka_satiri("R01-003", histoloji="Squamous cell carcinoma", egfr="Wildtype"),
    ]
    for i in range(4, 25):
        pozitif = i % 3 == 0
        satirlar.append(
            vaka_satiri(
                f"R01-{i:03d}",
                egfr="Mutant" if pozitif else "Wildtype",
                sigara="Nonsmoker" if pozitif else ("Former" if i % 2 else "Current"),
                cinsiyet="Female" if pozitif else "Male",
                yas=str(55 + i % 15),
            )
        )
    yol = tmp_path / "klinik.csv"
    yol.write_text(kamu_csv(satirlar), encoding="utf-8")
    return yol


@pytest.fixture
def web(make_app, tmp_path: Path):  # type: ignore[no-untyped-def]
    csv_yolu = _csv_dosyasi(tmp_path)
    sonuc_dizini = tmp_path / "results"
    app = make_app(kamu_klinik_csv=str(csv_yolu), sonuc_dizini=str(sonuc_dizini))
    return app, csv_yolu, sonuc_dizini


def _doktor(app, email: str) -> int:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        return register_doctor(db, email, "Dr. Test", PAROLA).id


def _giris(client: TestClient, email: str) -> None:
    sayfa = client.get("/doktor/giris")
    yanit = client.post(
        "/doktor/giris",
        data={"email": email, "password": PAROLA, "csrf_token": csrf(sayfa.text)},
    )
    assert yanit.status_code == 303


# --- Herkese açık sonuç sayfası ----------------------------------------------


def test_sonuclar_demo_calismadiysa_yonlendirme_metni(web) -> None:  # type: ignore[no-untyped-def]
    app, _, _ = web
    yanit = _istemci(app).get("/sonuclar")
    assert yanit.status_code == 200
    assert "henüz çalıştırılmadı" in yanit.text


def test_sonuclar_demo_sonrasi_metrikleri_gosterir(web) -> None:  # type: ignore[no-untyped-def]
    app, csv_yolu, sonuc_dizini = web
    calistir(csv_yolu, sonuc_dizini)

    yanit = _istemci(app).get("/sonuclar")
    assert yanit.status_code == 200
    assert "Hekim kararının yerini almaz" in yanit.text
    assert "AUC" in yanit.text
    assert "ESMO-EGFR-01" in yanit.text or "Eşleşen kural yok" in yanit.text


def test_rapor_dosyasi_yoksa_404_varsa_200(web) -> None:  # type: ignore[no-untyped-def]
    app, csv_yolu, sonuc_dizini = web
    istemci = _istemci(app)
    assert istemci.get("/sonuclar/rapor").status_code == 404
    calistir(csv_yolu, sonuc_dizini)
    yanit = istemci.get("/sonuclar/rapor")
    assert yanit.status_code == 200
    assert "noindex" in yanit.text


# --- Kamu vakaları: yetki ----------------------------------------------------


def test_kamu_vakalari_giris_olmadan_hekim_girisine_yonlenir(web) -> None:  # type: ignore[no-untyped-def]
    app, _, _ = web
    yanit = _istemci(app).get("/doktor/kamu-vakalari")
    assert yanit.status_code == 303
    assert yanit.headers["location"] == "/doktor/giris"


def test_kamu_vakalari_listesi_hekim_girisiyle(web) -> None:  # type: ignore[no-untyped-def]
    app, _, _ = web
    _doktor(app, "dr.a@ornek.com")
    istemci = _istemci(app)
    _giris(istemci, "dr.a@ornek.com")
    yanit = istemci.get("/doktor/kamu-vakalari")
    assert yanit.status_code == 200
    assert "R01-001" in yanit.text
    assert "hasta verisi değildir" in yanit.text


def test_kamu_vaka_detayi_oneri_ve_dogrulama_durumunu_gosterir(web) -> None:  # type: ignore[no-untyped-def]
    app, _, _ = web
    _doktor(app, "dr.a@ornek.com")
    istemci = _istemci(app)
    _giris(istemci, "dr.a@ornek.com")
    yanit = istemci.get("/doktor/kamu-vakalari/R01-002")
    assert yanit.status_code == 200
    assert "ESMO-EGFR-02" in yanit.text
    assert "taslak, doğrulanmadı" in yanit.text
    assert "Hekim değerlendirmesi gerekir" in yanit.text
    assert "ölçümü bu vakada yok" in yanit.text  # Yan etki ölçümü yok, açıkça söylenir


def test_bilinmeyen_vaka_404(web) -> None:  # type: ignore[no-untyped-def]
    app, _, _ = web
    _doktor(app, "dr.a@ornek.com")
    istemci = _istemci(app)
    _giris(istemci, "dr.a@ornek.com")
    assert istemci.get("/doktor/kamu-vakalari/YOK-999").status_code == 404
    assert istemci.get("/doktor/kamu-vakalari/%3Cscript%3E").status_code == 404


def test_csv_yoksa_liste_uyari_verir(make_app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    app = make_app(kamu_klinik_csv=str(tmp_path / "yok.csv"))
    _doktor(app, "dr.a@ornek.com")
    istemci = _istemci(app)
    _giris(istemci, "dr.a@ornek.com")
    yanit = istemci.get("/doktor/kamu-vakalari")
    assert "Kamu klinik veri seti bulunamadı" in yanit.text


# --- Hekim kararı kaydı -------------------------------------------------------


def _karar_gonder(istemci: TestClient, vaka: str, kural: str, karar: str, not_metni: str = ""):  # type: ignore[no-untyped-def]
    sayfa = istemci.get(f"/doktor/kamu-vakalari/{vaka}")
    return istemci.post(
        f"/doktor/kamu-vakalari/{vaka}/karar",
        data={
            "csrf_token": csrf(sayfa.text),
            "kural_id": kural,
            "karar": karar,
            "not_metni": not_metni,
        },
    )


def test_karar_kaydedilir_ve_denetim_kaydina_yazilir(web) -> None:  # type: ignore[no-untyped-def]
    app, _, _ = web
    doktor_id = _doktor(app, "dr.a@ornek.com")
    istemci = _istemci(app)
    _giris(istemci, "dr.a@ornek.com")

    yanit = _karar_gonder(istemci, "R01-002", "ESMO-EGFR-02", "kabul", "Test sonucu bekleniyor")
    assert yanit.status_code == 303
    assert yanit.headers["location"] == "/doktor/kamu-vakalari/R01-002?kayit=1"

    with app.state.session_factory() as db:
        karar = db.scalars(select(HekimKarari)).one()
        assert karar.doctor_id == doktor_id
        assert karar.vaka_no == "R01-002"
        assert karar.kural_id == "ESMO-EGFR-02"
        assert karar.karar == "kabul"
        assert karar.not_metni == "Test sonucu bekleniyor"
        log = db.scalars(select(AuditLog).where(AuditLog.action == "hekim_karari")).one()
        assert log.actor == f"doktor:{doktor_id}"
        assert log.target == "vaka:R01-002"
        assert log.detail == "ESMO-EGFR-02:kabul"


def test_olmayan_oneri_kimligi_reddedilir(web) -> None:  # type: ignore[no-untyped-def]
    app, _, _ = web
    _doktor(app, "dr.a@ornek.com")
    istemci = _istemci(app)
    _giris(istemci, "dr.a@ornek.com")
    yanit = _karar_gonder(istemci, "R01-002", "UYDURMA-99", "kabul")
    assert yanit.status_code == 400


def test_gecersiz_karar_ve_uzun_not_reddedilir(web) -> None:  # type: ignore[no-untyped-def]
    app, _, _ = web
    _doktor(app, "dr.a@ornek.com")
    istemci = _istemci(app)
    _giris(istemci, "dr.a@ornek.com")
    assert _karar_gonder(istemci, "R01-002", "ESMO-EGFR-02", "belki").status_code == 400
    assert _karar_gonder(istemci, "R01-002", "ESMO-EGFR-02", "kabul", "x" * 501).status_code == 400


def test_karar_formu_csrf_olmadan_reddedilir(web) -> None:  # type: ignore[no-untyped-def]
    app, _, _ = web
    _doktor(app, "dr.a@ornek.com")
    istemci = _istemci(app)
    _giris(istemci, "dr.a@ornek.com")
    yanit = istemci.post(
        "/doktor/kamu-vakalari/R01-002/karar",
        data={"csrf_token": "yanlis", "kural_id": "ESMO-EGFR-02", "karar": "kabul"},
    )
    assert yanit.status_code == 403


def test_karar_gorunurlugu_hekimler_arasi_ayrilir(web) -> None:  # type: ignore[no-untyped-def]
    app, _, _ = web
    _doktor(app, "dr.a@ornek.com")
    _doktor(app, "dr.b@ornek.com")

    a = _istemci(app)
    _giris(a, "dr.a@ornek.com")
    _karar_gonder(a, "R01-002", "ESMO-EGFR-02", "reddet", "Bu hekimin notu")

    b = _istemci(app)
    _giris(b, "dr.b@ornek.com")
    sayfa = b.get("/doktor/kamu-vakalari/R01-002")
    assert "Bu hekimin notu" not in sayfa.text
    assert "Bu vaka için kayıtlı kararınız yok" in sayfa.text

    sahibi = a.get("/doktor/kamu-vakalari/R01-002")
    assert "Bu hekimin notu" in sahibi.text
