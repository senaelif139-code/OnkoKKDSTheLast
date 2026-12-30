"""Tümör dilimleri ısı tablosu: sayım, renk sınıfları ve hasta detay sayfasındaki görünüm."""

from __future__ import annotations

import json

import numpy as np
from test_paylasim import _doktor, _hasta

from onkokkds.analiz.goruntu import ISI_HU_SINIRLARI, CtHacmi, dilim_isi_tablosu
from onkokkds.isi_gorunum import isi_tablosu_gorunumu
from onkokkds.models import BtSonucu, utcnow


def _hacim_ornegi() -> tuple[CtHacmi, np.ndarray]:
    hu = np.zeros((3, 4, 4))
    hu[0] = -500.0  # [-1024, -300) kutusu
    hu[1] = 800.0  # 300 üstü; son kutuya kırpılır
    hu[2] = 50.0  # [0, 100) kutusu
    maske = np.zeros((3, 4, 4), dtype=bool)
    maske[0, 0:2, 0:2] = True  # 4 voksel
    maske[1, 0, 0] = True  # 1 voksel
    maske[2, 1:3, 1:3] = True  # 4 voksel
    hacim = CtHacmi(hu=hu, piksel_mm=(0.5, 0.5), dilim_mm=1.0, sop_uidler=())
    return hacim, maske


def test_dilim_isi_sayilari_dogru():
    hacim, maske = _hacim_ornegi()
    isi = dilim_isi_tablosu(hacim, maske)

    assert isi["sinirlar"] == list(ISI_HU_SINIRLARI)
    satirlar = isi["satirlar"]
    assert [s["dilim"] for s in satirlar] == [1, 2, 3]
    assert satirlar[0]["sayilar"] == [4, 0, 0, 0, 0, 0]
    assert satirlar[1]["sayilar"] == [0, 0, 0, 0, 0, 1]
    assert satirlar[2]["sayilar"] == [0, 0, 0, 4, 0, 0]
    assert satirlar[0]["alan_mm2"] == 1.0
    assert sum(sum(s["sayilar"]) for s in satirlar) == int(maske.sum())


def test_maskesiz_dilim_tabloya_girmez():
    hacim, maske = _hacim_ornegi()
    maske[:] = False
    maske[2, 0, 0] = True
    isi = dilim_isi_tablosu(hacim, maske)
    assert [s["dilim"] for s in isi["satirlar"]] == [3]


def test_gorunum_etiket_ve_renk_sinifi():
    isi = {
        "sinirlar": list(ISI_HU_SINIRLARI),
        "satirlar": [{"dilim": 1, "alan_mm2": 1.0, "sayilar": [4, 0, 0, 0, 0, 2]}],
    }
    gorunum = isi_tablosu_gorunumu(isi)

    assert len(gorunum["etiketler"]) == 6
    assert gorunum["etiketler"][0] == "-1024 ile -300"
    assert gorunum["etiketler"][-1] == "300 ve üzeri"
    siniflar = [h["sinif"] for h in gorunum["satirlar"][0]["hucreler"]]
    assert siniflar == [9, 0, 0, 0, 0, 5]


def test_bos_tablo_none_doner():
    assert isi_tablosu_gorunumu(None) is None
    assert isi_tablosu_gorunumu({"sinirlar": [], "satirlar": []}) is None


def test_detay_sayfasinda_isi_tablosu_gorunur(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "isi1@ornek.com")
    hasta_id = _hasta(doktor)
    hacim, maske = _hacim_ornegi()
    ozellik = {
        "birinci_derece": {"hacim_mm3": 1.0},
        "dilim_isi": dilim_isi_tablosu(hacim, maske),
    }
    with app.state.session_factory() as db:
        db.add(
            BtSonucu(
                patient_id=hasta_id,
                created_at=utcnow(),
                segment_adi="Tumor",
                dilim_sayisi=3,
                piksel_mm="0.500 x 0.500",
                dilim_mm=1.0,
                ozellikler_json=json.dumps(ozellik),
            )
        )
        db.commit()

    sayfa = doktor.get(f"/doktor/hasta/{hasta_id}")
    assert sayfa.status_code == 200
    assert "Tümör dilimleri ısı tablosu" in sayfa.text
    assert 'class="isi-9"' in sayfa.text
    assert "tanı değildir" in sayfa.text


def test_eski_kayitta_isi_tablosu_olmadan_sayfa_acilir(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "isi2@ornek.com")
    hasta_id = _hasta(doktor)
    with app.state.session_factory() as db:
        db.add(
            BtSonucu(
                patient_id=hasta_id,
                created_at=utcnow(),
                segment_adi="Tumor",
                dilim_sayisi=3,
                piksel_mm="0.500 x 0.500",
                dilim_mm=1.0,
                ozellikler_json=json.dumps({"birinci_derece": {"hacim_mm3": 1.0}}),
            )
        )
        db.commit()

    sayfa = doktor.get(f"/doktor/hasta/{hasta_id}")
    assert sayfa.status_code == 200
    assert "Tümör dilimleri ısı tablosu" not in sayfa.text


def test_kucuk_dilim_uyarisi_verilir():
    hacim, maske = _hacim_ornegi()  # 4 x 4 piksel dilimler
    isi = dilim_isi_tablosu(hacim, maske)
    assert isi["en_kucuk_kenar"] == 4
    assert isi_tablosu_gorunumu(isi)["kucuk_dilim"] is True


def test_buyuk_dilimde_uyari_verilmez():
    hu = np.zeros((2, 512, 512))
    maske = np.zeros((2, 512, 512), dtype=bool)
    maske[0, 10, 10] = True
    hacim = CtHacmi(hu=hu, piksel_mm=(0.7, 0.7), dilim_mm=2.5, sop_uidler=())
    isi = dilim_isi_tablosu(hacim, maske)
    assert isi_tablosu_gorunumu(isi)["kucuk_dilim"] is False


def test_eski_kayitta_kucuk_dilim_uyarisi_yoktur():
    isi = {
        "sinirlar": list(ISI_HU_SINIRLARI),
        "satirlar": [{"dilim": 1, "alan_mm2": 1.0, "sayilar": [1, 0, 0, 0, 0, 0]}],
    }
    assert isi_tablosu_gorunumu(isi)["kucuk_dilim"] is False


def test_detay_sayfasinda_kucuk_dilim_uyarisi_gorunur(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "isi3@ornek.com")
    hasta_id = _hasta(doktor)
    hacim, maske = _hacim_ornegi()
    ozellik = {
        "birinci_derece": {"hacim_mm3": 1.0},
        "dilim_isi": dilim_isi_tablosu(hacim, maske),
    }
    with app.state.session_factory() as db:
        db.add(
            BtSonucu(
                patient_id=hasta_id,
                created_at=utcnow(),
                segment_adi="Tumor",
                dilim_sayisi=3,
                piksel_mm="0.500 x 0.500",
                dilim_mm=1.0,
                ozellikler_json=json.dumps(ozellik),
            )
        )
        db.commit()

    sayfa = doktor.get(f"/doktor/hasta/{hasta_id}")
    assert "Bu BT dilimleri çok küçük" in sayfa.text
    assert "yorumlanmaz" in sayfa.text
