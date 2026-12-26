"""Analiz modülleri: GLCM (elle hesaplanmış örnekler), doğrulama, istatistik ve kural motoru."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from onkokkds.analiz.dogrulama import (
    auc_guven_araligi,
    brier_skoru,
    esik_metrikleri,
    kalibrasyon_tablosu,
    karar_egrisi,
    klinik_temel_model,
)
from onkokkds.analiz.istatistik import delta_analizi, holm_duzeltmesi
from onkokkds.analiz.kural_motoru import (
    molekuler_oneriler,
    yan_etki_degerlendir,
)
from onkokkds.analiz.ozellik import glcm_matrisi, glcm_ozellikleri, kuantize_et
from onkokkds.analiz.sagkalim import (
    kaplan_meier,
    logrank_p,
    medyan_sagkalim,
    olasilik_ve_aralik,
)
from onkokkds.klinik_veri import KlinikKayit, _takip_gunu


def kayit(**alanlar: object) -> KlinikKayit:
    varsayilan: dict[str, object] = {
        "hasta_no": "T-000",
        "merkez": None,
        "yas": None,
        "cinsiyet": None,
        "sigara": None,
        "kilo_lb": None,
        "histoloji": "adenokarsinom",
        "egfr": None,
        "kras": None,
        "alk": None,
        "t_evre": None,
        "n_evre": None,
        "m_evre": None,
        "nuks": None,
        "durum": None,
        "olum_gunu": None,
        "ct_tarihi": None,
    }
    varsayilan.update(alanlar)
    return KlinikKayit(**varsayilan)  # type: ignore[arg-type]


# --- GLCM: elle hesaplanmış örnekler ------------------------------------------


def test_glcm_iki_seviyeli_basamak_ornegi() -> None:
    # [[0,0],[1,1]] görüntüsü, yatay komşuluk: (0,0) ve (1,1) çiftleri, her biri iki yönde sayılır.
    goruntu = np.array([[0.0, 0.0], [1.0, 1.0]])
    maske = np.ones((2, 2), dtype=bool)
    kuant = kuantize_et(goruntu, maske, seviye=2)
    p = glcm_matrisi(kuant, maske, aci=0, seviye=2)
    assert p[0, 0] == pytest.approx(0.5)
    assert p[1, 1] == pytest.approx(0.5)

    ozellik = glcm_ozellikleri(goruntu, maske, aciler=(0,), seviye=2)
    assert ozellik["entropi"] == pytest.approx(1.0)  # İki eşit olasılık: 1 bit
    assert ozellik["homojenlik"] == pytest.approx(1.0)
    assert ozellik["kontrast"] == pytest.approx(0.0)


def test_glcm_dama_tahtasi_ornegi() -> None:
    # [[0,1],[1,0]]: yatay komşular hep farklı. Çiftler (0,1) ve (1,0) eşit olasılıklı.
    goruntu = np.array([[0.0, 1.0], [1.0, 0.0]])
    maske = np.ones((2, 2), dtype=bool)
    ozellik = glcm_ozellikleri(goruntu, maske, aciler=(0,), seviye=2)
    assert ozellik["entropi"] == pytest.approx(1.0)
    assert ozellik["homojenlik"] == pytest.approx(0.5)  # 0.5 * 1/2 + 0.5 * 1/2
    assert ozellik["kontrast"] == pytest.approx(1.0)  # 0.5 * 1 + 0.5 * 1


def test_glcm_tek_tip_goruntude_entropi_sifir() -> None:
    goruntu = np.full((5, 5), 7.0)
    maske = np.ones((5, 5), dtype=bool)
    ozellik = glcm_ozellikleri(goruntu, maske)
    assert ozellik["entropi"] == pytest.approx(0.0)
    assert ozellik["homojenlik"] == pytest.approx(1.0)
    assert ozellik["kontrast"] == pytest.approx(0.0)


def test_glcm_maske_disindaki_pikseller_sayilmaz() -> None:
    goruntu = np.array([[0.0, 1.0, 0.0], [1.0, 0.0, 1.0]])
    maske = np.array([[True, False, True], [True, False, True]])
    # Maskenin içinde komşu çift yok (sütun 0 ile 2 arasında sütun 1 var). Hata beklenir.
    with pytest.raises(ValueError, match="komşu"):
        glcm_ozellikleri(goruntu, maske, aciler=(0,))


def test_glcm_bos_maske_hata_verir() -> None:
    with pytest.raises(ValueError, match="boş"):
        glcm_ozellikleri(np.zeros((3, 3)), np.zeros((3, 3), dtype=bool))


# --- Doğrulama ----------------------------------------------------------------


def test_auc_mukemmel_ayrimda_bir() -> None:
    auc, alt, ust = auc_guven_araligi([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9], yeniden_ornekleme=200)
    assert auc == pytest.approx(1.0)
    assert alt == pytest.approx(1.0)
    assert ust == pytest.approx(1.0)


def test_auc_guven_araligi_tekrarlanabilir() -> None:
    y = [0, 1, 0, 1, 1, 0, 1, 0, 0, 1]
    s = [0.2, 0.7, 0.4, 0.6, 0.3, 0.1, 0.9, 0.5, 0.35, 0.8]
    assert auc_guven_araligi(y, s) == auc_guven_araligi(y, s)


def test_esik_metrikleri_elle_hesap() -> None:
    m = esik_metrikleri([1, 0, 1, 0], [0.9, 0.6, 0.4, 0.1], esik=0.5)
    assert (m["tp"], m["fp"], m["tn"], m["fn"]) == (1, 1, 1, 1)
    assert m["duyarlilik"] == pytest.approx(0.5)
    assert m["ozgulluk"] == pytest.approx(0.5)


# --- İstatistik ---------------------------------------------------------------


def test_holm_duzeltmesi_ornegi() -> None:
    # Sıralı p: 0.01, 0.03, 0.04 -> 3*0.01, 2*0.03, max(0.06, 1*0.04)
    assert holm_duzeltmesi([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_delta_takip_yoksa_kapsam_disi() -> None:
    assert delta_analizi(None)["durum"] == "kapsam_disi"
    assert delta_analizi([(10.0, 12.0)])["durum"] == "kapsam_disi"


def test_delta_ortalama_degisim() -> None:
    sonuc = delta_analizi([(10.0, 12.0), (20.0, 18.0)])
    assert sonuc["durum"] == "hesaplandi"
    assert sonuc["ortalama_degisim_yuzde"] == pytest.approx(5.0)  # (+20 + (-10)) / 2


# --- Kural motoru -------------------------------------------------------------


def test_egfr_pozitif_adenokarsinom_kurali() -> None:
    ids = {o.kural_id for o in molekuler_oneriler(kayit(egfr="pozitif"))}
    assert "ESMO-EGFR-01" in ids
    assert "ESMO-EGFR-02" not in ids


def test_egfr_bilinmiyor_adenokarsinomda_uyari() -> None:
    oneriler = molekuler_oneriler(kayit(egfr="bilinmiyor"))
    uyari = [o for o in oneriler if o.kural_id == "ESMO-EGFR-02"]
    assert uyari and uyari[0].seviye == "uyari"


def test_skuamozda_egfr_kurali_tetiklenmez() -> None:
    ids = {o.kural_id for o in molekuler_oneriler(kayit(histoloji="skuamoz", egfr="pozitif"))}
    assert "ESMO-EGFR-01" not in ids


def test_kras_kurali_alt_tip_uyarisi_icerir() -> None:
    oneri = next(
        o for o in molekuler_oneriler(kayit(kras="pozitif")) if o.kural_id == "ESMO-KRAS-01"
    )
    assert "alt tip" in oneri.metin
    assert oneri.dogrulandi is False


def test_olcum_yoksa_yan_etki_onerisi_uretilmez() -> None:
    oneriler, durumlar = yan_etki_degerlendir({})
    assert oneriler == []
    assert all(d.durum == "olculmedi" for d in durumlar)


def test_qtc_esigi_asilinca_uyari_ve_doz_onerisi() -> None:
    oneriler, durumlar = yan_etki_degerlendir({"qtc_ms": 510.0})
    ids = [o.kural_id for o in oneriler]
    assert ids == ["YAN-QTC-01", "DOZ-QTC-01"]
    doz = next(o for o in oneriler if o.kural_id == "DOZ-QTC-01")
    assert doz.seviye == "oneri"
    assert doz.doz == {"mevcut_mg": 80, "onerilen_mg": 40}
    assert doz.hekim_degerlendirmesi_gerekir is True
    assert durumlar[0].tetiklendi is True


def test_qtc_esik_altinda_oneri_yok() -> None:
    oneriler, durumlar = yan_etki_degerlendir({"qtc_ms": 450.0})
    assert oneriler == []
    assert durumlar[0].tetiklendi is False


# --- Sağlamlaştırma: Brier, kalibrasyon, karar eğrisi, permütasyon -------------


def test_brier_elle_hesap() -> None:
    assert brier_skoru([1, 0], [1.0, 0.0]) == pytest.approx(0.0)
    assert brier_skoru([1, 0], [0.5, 0.5]) == pytest.approx(0.25)


def test_kalibrasyon_iki_kutu_elle_hesap() -> None:
    tablo = kalibrasyon_tablosu([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9], kutu=2)
    assert tablo == [
        {"n": 2, "ortalama_tahmin": 0.15, "gozlenen_oran": 0.0},
        {"n": 2, "ortalama_tahmin": 0.85, "gozlenen_oran": 1.0},
    ]


def test_karar_egrisi_elle_hesap() -> None:
    # Eşik 0,3: pozitif tahmin edilenler 0,9 (gerçek 1), 0,6 (gerçek 0), 0,4 (gerçek 1).
    # Net fayda = 2/4 - 1/4 * (0,3/0,7) = 0,3929. Herkesi tedavi et: 0,5 - 0,5 * (0,3/0,7) = 0,2857.
    satir = karar_egrisi([1, 0, 1, 0], [0.9, 0.6, 0.4, 0.1], esikler=(0.3,))[0]
    assert satir["model"] == pytest.approx(0.3929, abs=1e-4)
    assert satir["hepsini_tedavi_et"] == pytest.approx(0.2857, abs=1e-4)
    assert satir["hicbirini_tedavi_etme"] == 0.0


def test_klinik_model_sagamlastirma_alanlari_var() -> None:
    kayitlar = [
        kayit(
            histoloji="adenokarsinom",
            egfr="pozitif" if i < 12 else "negatif",
            yas=50 + i,
            cinsiyet="Female" if i % 2 else "Male",
            sigara="Former" if i % 3 == 0 else "Nonsmoker",
        )
        for i in range(24)
    ]
    sonuc = klinik_temel_model(kayitlar, permutasyon_sayisi=20)
    assert 0.0 < sonuc["permutasyon"]["p"] <= 1.0
    assert sonuc["permutasyon"]["permutasyon_sayisi"] == 20
    assert len(sonuc["kalibrasyon"]) == 5
    assert len(sonuc["karar_egrisi"]) == 5
    assert 0.0 <= sonuc["brier"] <= 1.0


# --- Sağkalım -----------------------------------------------------------------


def test_kaplan_meier_tam_takip_elle_hesap() -> None:
    # Üç olay, sansür yok: S = 2/3, 1/3, 0. Greenwood: 1/6, sonra 1/6 + 1/2.
    basamak = kaplan_meier([1, 2, 3], [1, 1, 1])
    assert [b["s"] for b in basamak] == pytest.approx([2 / 3, 1 / 3, 0.0])
    assert basamak[0]["gs"] == pytest.approx(1 / 6)
    assert basamak[1]["gs"] == pytest.approx(1 / 6 + 1 / 2)


def test_kaplan_meier_sansurlu_elle_hesap() -> None:
    # t=1: n=4, d=1 -> 3/4. t=2: n=3, d=1 -> 1/2. t=3: n=1, d=1 -> 0.
    basamak = kaplan_meier([1, 2, 2, 3], [1, 1, 0, 1])
    assert [b["s"] for b in basamak] == pytest.approx([0.75, 0.5, 0.0])
    assert medyan_sagkalim(basamak) == 2.0


def test_guven_araligi_olasilik_etrafinda_ve_sinirda() -> None:
    sure = [1, 2, 3, 4]
    basamak = kaplan_meier(sure, [1, 1, 1, 1])
    v = olasilik_ve_aralik(sure, basamak, 1.5)  # S = 0,75, takipteki n = 3
    assert v["s"] == pytest.approx(0.75)
    assert 0.0 <= v["alt"] <= v["s"] <= v["ust"] <= 1.0
    assert v["n_risk"] == 3
    assert v["guvenilir"] is False  # 10'un altında risk kümesi


def test_logrank_ayrik_gruplar_ve_ozdes_gruplar() -> None:
    a = list(range(1, 11))
    b = list(range(11, 21))
    olay = [1] * 10
    assert logrank_p(a, olay, b, olay) < 0.01
    assert logrank_p(a, olay, a, olay) == pytest.approx(1.0)


def test_takip_gunu_olu_ve_yasayan_kurali() -> None:
    # Ölü: ölüm süresi doğrudan alınır.
    assert _takip_gunu("olu", 100, date(2000, 1, 10), None, 5) == 100
    # Yaşayan: ameliyat = CT + 5 gün = 2000-01-15, son bilinen yaşam 2000-02-14 -> 30 gün.
    assert _takip_gunu("yasiyor", None, date(2000, 1, 10), date(2000, 2, 14), 5) == 30
    # Son yaşam tarihi ameliyattan önceyse tutarsızdır, takip yok sayılır.
    assert _takip_gunu("yasiyor", None, date(2000, 1, 10), date(2000, 1, 12), 5) is None
    assert _takip_gunu(None, None, None, None, None) is None


def test_logrank_olay_yoksa_none() -> None:
    assert logrank_p([1, 2], [0, 0], [1, 2], [1, 1]) is None
