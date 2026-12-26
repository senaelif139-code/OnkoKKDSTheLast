"""Klinik CSV yükleyici testleri. Satırlar uydurmadır, gerçek hasta verisi içermez."""

from __future__ import annotations

import os

import pytest
from helpers import GERCEK_BASLIKLAR, kamu_csv, satir_metni

from onkokkds.klinik_veri import ozet, yukle_klinik_csv, yukle_klinik_metin

_satir = satir_metni
_csv = kamu_csv

AMC_001 = _satir(
    {
        "Case ID": "AMC-001",
        "Patient affiliation": "VA",
        "Age at Histological Diagnosis": "34",
        "Weight (lbs)": "146",
        "Gender": "Female",
        "Smoking status": "Former",
        "Histology ": "Adenocarcinoma",
        "EGFR mutation status": "Mutant",
        "KRAS mutation status": "Wildtype",
        "ALK translocation status": "Not collected",
        "Recurrence": "yes",
        "Survival Status": "Dead",
        "Time to Death (days)": "872",
        "CT Date": "8/10/1994",
    }
)
AMC_002 = _satir(
    {
        "Case ID": "AMC-002",
        "Patient affiliation": "Stanford",
        "Age at Histological Diagnosis": "69",
        "Weight (lbs)": "Not Collected",
        "Gender": "Male",
        "Smoking status": "Current",
        "Histology ": "Squamous cell carcinoma",
        "EGFR mutation status": "Unknown",
        "KRAS mutation status": "Not collected",
        "ALK translocation status": "Unknown",
        "Recurrence": "no",
        "Survival Status": "Alive",
        "Time to Death (days)": "N/A",
        "CT Date": "2/19/1992",
    }
)
AMC_003 = _satir(
    {
        "Case ID": "AMC-003",
        "Patient affiliation": "VA",
        "Age at Histological Diagnosis": "55",
        "Weight (lbs)": "180",
        "Gender": "Male",
        "Smoking status": "Nonsmoker",
        "Histology ": "Small cell",
        "EGFR mutation status": "Wildtype",
        "KRAS mutation status": "Mutant",
        "ALK translocation status": "Wildtype",
        "Recurrence": "no",
        "Survival Status": "Dead",
        "Time to Death (days)": "100",
        "CT Date": "13/40/2000",
    }
)
SATIRLAR = [AMC_001, AMC_002, "", AMC_003]


def test_temel_alanlar_dogru_okunur() -> None:
    sonuc = yukle_klinik_metin(_csv(SATIRLAR))
    assert sonuc.satir_sayisi == 3  # Boş satır sayılmaz
    assert len(sonuc.kayitlar) == 3

    r1 = sonuc.kayitlar[0]
    assert r1.hasta_no == "AMC-001"
    assert r1.merkez == "VA"
    assert r1.yas == 34
    assert r1.histoloji == "adenokarsinom"  # Sondaki boşluklu "Histology " başlığı da okunur
    assert r1.kilo_lb == 146.0
    assert r1.ct_tarihi.isoformat() == "1994-08-10"  # Ay/gün/yıl biçimi
    assert r1.durum == "olu"
    assert r1.olum_gunu == 872
    assert r1.nuks is True


def test_mutasyon_kodlari() -> None:
    sonuc = yukle_klinik_metin(_csv(SATIRLAR))
    r1, r2 = sonuc.kayitlar[0], sonuc.kayitlar[1]
    assert r1.egfr == "pozitif"
    assert r1.kras == "negatif"
    assert r1.alk == "test_edilmedi"
    assert r2.egfr == "bilinmiyor"
    assert r2.kras == "test_edilmedi"
    assert r2.alk == "bilinmiyor"


def test_eksik_degerler_none_olur() -> None:
    sonuc = yukle_klinik_metin(_csv(SATIRLAR))
    r2 = sonuc.kayitlar[1]
    assert r2.kilo_lb is None  # "Not Collected"
    assert r2.olum_gunu is None  # "N/A"
    assert r2.durum == "yasiyor"
    assert r2.nuks is False


def test_bozuk_degerler_sorun_olarak_raporlanir() -> None:
    sonuc = yukle_klinik_metin(_csv(SATIRLAR))
    histoloji_hatasi = [s for s in sonuc.sorunlar if s.alan == "Histology"]
    assert len(histoloji_hatasi) == 1
    assert histoloji_hatasi[0].seviye == "hata"
    # Başlık 1, AMC-001 2, AMC-002 3, boş satır 4, AMC-003 5
    assert histoloji_hatasi[0].satir == 5
    assert sonuc.kayitlar[2].histoloji is None  # Bozuk değer kayda None olarak girer

    tarih_uyarisi = [s for s in sonuc.sorunlar if s.alan == "CT Date"]
    assert len(tarih_uyarisi) == 1
    assert tarih_uyarisi[0].seviye == "uyari"


def test_yinelenen_kimlik_atilir() -> None:
    sonuc = yukle_klinik_metin(_csv([AMC_001, AMC_001]))
    assert len(sonuc.kayitlar) == 1
    assert any("Yinelenen" in s.mesaj for s in sonuc.sorunlar)


def test_dis_tirnakli_veri_satiri_acilir() -> None:
    # Kaynakta bazı satırlar tamamen dış tırnakta gelir ve iç alanlar tırnakla çiftlenir.
    alanlar = {
        "Case ID": "AMC-010",
        "Histology ": "Adenocarcinoma",
        "Survival Status": "Alive",
        "Pleural invasion (elastic, visceral, or parietal)": "Yes, parietal",
        "CT Date": "1/2/2000",
    }
    satir = _satir(alanlar)
    assert '"Yes, parietal"' in satir  # Virgüllü alan tırnaklı yazılır
    sarili = '"' + satir.replace('"', '""') + '"'

    sonuc = yukle_klinik_metin(_csv([sarili]))
    assert len(sonuc.kayitlar) == 1
    kayit = sonuc.kayitlar[0]
    assert kayit.hasta_no == "AMC-010"
    assert kayit.histoloji == "adenokarsinom"
    assert kayit.durum == "yasiyor"
    assert sonuc.sorunlar == ()


def test_zorunlu_sutun_eksikse_reddedilir() -> None:
    basliklar = [ad for ad in GERCEK_BASLIKLAR if ad != "EGFR mutation status"]
    with pytest.raises(ValueError, match="EGFR mutation status"):
        yukle_klinik_metin(_csv([], basliklar))


def test_ozet_sayilari() -> None:
    sonuc = yukle_klinik_metin(_csv(SATIRLAR))
    veri = ozet(sonuc)
    assert veri["kayit_sayisi"] == 3
    assert veri["sorun_sayisi"]["hata"] == 1
    assert veri["sorun_sayisi"]["uyari"] == 1
    assert veri["egfr"]["pozitif"] == 1
    assert veri["histoloji"]["eksik"] == 1


GERCEK_CSV = os.environ.get("OKKDS_KLINIK_CSV")


@pytest.mark.skipif(not GERCEK_CSV, reason="OKKDS_KLINIK_CSV ortam değişkeni tanımlı değil")
def test_gercek_kamu_dosyasi_hatasiz_yuklenir() -> None:
    sonuc = yukle_klinik_csv(GERCEK_CSV)  # type: ignore[arg-type]
    assert len(sonuc.kayitlar) == 211
    assert [s for s in sonuc.sorunlar if s.seviye == "hata"] == []
