"""Hekimin hastayı ve bağlı kayıtlarını silmesi."""

from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import csrf
from sqlalchemy import func, select
from test_flow import reveal_code
from test_paylasim import _doktor, _hasta, _olcum_ekle, _paylas

from onkokkds.models import (
    AccessCode,
    AuditLog,
    BtIsiGorseli,
    BtSonucu,
    KlinikOlcum,
    MolekulerBulgu,
    Patient,
    PaylasilanSonuc,
)

AD = "Silinecek Hasta"


def _bt_ekle(app, hasta_id: int) -> None:  # type: ignore[no-untyped-def]
    """Sentetik BT özeti ve ısı görseli ekler. Gerçek BT verisi kullanılmaz."""
    with app.state.session_factory() as db:
        bt = BtSonucu(
            patient_id=hasta_id,
            segment_adi="Tumor",
            dilim_sayisi=3,
            piksel_mm="0,7",
            dilim_mm=1.0,
            ozellikler_json="{}",
        )
        db.add(bt)
        db.flush()
        db.add(BtIsiGorseli(bt_sonucu_id=bt.id, png=b"\x89PNG\r\n\x1a\nsahte"))
        db.commit()


def _say(app, model, hasta_id: int) -> int:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        return (
            db.scalar(select(func.count()).select_from(model).where(model.patient_id == hasta_id))
            or 0
        )


def _sil(doktor: TestClient, hasta_id: int, onay: str):  # type: ignore[no-untyped-def]
    sayfa = doktor.get(f"/doktor/hasta/{hasta_id}")
    return doktor.post(
        f"/doktor/hasta/{hasta_id}/sil",
        data={"onay": onay, "csrf_token": csrf(sayfa.text)},
    )


def _hazirla(app):  # type: ignore[no-untyped-def]
    doktor = _doktor(app, "silme1@ornek.com")
    hasta_id = _hasta(doktor, AD)
    _olcum_ekle(doktor, hasta_id)
    _paylas(doktor, hasta_id, "olcum", _olcum_kayit_no(app, hasta_id))
    _bt_ekle(app, hasta_id)
    return doktor, hasta_id


def _olcum_kayit_no(app, hasta_id: int) -> int:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        return db.scalar(select(KlinikOlcum.id).where(KlinikOlcum.patient_id == hasta_id))


def test_silme_hastaya_bagli_tum_kayitlari_kaldirir(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor, hasta_id = _hazirla(app)
    assert _say(app, KlinikOlcum, hasta_id) == 1
    assert _say(app, PaylasilanSonuc, hasta_id) == 1
    assert _say(app, BtSonucu, hasta_id) == 1
    assert _say(app, AccessCode, hasta_id) == 1

    response = _sil(doktor, hasta_id, AD)
    assert response.status_code == 303
    assert response.headers["location"] == "/doktor/hastalar?silindi=1"

    for model in (KlinikOlcum, PaylasilanSonuc, BtSonucu, AccessCode, MolekulerBulgu):
        assert _say(app, model, hasta_id) == 0, model.__tablename__
    with app.state.session_factory() as db:
        assert db.get(Patient, hasta_id) is None
        assert db.scalar(select(func.count()).select_from(BtIsiGorseli)) == 0


def test_silinen_hasta_sayfasi_bulunamaz(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor, hasta_id = _hazirla(app)
    _sil(doktor, hasta_id, AD)
    assert doktor.get(f"/doktor/hasta/{hasta_id}").status_code == 404


def test_yanlis_ad_hicbir_kaydi_silmez(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor, hasta_id = _hazirla(app)
    response = _sil(doktor, hasta_id, "Başka Ad")
    assert response.status_code == 400
    assert "Hiçbir kayıt silinmedi" in response.text
    assert _say(app, KlinikOlcum, hasta_id) == 1
    assert _say(app, BtSonucu, hasta_id) == 1


def test_ad_bosluklari_fark_etmez_ama_harf_farki_eder(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor, hasta_id = _hazirla(app)
    assert _sil(doktor, hasta_id, "  Silinecek   Hasta ").status_code == 303


def test_baska_hekimin_hastasi_silinemez(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor, hasta_id = _hazirla(app)
    diger = _doktor(app, "silme2@ornek.com")
    # Başka hekim hastanın sayfasını göremez. Belirteci kendi sayfasından alır.
    sayfa = diger.get("/doktor/hastalar")
    response = diger.post(
        f"/doktor/hasta/{hasta_id}/sil",
        data={"onay": AD, "csrf_token": csrf(sayfa.text)},
    )
    assert response.status_code == 404
    assert _say(app, KlinikOlcum, hasta_id) == 1


def test_denetim_gunlugu_hasta_adini_icermez(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor, hasta_id = _hazirla(app)
    _sil(doktor, hasta_id, AD)
    with app.state.session_factory() as db:
        kayitlar = db.scalars(select(AuditLog).where(AuditLog.action == "hasta_sil")).all()
        assert len(kayitlar) == 1
        assert kayitlar[0].target == f"hasta:{hasta_id}"
        for kayit in db.scalars(select(AuditLog)).all():
            assert AD not in (kayit.target or "")
            assert AD not in (kayit.detail or "")


def test_silinen_hasta_kodu_ile_panele_girilemez(app, new_client):  # type: ignore[no-untyped-def]
    doktor, hasta_id = _hazirla(app)
    kod = reveal_code(doktor, hasta_id)
    _sil(doktor, hasta_id, AD)

    yeni = new_client()
    sayfa = yeni.get("/hasta/giris")
    response = yeni.post("/hasta/giris", data={"code": kod, "csrf_token": csrf(sayfa.text)})
    assert "/hasta/panel" not in response.headers.get("location", "")


def test_liste_silme_mesajini_gosterir(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor, hasta_id = _hazirla(app)
    _sil(doktor, hasta_id, AD)
    response = doktor.get("/doktor/hastalar?silindi=1")
    assert response.status_code == 200
    assert "Hasta ve bağlı tüm kayıtları silindi." in response.text
