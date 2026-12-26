"""BT işleme testleri. Gerçek görüntü kullanılmaz: DICOM dosyaları bu testte sentetik üretilir.

Tam SEG hattı gerçek bir SEG ve CT gerektirir. Burada yalnızca segment etiketi seçimi ve SOP
kimliği kontrolü sentetik olarak test edilir. Gerçek SEG testi OKKDS_TEST_SEG ortam değişkeni
verildiğinde çalışır.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
from pydicom.dataset import FileDataset, FileMetaDataset

from onkokkds.analiz.goruntu import (
    CtHacmi,
    ct_serisi_yukle,
    doku_ozellikleri,
    eksik_sop_uidler,
    segment_etiketleri,
    segment_numarasi_sec,
)

CT_SOP_CLASS = "1.2.840.10008.5.1.4.1.1.2"
EXPLICIT_VR_LE = "1.2.840.10008.1.2.1"
EKSENEL = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)


def _dilim_yaz(
    klasor: Path,
    z: float,
    ham: int,
    uid: str,
    seri: str = "1.2.3.100",
    yon: tuple[float, ...] = EKSENEL,
) -> None:
    yol = klasor / f"dilim_{uid.replace('.', '_')}.dcm"
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = CT_SOP_CLASS
    meta.MediaStorageSOPInstanceUID = uid
    meta.TransferSyntaxUID = EXPLICIT_VR_LE
    ds = FileDataset(str(yol), {}, file_meta=meta, preamble=b"\0" * 128)
    ds.SOPClassUID = CT_SOP_CLASS
    ds.SOPInstanceUID = uid
    ds.Modality = "CT"
    ds.Rows = 4
    ds.Columns = 4
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 1
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.PixelSpacing = [0.5, 0.5]
    ds.ImagePositionPatient = [0.0, 0.0, z]
    ds.ImageOrientationPatient = list(yon)
    ds.SeriesInstanceUID = seri
    ds.RescaleIntercept = -1024
    ds.RescaleSlope = 1
    ds.PixelData = np.full((4, 4), ham, dtype="<i2").tobytes()
    ds.save_as(str(yol), implicit_vr=False, little_endian=True)


def test_ct_serisi_konuma_gore_sirali_ve_hu_donusumlu(tmp_path: Path) -> None:
    # Ham değerler 1024 + HU. Dosyalar karışık sırada yazılır.
    _dilim_yaz(tmp_path, 5.0, 1029, "1.2.3.5")
    _dilim_yaz(tmp_path, 0.0, 1024, "1.2.3.0")
    _dilim_yaz(tmp_path, 2.5, 1026, "1.2.3.25")

    hacim = ct_serisi_yukle(tmp_path)

    assert hacim.hu.shape == (3, 4, 4)
    assert np.allclose(hacim.hu[:, 0, 0], [0.0, 2.0, 5.0])
    assert hacim.dilim_mm == pytest.approx(2.5)
    assert hacim.piksel_mm == (0.5, 0.5)
    assert hacim.sop_uidler == ("1.2.3.0", "1.2.3.25", "1.2.3.5")


def test_duzensiz_dilim_araligi_reddedilir(tmp_path: Path) -> None:
    _dilim_yaz(tmp_path, 0.0, 1024, "1.2.4.0")
    _dilim_yaz(tmp_path, 2.5, 1024, "1.2.4.1")
    _dilim_yaz(tmp_path, 6.0, 1024, "1.2.4.2")
    with pytest.raises(ValueError, match="düzensiz"):
        ct_serisi_yukle(tmp_path)


def test_tek_dilim_reddedilir(tmp_path: Path) -> None:
    _dilim_yaz(tmp_path, 0.0, 1024, "1.2.5.0")
    with pytest.raises(ValueError, match="En az iki"):
        ct_serisi_yukle(tmp_path)


def test_bos_klasor_reddedilir(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="dosyası yok"):
        ct_serisi_yukle(tmp_path)


def _hacim(hu: np.ndarray) -> CtHacmi:
    return CtHacmi(hu=hu, piksel_mm=(0.5, 0.5), dilim_mm=2.5, sop_uidler=("a", "b", "c"))


def test_homojen_tumor_birinci_derece_ozellikleri() -> None:
    hu = np.full((3, 8, 8), -100.0)
    maske = np.zeros_like(hu, dtype=bool)
    maske[1, 2:5, 2:6] = True  # 12 voksel
    sonuc = doku_ozellikleri(_hacim(hu), maske)
    birinci = sonuc["birinci_derece"]
    assert birinci["voksel_sayisi"] == 12
    assert birinci["ortalama_hu"] == -100.0
    assert birinci["std_hu"] == 0.0
    assert birinci["entropi_bit"] == 0.0
    assert birinci["hacim_mm3"] == pytest.approx(12 * 0.5 * 0.5 * 2.5)


def test_homojen_roi_glcm_sabit_degerler() -> None:
    hu = np.full((2, 6, 6), 40.0)
    maske = np.zeros_like(hu, dtype=bool)
    maske[0, 1:5, 1:5] = True
    maske[1, 1:5, 1:5] = True
    glcm = doku_ozellikleri(_hacim(hu), maske)["glcm_2b_dilim_ortalamasi"]
    assert glcm["kontrast"] == 0.0
    assert glcm["homojenlik"] == 1.0
    assert glcm["entropi"] == 0.0


def test_heterojen_tumor_ortalamasi_maske_ile_hesaplanir() -> None:
    rng = np.random.default_rng(11)
    hu = rng.integers(-50, 150, size=(3, 10, 10)).astype(float)
    maske = np.zeros_like(hu, dtype=bool)
    maske[1, 3:8, 3:8] = True
    sonuc = doku_ozellikleri(_hacim(hu), maske)
    assert sonuc["birinci_derece"]["ortalama_hu"] == pytest.approx(
        round(float(hu[maske].mean()), 2), abs=0.01
    )
    assert sonuc["glcm_dilim_sayisi"] == 1


def test_maske_boyutu_ve_bos_maske_reddedilir() -> None:
    hu = np.zeros((2, 4, 4))
    with pytest.raises(ValueError):
        doku_ozellikleri(_hacim(hu), np.zeros((3, 4, 4), dtype=bool))
    with pytest.raises(ValueError, match="boş"):
        doku_ozellikleri(_hacim(hu), np.zeros((2, 4, 4), dtype=bool))


def test_karisik_seri_reddedilir(tmp_path: Path) -> None:
    _dilim_yaz(tmp_path, 0.0, 1024, "1.2.6.0", seri="1.2.6.100")
    _dilim_yaz(tmp_path, 2.5, 1024, "1.2.6.1", seri="1.2.6.200")
    with pytest.raises(ValueError, match="birden fazla CT serisi"):
        ct_serisi_yukle(tmp_path)


def test_eksenel_olmayan_seri_reddedilir(tmp_path: Path) -> None:
    koronal = (1.0, 0.0, 0.0, 0.0, 0.0, -1.0)
    _dilim_yaz(tmp_path, 0.0, 1024, "1.2.7.0", yon=koronal)
    _dilim_yaz(tmp_path, 2.5, 1024, "1.2.7.1", yon=koronal)
    with pytest.raises(ValueError, match="eksenel değil"):
        ct_serisi_yukle(tmp_path)


def test_farkli_goruntu_yonu_reddedilir(tmp_path: Path) -> None:
    _dilim_yaz(tmp_path, 0.0, 1024, "1.2.8.0")
    _dilim_yaz(tmp_path, 2.5, 1024, "1.2.8.1", yon=(1.0, 0.0, 0.0, 0.0, 0.0, -1.0))
    with pytest.raises(ValueError, match="yönü farklı"):
        ct_serisi_yukle(tmp_path)


def test_segment_secimi_etikete_gore_yapilir() -> None:
    etiketler = {1: "Heart", 2: "Tumor"}
    assert segment_numarasi_sec(etiketler, "tumor") == 2
    assert segment_numarasi_sec(etiketler, "  HEART ") == 1


def test_eslesmeyen_ya_da_belirsiz_segment_reddedilir() -> None:
    with pytest.raises(ValueError, match="yok"):
        segment_numarasi_sec({1: "Heart"}, "Tumor")
    with pytest.raises(ValueError, match="birden fazla"):
        segment_numarasi_sec({1: "Tumor", 2: "tumor"}, "Tumor")


def test_eksik_sop_uidler_bulunur() -> None:
    assert eksik_sop_uidler(("a", "b", "c"), {"a", "c"}) == ["b"]
    assert eksik_sop_uidler(("a",), {"a"}) == []


@pytest.mark.skipif("OKKDS_TEST_SEG" not in os.environ, reason="gerçek SEG dosyası gerekir")
def test_gercek_seg_etiketleri_okunur() -> None:
    etiketler = segment_etiketleri(Path(os.environ["OKKDS_TEST_SEG"]))
    assert etiketler
    assert all(isinstance(v, str) for v in etiketler.values())
