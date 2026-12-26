"""Demo hattı: sentetik veriyle uçtan uca çalışma, tekrarlanabilirlik ve hata davranışı."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from helpers import kamu_csv, vaka_satiri

from onkokkds.analiz.demo import calistir, main


def _sentetik_satirlar(n: int = 60) -> list[str]:
    satirlar: list[str] = []
    for i in range(n):
        pozitif = i % 3 == 0
        if i % 7 == 0:
            histoloji, egfr = "Squamous cell carcinoma", "Wildtype"
        else:
            histoloji = "Adenocarcinoma"
            egfr = "Unknown" if i % 11 == 1 else ("Mutant" if pozitif else "Wildtype")
        satirlar.append(
            vaka_satiri(
                f"S-{i:03d}",
                histoloji=histoloji,
                egfr=egfr,
                kras="Mutant" if i % 5 == 2 else "Wildtype",
                cinsiyet="Female" if (pozitif or i % 4 == 0) else "Male",
                sigara="Nonsmoker" if pozitif else ("Former" if i % 2 else "Current"),
                yas=str(50 + (i * 7) % 25),
                durum="Dead" if i % 4 == 1 else "Alive",
            )
        )
    return satirlar


@pytest.fixture
def sentetik_csv(tmp_path: Path) -> Path:
    yol = tmp_path / "klinik.csv"
    yol.write_text(kamu_csv(_sentetik_satirlar()), encoding="utf-8")
    return yol


def test_demo_tum_bolumleri_uretir(sentetik_csv: Path, tmp_path: Path) -> None:
    analiz = calistir(sentetik_csv, tmp_path / "cikti")

    assert analiz["klinik_ozet"]["kayit_sayisi"] == 60
    assert analiz["egfr_karsilastirma"]["pozitif_n"] > 0
    assert analiz["egfr_karsilastirma"]["negatif_n"] > 0
    model = analiz["temel_model"]
    assert 0.0 <= model["auc"] <= 1.0
    assert model["auc_guven_araligi_95"][0] <= model["auc"] <= model["auc_guven_araligi_95"][1]
    assert analiz["delta"]["durum"] == "kapsam_disi"
    assert analiz["goruntu_ozellikleri"]["durum"] == "kapsam_disi"
    assert analiz["yan_etki"]["tetiklenen_sayisi"] == 0
    assert analiz["meta"]["tohum"] == 42
    assert len(analiz["meta"]["csv_sha256"]) == 64


def test_demo_dosyalari_yazar_ve_json_gecerlidir(sentetik_csv: Path, tmp_path: Path) -> None:
    cikti = tmp_path / "cikti"
    calistir(sentetik_csv, cikti)
    veri = json.loads((cikti / "analiz.json").read_text(encoding="utf-8"))
    assert "temel_model" in veri
    html = (cikti / "rapor.html").read_text(encoding="utf-8")
    assert "OnkoKKDS demo raporu" in html
    assert "Bu bir araştırma prototipi" in html


def test_demo_ayni_girdiden_ayni_cikti(sentetik_csv: Path, tmp_path: Path) -> None:
    a = tmp_path / "a"
    b = tmp_path / "b"
    calistir(sentetik_csv, a)
    calistir(sentetik_csv, b)
    assert (a / "analiz.json").read_bytes() == (b / "analiz.json").read_bytes()
    assert (a / "rapor.html").read_bytes() == (b / "rapor.html").read_bytes()


def test_hata_varsa_hicbir_cikti_yazilmaz(tmp_path: Path) -> None:
    satirlar = _sentetik_satirlar(10)
    satirlar.append(vaka_satiri("S-BOZUK", histoloji="Bilinmeyen tip"))
    yol = tmp_path / "bozuk.csv"
    yol.write_text(kamu_csv(satirlar), encoding="utf-8")
    cikti = tmp_path / "cikti"

    with pytest.raises(ValueError, match="hata"):
        calistir(yol, cikti)
    assert not (cikti / "analiz.json").exists()


def test_main_eksik_dosyada_kod_1(tmp_path: Path) -> None:
    kod = main(["--csv", str(tmp_path / "yok.csv"), "--cikti", str(tmp_path / "c")])
    assert kod == 1


def test_main_basarili_calismada_kod_0(sentetik_csv: Path, tmp_path: Path) -> None:
    kod = main(["--csv", str(sentetik_csv), "--cikti", str(tmp_path / "c")])
    assert kod == 0
    assert (tmp_path / "c" / "analiz.json").is_file()
