"""Histoloji ve moleküler bulgu: değer kontrolü, kural eşleşmesi ve hekim erişimi."""

from __future__ import annotations

import pytest
from helpers import csrf
from test_paylasim import _doktor, _hasta, _hasta_istemcisi

from onkokkds.molekuler import MolekulerHatasi, bulgu_dogrula, degerlendir


def _kimlikler(oneriler: list[dict]) -> list[str]:  # type: ignore[type-arg]
    return [o["kural_id"] for o in oneriler]


# --- Değer kontrolü ----------------------------------------------------------


def test_secim_kural_degerine_cevrilir():
    assert bulgu_dogrula("EGFR", "test edilmedi") == "test_edilmedi"
    assert bulgu_dogrula("Histoloji", "skuamöz") == "skuamoz"


def test_alana_uygun_olmayan_sonuc_reddedilir():
    with pytest.raises(MolekulerHatasi):
        bulgu_dogrula("Histoloji", "pozitif")
    with pytest.raises(MolekulerHatasi):
        bulgu_dogrula("EGFR", "adenokarsinom")


def test_listede_olmayan_alan_reddedilir():
    with pytest.raises(MolekulerHatasi):
        bulgu_dogrula("Bilinmeyen", "pozitif")


# --- Kural eşleşmesi ---------------------------------------------------------


def test_adenokarsinom_egfr_pozitif_kurallari_eslesir():
    kimlikler = _kimlikler(degerlendir({"histoloji": "adenokarsinom", "egfr": "pozitif"}))
    assert "ESMO-EGFR-01" in kimlikler
    assert "ILAC-EGFR-01" in kimlikler


def test_ilac_onerisi_sinif_duzeyinde_kalir():
    oneriler = degerlendir({"histoloji": "adenokarsinom", "egfr": "pozitif"})
    ilac = next(o for o in oneriler if o["kural_id"] == "ILAC-EGFR-01")
    assert ilac["ilac_sinifi"] == "EGFR tirozin kinaz inhibitörü"
    assert "mg" not in ilac["metin"]


def test_egfr_test_edilmediyse_uyari_verir():
    oneriler = degerlendir({"histoloji": "adenokarsinom", "egfr": "test_edilmedi"})
    uyari = next(o for o in oneriler if o["kural_id"] == "ESMO-EGFR-02")
    assert uyari["seviye_adi"] == "Uyarı"


def test_skuamoz_histolojide_egfr_kurali_eslesmez():
    kimlikler = _kimlikler(degerlendir({"histoloji": "skuamoz", "egfr": "pozitif"}))
    assert "ESMO-EGFR-01" not in kimlikler
    assert "ILAC-EGFR-01" not in kimlikler


def test_kurallar_taslak_olarak_isaretlenir():
    oneriler = degerlendir({"histoloji": "adenokarsinom", "egfr": "pozitif"})
    assert all(o["dogrulandi"] is False for o in oneriler)


# --- Hekim erişimi (uçtan uca) -----------------------------------------------


def test_hekim_bulgu_ekler_ve_kural_sonucunu_gorur(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "mol1@ornek.com")
    hasta_id = _hasta(doktor)
    sayfa = doktor.get(f"/doktor/hasta/{hasta_id}")
    for alan, sonuc in (("Histoloji", "adenokarsinom"), ("EGFR", "pozitif")):
        yanit = doktor.post(
            f"/doktor/hasta/{hasta_id}/molekuler",
            data={"alan": alan, "sonuc": sonuc, "csrf_token": csrf(sayfa.text)},
        )
        assert yanit.status_code == 303

    goruntu = doktor.get(f"/doktor/hasta/{hasta_id}")
    assert "Kural değerlendirmesi" in goruntu.text
    assert "EGFR mutasyonu pozitif" in goruntu.text
    assert "Taslak, kaynak doğrulanmadı" in goruntu.text
    assert "Bu bölüm tanı koymaz" in goruntu.text


def test_gecersiz_bulgu_400_doner(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "mol2@ornek.com")
    hasta_id = _hasta(doktor)
    sayfa = doktor.get(f"/doktor/hasta/{hasta_id}")
    yanit = doktor.post(
        f"/doktor/hasta/{hasta_id}/molekuler",
        data={"alan": "Histoloji", "sonuc": "pozitif", "csrf_token": csrf(sayfa.text)},
    )
    assert yanit.status_code == 400


def test_baska_hekim_bulguyu_goremez(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    sahip = _doktor(app, "mol3@ornek.com")
    hasta_id = _hasta(sahip)
    sayfa = sahip.get(f"/doktor/hasta/{hasta_id}")
    sahip.post(
        f"/doktor/hasta/{hasta_id}/molekuler",
        data={"alan": "EGFR", "sonuc": "pozitif", "csrf_token": csrf(sayfa.text)},
    )
    baskasi = _doktor(app, "mol4@ornek.com")
    assert baskasi.get(f"/doktor/hasta/{hasta_id}").status_code == 404


def test_bulgu_hasta_panelinde_gorunmez(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "mol5@ornek.com")
    hasta_id = _hasta(doktor)
    sayfa = doktor.get(f"/doktor/hasta/{hasta_id}")
    doktor.post(
        f"/doktor/hasta/{hasta_id}/molekuler",
        data={"alan": "EGFR", "sonuc": "pozitif", "csrf_token": csrf(sayfa.text)},
    )
    hasta = _hasta_istemcisi(app, doktor, hasta_id)
    panel = hasta.get("/hasta/panel")
    assert panel.status_code == 200
    assert "Kural değerlendirmesi" not in panel.text
    assert "EGFR" not in panel.text
