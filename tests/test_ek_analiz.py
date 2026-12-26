"""Ek doğrulama, RECIST, deneysel simülasyon ve ilaç sınıfı önerisi testleri.

Sayılar elle hesaplanmıştır. Gerçek veri kullanılmaz, sentetik kohort sabit tohumla üretilir.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from onkokkds.analiz.direnc import yanit_serisi, yanit_siniflandir
from onkokkds.analiz.ek_dogrulama import (
    alt_gruplar,
    artimli_deger,
    eksik_veri_duyarlilik,
    kesifsel_kalibrasyon,
    merkezler_arasi,
    tekrarli_cv,
)
from onkokkds.analiz.kural_motoru import molekuler_oneriler
from onkokkds.analiz.simulasyon import Parametreler, deneysel_ornek, simule_et
from onkokkds.klinik_veri import KlinikKayit


def _kayit(
    no: str,
    merkez: str | None = "Stanford",
    yas: int | None = 60,
    cinsiyet: str | None = "Male",
    sigara: str | None = "Former",
    histoloji: str | None = "adenokarsinom",
    egfr: str | None = "pozitif",
    alk: str | None = None,
) -> KlinikKayit:
    return KlinikKayit(
        hasta_no=no,
        merkez=merkez,
        yas=yas,
        cinsiyet=cinsiyet,
        sigara=sigara,
        kilo_lb=None,
        histoloji=histoloji,
        egfr=egfr,
        kras=None,
        alk=alk,
        t_evre=None,
        n_evre=None,
        m_evre=None,
        nuks=None,
        durum=None,
        olum_gunu=None,
        ct_tarihi=None,
    )


def _kohort(merkez: str, n: int, rng: np.random.Generator, prefix: str) -> list[KlinikKayit]:
    """Yaşı sınıfı ayıran sentetik kohort. Pozitiflerde yaş ortalaması daha düşüktür."""
    kayitlar = []
    for i in range(n):
        pozitif = i % 2 == 0
        yas = int(round(rng.normal(50 if pozitif else 65, 6)))
        cinsiyet = "Female" if rng.random() < 0.5 else "Male"
        sigara = ["Nonsmoker", "Former", "Current"][int(rng.integers(0, 3))]
        kayitlar.append(
            _kayit(
                f"{prefix}-{i}",
                merkez=merkez,
                yas=yas,
                cinsiyet=cinsiyet,
                sigara=sigara,
                egfr="pozitif" if pozitif else "negatif",
            )
        )
    return kayitlar


# --- RECIST 1.1 -----------------------------------------------------------------


def test_recist_pr_tam_yuzde_otuz_azalma_dahil() -> None:
    assert yanit_siniflandir(100, 100, 70).kategori == "PR"


def test_recist_sd_yetersiz_azalma() -> None:
    assert yanit_siniflandir(100, 100, 80).kategori == "SD"


def test_recist_cr_toplam_sifir() -> None:
    assert yanit_siniflandir(100, 100, 0).kategori == "CR"


def test_recist_pd_nadirdan_yuzde_yirmi_ve_bes_mm() -> None:
    # Nadir 60, mevcut 72: +12 mm, nadirin %20'si 12 mm. Koşul sağlanır.
    assert yanit_siniflandir(100, 60, 72).kategori == "PD"


def test_recist_yuzde_yirmi_altinda_pd_degil() -> None:
    # +11 mm, nadirin %18'i. Baz 100'e göre 71 > 70 olduğundan PR de değil, SD.
    assert yanit_siniflandir(100, 60, 71).kategori == "SD"


def test_recist_mutlak_bes_mm_sarti() -> None:
    # Nadir 10, mevcut 12: yüzde 20 sağlanır ama mutlak artış 2 mm, 5 mm'den azdır.
    # Baz 100'e göre PR olur.
    assert yanit_siniflandir(100, 10, 12).kategori == "PR"


def test_recist_yeni_lezyon_her_zaman_pd() -> None:
    sonuc = yanit_siniflandir(100, 50, 50, yeni_lezyon=True)
    assert sonuc.kategori == "PD"
    assert sonuc.hekim_degerlendirmesi_gerekir is True


def test_recist_seri_nadir_guncellenir() -> None:
    sonuclar = yanit_serisi(100, [(60, False), (72, False)])
    assert [s.kategori for s in sonuclar] == ["PR", "PD"]


def test_recist_gecersiz_girdi_reddedilir() -> None:
    with pytest.raises(ValueError):
        yanit_siniflandir(0, 0, 0)
    with pytest.raises(ValueError):
        yanit_siniflandir(100, 120, 90)


# --- Deneysel simülasyon ------------------------------------------------------------


def test_simulasyon_tedavisiz_logistik_cozum_ile_ayni() -> None:
    p = Parametreler(
        r=0.1, r_r=0.1, K=1000.0, d=0.0, s0=10.0, r0=0.0, tedavi_baslangic=0.0, tedavi_bitis=0.0
    )
    sonuc = simule_et(p, t_son=50.0, adim=0.5)
    t = np.asarray(sonuc["t_gun"])
    analitik = 1000 * 10 * np.exp(0.1 * t) / (1000 + 10 * (np.exp(0.1 * t) - 1))
    assert np.max(np.abs(np.asarray(sonuc["duyarli"]) - analitik)) < 1e-2


def test_simulasyon_direnc_yoksa_dirençli_popülasyon_sifir_kalir() -> None:
    p = Parametreler(
        r=0.05, r_r=0.05, K=500.0, d=0.2, s0=100.0, r0=0.0, tedavi_baslangic=0.0, tedavi_bitis=40.0
    )
    sonuc = simule_et(p, t_son=40.0, adim=1.0)
    assert max(sonuc["dirençli"]) == 0.0


def test_simulasyon_tedavi_suresince_direnc_orani_artar() -> None:
    p = Parametreler(
        r=0.05,
        r_r=0.05,
        K=1000.0,
        d=0.2,
        s0=900.0,
        r0=10.0,
        tedavi_baslangic=0.0,
        tedavi_bitis=60.0,
    )
    sonuc = simule_et(p, t_son=60.0, adim=1.0)
    oran = sonuc["dirençli_oran"]
    assert oran[-1] > oran[0]


def test_simulasyon_gecersiz_parametre_reddedilir() -> None:
    with pytest.raises(ValueError):
        simule_et(
            Parametreler(
                r=0.1, r_r=0.1, K=0.0, d=0.0, s0=1.0, r0=0.0, tedavi_baslangic=0.0, tedavi_bitis=0.0
            ),
            t_son=10.0,
        )


def test_deneysel_ornek_etiketli_ve_sonlu() -> None:
    sonuc = deneysel_ornek()
    assert "DENEYSEL" in sonuc["etiket"]
    assert all(math.isfinite(v) for v in sonuc["toplam"])


# --- İlaç sınıfı önerisi (madde 7) --------------------------------------------------


def test_egfr_pozitif_adenokarsinomda_ilac_sinifi_onerisi() -> None:
    oneriler = molekuler_oneriler(_kayit("A-1", egfr="pozitif"))
    ilac = [o for o in oneriler if o.kural_id == "ILAC-EGFR-01"]
    assert len(ilac) == 1
    assert ilac[0].seviye == "oneri"
    assert ilac[0].ilac_sinifi == "EGFR tirozin kinaz inhibitörü"
    assert ilac[0].hekim_degerlendirmesi_gerekir is True


def test_ilac_onerisi_ajan_ya_da_doz_icermez() -> None:
    oneriler = molekuler_oneriler(_kayit("A-2", egfr="pozitif", alk="pozitif"))
    for o in oneriler:
        if o.kural_id.startswith("ILAC-"):
            metin = (o.metin + " " + o.baslik).lower()
            for ajan in ("osimertinib", "erlotinib", "gefitinib", "afatinib", "alectinib", "mg"):
                assert ajan not in metin


def test_alk_pozitifte_ilac_sinifi_onerisi() -> None:
    ids = {o.kural_id for o in molekuler_oneriler(_kayit("A-3", egfr="negatif", alk="pozitif"))}
    assert "ILAC-ALK-01" in ids
    assert "ILAC-EGFR-01" not in ids


# --- Ek doğrulama (madde 1 ve 2) ----------------------------------------------------


@pytest.fixture(scope="module")
def kohort() -> list[KlinikKayit]:
    rng = np.random.default_rng(7)
    return _kohort("Stanford", 60, rng, "S") + _kohort("VA", 50, rng, "V")


def test_merkezler_arasi_ayrisan_veride_yuksek_auc(kohort: list[KlinikKayit]) -> None:
    sonuc = merkezler_arasi(kohort, yeniden_ornekleme=200)
    assert sonuc["ileri"]["yon"] == "Stanford → VA"
    assert sonuc["geri"]["yon"] == "VA → Stanford"
    assert sonuc["ileri"]["auc"] > 0.9
    assert sonuc["geri"]["auc"] > 0.9
    alt, ust = sonuc["ileri"]["auc_guven_araligi_95"]
    assert alt <= sonuc["ileri"]["auc"] <= ust


def test_merkezler_arasi_tek_sinifli_merkezde_hata(kohort: list[KlinikKayit]) -> None:
    tek = [k for k in kohort if k.merkez == "VA" and k.egfr == "pozitif"]
    tek += [k for k in kohort if k.merkez == "Stanford"]
    with pytest.raises(ValueError):
        merkezler_arasi(tek, yeniden_ornekleme=50)


def test_tekrarli_cv_dagilim_alanlari(kohort: list[KlinikKayit]) -> None:
    sonuc = tekrarli_cv(kohort, tekrar=3)
    assert sonuc["tekrar"] == 3
    assert sonuc["en_dusuk"] <= sonuc["ortalama_auc"] <= sonuc["en_yuksek"]
    assert sonuc["standart_sapma"] >= 0


def test_alt_gruplar_merkez_cinsiyet_sigara(kohort: list[KlinikKayit]) -> None:
    sonuc = alt_gruplar(kohort, yeniden_ornekleme=100)
    assert {"merkez", "cinsiyet", "sigara"} <= set(sonuc)
    merkez = {s["grup"]: s for s in sonuc["merkez"]}
    assert merkez["Stanford"]["auc"] is not None
    assert merkez["VA"]["n"] == 50


@pytest.mark.filterwarnings("ignore:The least populated class")
def test_alt_gruplar_az_sinifli_grup_auc_vermez() -> None:
    kayitlar = [_kayit(f"Z-{i}", egfr="pozitif", cinsiyet="Male") for i in range(3)]
    kayitlar += [_kayit(f"Y-{i}", egfr="negatif", cinsiyet="Male", yas=70) for i in range(10)]
    sonuc = alt_gruplar(kayitlar, yeniden_ornekleme=50)
    erkek = [s for s in sonuc["cinsiyet"] if s["grup"] == "Male"][0]
    assert erkek["auc"] is None


def test_eksik_veri_dislanan_ve_genisletilmis(kohort: list[KlinikKayit]) -> None:
    kayitlar = list(kohort)
    kayitlar.append(_kayit("EKSIK-1", yas=None, egfr="pozitif"))
    kayitlar.append(_kayit("EKSIK-2", cinsiyet=None, egfr="negatif"))
    sonuc = eksik_veri_duyarlilik(kayitlar, yeniden_ornekleme=100)
    assert sonuc["dislanan"] == 2
    assert sonuc["eksik_alan_sayilari"]["yas"] == 1
    assert sonuc["genisletilmis"]["n"] == sonuc["birincil_tam_vaka"]["n"] + 2


def test_kesifsel_kalibrasyon_etiketli(kohort: list[KlinikKayit]) -> None:
    sonuc = kesifsel_kalibrasyon(kohort)
    assert sonuc["etiket"].startswith("KEŞİFSEL")
    assert sonuc["sinif_agirligi"] == "yok"
    assert len(sonuc["kalibrasyon"]) == 5


def test_artimli_deger_bilgilendirici_bt_pozitif_fark() -> None:
    rng = np.random.default_rng(3)
    n = 200
    X_k = rng.normal(size=(n, 2))
    y = (X_k[:, 0] + rng.normal(scale=1.0, size=n) > 0).astype(int)
    X_b = np.column_stack([y + rng.normal(scale=0.7, size=n), rng.normal(size=n)])
    sonuc = artimli_deger(X_k, X_b, y, yeniden_ornekleme=200)
    assert sonuc["fark"] > 0
    assert sonuc["fark_guven_araligi_95"][0] > -0.05


def test_artimli_deger_rastgele_bt_fark_sifira_yakin() -> None:
    rng = np.random.default_rng(5)
    n = 200
    X_k = rng.normal(size=(n, 2))
    y = (X_k[:, 0] + rng.normal(scale=1.0, size=n) > 0).astype(int)
    X_b = rng.normal(size=(n, 3))
    sonuc = artimli_deger(X_k, X_b, y, yeniden_ornekleme=200)
    assert abs(sonuc["fark"]) < 0.1


def test_artimli_deger_satir_uyumsuzlugu_reddedilir() -> None:
    with pytest.raises(ValueError):
        artimli_deger(np.zeros((4, 2)), np.zeros((3, 2)), np.array([0, 1, 0, 1]))
