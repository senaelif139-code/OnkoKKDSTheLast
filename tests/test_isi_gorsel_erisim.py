"""Isı görselinin saklanması, erişim kuralları ve hekim sayfasında gösterimi."""

from __future__ import annotations

import json

from sqlalchemy import select
from test_isi_gorseli import _ornek
from test_paylasim import _doktor, _hasta

from onkokkds.analiz.goruntu import dilim_isi_tablosu
from onkokkds.analiz.isi_gorseli import isi_montaji_png
from onkokkds.models import BtIsiGorseli, BtSonucu, utcnow


def _bt_ve_gorsel_ekle(app, hasta_id: int) -> int:  # type: ignore[no-untyped-def]
    hacim, maske = _ornek(3)
    ozellik = {
        "birinci_derece": {"hacim_mm3": 1.0},
        "dilim_isi": dilim_isi_tablosu(hacim, maske),
    }
    with app.state.session_factory() as db:
        kayit = BtSonucu(
            patient_id=hasta_id,
            created_at=utcnow(),
            segment_adi="Tumor",
            dilim_sayisi=3,
            piksel_mm="0.500 x 0.500",
            dilim_mm=1.0,
            ozellikler_json=json.dumps(ozellik),
        )
        db.add(kayit)
        db.flush()
        db.add(
            BtIsiGorseli(
                bt_sonucu_id=kayit.id,
                created_at=utcnow(),
                png=isi_montaji_png(hacim, maske),
            )
        )
        db.commit()
        return kayit.id


def test_gorsel_sahip_hekime_png_olarak_doner(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "gorsel1@ornek.com")
    hasta_id = _hasta(doktor)
    bt_no = _bt_ve_gorsel_ekle(app, hasta_id)

    response = doktor.get(f"/doktor/bt/{bt_no}/isi.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_gorsel_baska_hekime_kapali(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    sahip = _doktor(app, "gorsel2@ornek.com")
    hasta_id = _hasta(sahip)
    bt_no = _bt_ve_gorsel_ekle(app, hasta_id)

    baskasi = _doktor(app, "gorsel3@ornek.com")
    response = baskasi.get(f"/doktor/bt/{bt_no}/isi.png")
    assert response.status_code == 404


def test_gorseli_olmayan_kayit_404(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "gorsel4@ornek.com")
    hasta_id = _hasta(doktor)
    with app.state.session_factory() as db:
        kayit = BtSonucu(
            patient_id=hasta_id,
            created_at=utcnow(),
            segment_adi="Tumor",
            dilim_sayisi=1,
            piksel_mm="0.5 x 0.5",
            dilim_mm=1.0,
            ozellikler_json=json.dumps({"birinci_derece": {}}),
        )
        db.add(kayit)
        db.commit()
        bt_no = kayit.id
    assert doktor.get(f"/doktor/bt/{bt_no}/isi.png").status_code == 404


def test_hekim_sayfasinda_gorsel_etiketi_var(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "gorsel5@ornek.com")
    hasta_id = _hasta(doktor)
    bt_no = _bt_ve_gorsel_ekle(app, hasta_id)

    sayfa = doktor.get(f"/doktor/hasta/{hasta_id}")
    assert f"/doktor/bt/{bt_no}/isi.png" in sayfa.text
    with app.state.session_factory() as db:
        assert len(db.scalars(select(BtIsiGorseli)).all()) == 1
