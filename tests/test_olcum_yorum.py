"""EKG ve kan değerlerinin CTCAE v5.0 derece eşiklerine göre yorumu."""

from __future__ import annotations

from onkokkds.klinik_olcum import olcum_yorumu


def test_qtc_ctcae_dereceleri():
    assert olcum_yorumu("QTc (ms)", 420).dikkat is False
    assert "Derece 1" in olcum_yorumu("QTc (ms)", 470).etiket
    assert "Derece 2" in olcum_yorumu("QTc (ms)", 490).etiket
    assert "Derece 3" in olcum_yorumu("QTc (ms)", 520).etiket


def test_kalp_hizi_genel_aralik():
    assert olcum_yorumu("Kalp hızı (dk)", 75).etiket == "Normal"
    assert olcum_yorumu("Kalp hızı (dk)", 110).dikkat is True
    assert olcum_yorumu("Kalp hızı (dk)", 50).dikkat is True


def test_hemoglobin_azalma_dereceleri():
    assert olcum_yorumu("Hemoglobin (g/dL)", 13).etiket == "Normal"
    assert "Derece 1" in olcum_yorumu("Hemoglobin (g/dL)", 11).etiket
    assert "Derece 2" in olcum_yorumu("Hemoglobin (g/dL)", 9).etiket
    assert "Derece 3" in olcum_yorumu("Hemoglobin (g/dL)", 7).etiket


def test_trombosit_dereceleri():
    assert olcum_yorumu("Trombosit (10^9/L)", 200).dikkat is False
    assert "Derece 3" in olcum_yorumu("Trombosit (10^9/L)", 40).etiket


def test_notrofil_dereceleri():
    assert olcum_yorumu("Nötrofil (10^9/L)", 2.0).dikkat is False
    assert "Derece 2" in olcum_yorumu("Nötrofil (10^9/L)", 1.2).etiket
    assert "Derece 3" in olcum_yorumu("Nötrofil (10^9/L)", 0.8).etiket


def test_karaciger_artis_dereceleri():
    assert olcum_yorumu("ALT (U/L)", 30).dikkat is False
    assert "Derece 1" in olcum_yorumu("ALT (U/L)", 100).etiket
    assert "Derece 2" in olcum_yorumu("ALT (U/L)", 150).etiket


def test_bobrek_ve_bilirubin_artis_dereceleri():
    assert "Derece 2" in olcum_yorumu("Kreatinin (mg/dL)", 2.0).etiket
    assert "Derece 2" in olcum_yorumu("Bilirubin (mg/dL)", 2.5).etiket


def test_aciklamada_varsayilan_sinir_yazar():
    aciklama = olcum_yorumu("ALT (U/L)", 150).aciklama
    assert "varsayıldı" in aciklama
    assert "CTCAE v5.0" in aciklama


def test_tanimsiz_alan_degerlendirilmez():
    yorum = olcum_yorumu("Bilinmeyen alan", 1.0)
    assert yorum.etiket == "Değerlendirilmedi"
    assert yorum.dikkat is False
