"""Sonuç sayfasındaki hata analizi ve dış karşılaştırma: veri tutarlılığı ve sayfa içeriği."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from onkokkds.web import BASE_DIR

VERI = Path(BASE_DIR) / "analiz" / "hata_karsilastirma.json"


def _veri() -> dict:  # type: ignore[type-arg]
    return json.loads(VERI.read_text(encoding="utf-8"))


def test_karisiklik_matrisi_tutarli() -> None:
    k = _veri()["esik_0_5"]
    assert k["tp"] + k["fn"] == 43  # gerçek pozitif sayısı
    assert k["fp"] + k["tn"] == 109  # gerçek negatif sayısı
    assert k["toplam_hata"] == k["fp"] + k["fn"] == 47


def test_model_n_ve_sinif_sayilari_tutarli() -> None:
    m = _veri()["model"]
    assert m["n"] == m["pozitif"] + m["negatif"] == 152


def test_sigara_gruplari_toplami_dogru() -> None:
    gruplar = _veri()["sigara_pozitif_orani"]
    assert sum(g["n"] for g in gruplar) == 152
    assert sum(g["pozitif"] for g in gruplar) == 43


def test_karsilastirmada_tam_metin_durumu_isaretli() -> None:
    satirlar = {r["calisma"]: r for r in _veri()["karsilastirma"]}
    kohan = satirlar["Kohan 2025, dış doğrulama"]
    assert kohan["tam_metin_okundu"] == "evet"
    assert kohan["dogrulanan_doi"] == "10.1016/j.acra.2025.04.064"
    ozet_only = satirlar["Yang 2022, klinik ve kan belirteçleri"]
    assert ozet_only["tam_metin_okundu"].startswith("hayır")


def test_sonuclar_sayfasi_hata_analizini_gosterir(client: TestClient) -> None:
    response = client.get("/sonuclar")
    assert response.status_code == 200
    assert "Hata analizi (keşifsel)" in response.text
    assert "Eşik 0,5 için karışıklık matrisi" in response.text
    assert "Sigara durumuna göre pozitif oranı" in response.text


def test_sonuclar_sayfasi_karsilastirmayi_gosterir_ve_doi_baglantisi_verir(
    client: TestClient,
) -> None:
    response = client.get("/sonuclar")
    assert "Dış çalışmalarla karşılaştırma" in response.text
    assert 'href="https://doi.org/10.1016/j.acra.2025.04.064"' in response.text
    assert "doğrudan karşılaştırılamaz" in response.text


def test_sonuclar_sayfasi_tanı_olmadigini_soyler(client: TestClient) -> None:
    response = client.get("/sonuclar")
    assert "Bu sayılar tanı değildir." in response.text
