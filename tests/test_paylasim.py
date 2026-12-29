"""Hekimin sonucu hasta paneline açması: yalnızca açılan sonuç hastada görünür."""

from __future__ import annotations

import json
import re

from fastapi.testclient import TestClient
from helpers import csrf
from sqlalchemy import select
from test_flow import patient_login, reveal_code

from onkokkds.models import BtSonucu, KlinikOlcum, PaylasilanSonuc, utcnow
from onkokkds.services import register_doctor

PAROLA = "cok-guclu-parola-2026"


def _doktor(app, email: str) -> TestClient:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        register_doctor(db, email, "Dr. Paylaşım", PAROLA)
    client = TestClient(app, follow_redirects=False)
    sayfa = client.get("/doktor/giris")
    client.post(
        "/doktor/giris",
        data={"email": email, "password": PAROLA, "csrf_token": csrf(sayfa.text)},
    )
    return client


def _hasta(doktor: TestClient, ad: str = "Test Hastası Paylaşım") -> int:
    sayfa = doktor.get("/doktor/hastalar")
    response = doktor.post(
        "/doktor/hastalar",
        data={"display_name": ad, "csrf_token": csrf(sayfa.text)},
    )
    eslesme = re.search(r"/doktor/hasta/(\d+)", response.headers["location"])
    assert eslesme
    return int(eslesme.group(1))


def _olcum_ekle(doktor: TestClient, hasta_id: int) -> None:
    sayfa = doktor.get(f"/doktor/hasta/{hasta_id}")
    response = doktor.post(
        f"/doktor/hasta/{hasta_id}/olcum",
        data={"alan": "QTc (ms)", "deger": "420", "csrf_token": csrf(sayfa.text)},
    )
    assert response.status_code == 303


def _paylas(doktor: TestClient, hasta_id: int, kaynak: str, kayit_no: int, islem: str = "paylas"):  # type: ignore[no-untyped-def]
    sayfa = doktor.get(f"/doktor/hasta/{hasta_id}")
    return doktor.post(
        f"/doktor/hasta/{hasta_id}/paylasim",
        data={
            "kaynak": kaynak,
            "kaynak_id": str(kayit_no),
            "islem": islem,
            "csrf_token": csrf(sayfa.text),
        },
    )


def _olcum_no(app) -> int:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        return db.scalars(select(KlinikOlcum.id)).first()


def _hasta_istemcisi(app, doktor: TestClient, hasta_id: int) -> TestClient:  # type: ignore[no-untyped-def]
    code = reveal_code(doktor, hasta_id)
    hasta = TestClient(app, follow_redirects=False)
    patient_login(hasta, code)
    return hasta


def test_paylasilmayan_sonuc_hastada_gorunmez(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "paylasim1@ornek.com")
    hasta_id = _hasta(doktor)
    _olcum_ekle(doktor, hasta_id)
    hasta = _hasta_istemcisi(app, doktor, hasta_id)

    panel = hasta.get("/hasta/panel")
    assert panel.status_code == 200
    assert "Henüz paylaşılmış bir sonuç yok" in panel.text
    assert "420" not in panel.text


def test_paylasilan_olcum_panelde_gorunur_ve_geri_alininca_kalkar(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "paylasim2@ornek.com")
    hasta_id = _hasta(doktor)
    _olcum_ekle(doktor, hasta_id)
    kayit_no = _olcum_no(app)
    hasta = _hasta_istemcisi(app, doktor, hasta_id)

    response = _paylas(doktor, hasta_id, "olcum", kayit_no)
    assert response.status_code == 303
    assert response.headers["location"] == f"/doktor/hasta/{hasta_id}?paylasim=paylas"

    panel = hasta.get("/hasta/panel")
    assert "EKG ve kan değerleri" in panel.text
    assert "QTc (ms)" in panel.text
    assert "420" in panel.text

    detay = doktor.get(f"/doktor/hasta/{hasta_id}")
    assert "Paylaşımı kaldır" in detay.text

    _paylas(doktor, hasta_id, "olcum", kayit_no, islem="geri_al")
    panel = hasta.get("/hasta/panel")
    assert "420" not in panel.text
    assert "Henüz paylaşılmış bir sonuç yok" in panel.text


def test_paylasilan_bt_olcumu_gorunur_ama_bolge_adi_gorunmez(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "paylasim3@ornek.com")
    hasta_id = _hasta(doktor)
    with app.state.session_factory() as db:
        db.add(
            BtSonucu(
                patient_id=hasta_id,
                created_at=utcnow(),
                segment_adi="Tumor",
                dilim_sayisi=3,
                piksel_mm="0.5 x 0.5",
                dilim_mm=1.0,
                ozellikler_json=json.dumps(
                    {"birinci_derece": {"hacim_mm3": 3.0}, "glcm_2b_dilim_ortalamasi": {}}
                ),
            )
        )
        db.commit()
        bt_no = db.scalars(select(BtSonucu.id)).first()
    hasta = _hasta_istemcisi(app, doktor, hasta_id)

    _paylas(doktor, hasta_id, "bt", bt_no)
    panel = hasta.get("/hasta/panel")
    assert "BT görüntüsünden ölçülen değerler" in panel.text
    assert "3.0" in panel.text
    # Bölge adı (Tumor) hastaya gösterilmez: tanı gibi okunabilir.
    assert "Tumor" not in panel.text


def test_baska_hekimin_hastasina_paylasim_yapilamaz(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    sahip = _doktor(app, "paylasim4@ornek.com")
    hasta_id = _hasta(sahip)
    _olcum_ekle(sahip, hasta_id)
    kayit_no = _olcum_no(app)

    baskasi = _doktor(app, "paylasim5@ornek.com")
    sayfa = baskasi.get("/doktor/hastalar")
    response = baskasi.post(
        f"/doktor/hasta/{hasta_id}/paylasim",
        data={
            "kaynak": "olcum",
            "kaynak_id": str(kayit_no),
            "islem": "paylas",
            "csrf_token": csrf(sayfa.text),
        },
    )
    assert response.status_code == 404
    with app.state.session_factory() as db:
        assert db.scalars(select(PaylasilanSonuc)).all() == []


def test_baska_hastanin_kaydi_paylasilamaz(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "paylasim6@ornek.com")
    hasta_a = _hasta(doktor, "Hasta A")
    hasta_b = _hasta(doktor, "Hasta B")
    _olcum_ekle(doktor, hasta_a)
    kayit_no = _olcum_no(app)

    response = _paylas(doktor, hasta_b, "olcum", kayit_no)
    assert response.status_code == 404


def test_gecersiz_kaynak_reddedilir(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "paylasim7@ornek.com")
    hasta_id = _hasta(doktor)
    response = _paylas(doktor, hasta_id, "baska", 1)
    assert response.status_code == 400


def test_csrf_yanlissa_reddedilir(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "paylasim8@ornek.com")
    hasta_id = _hasta(doktor)
    response = doktor.post(
        f"/doktor/hasta/{hasta_id}/paylasim",
        data={"kaynak": "olcum", "kaynak_id": "1", "islem": "paylas", "csrf_token": "yanlis"},
    )
    assert response.status_code == 403
