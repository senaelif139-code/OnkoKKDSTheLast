"""BT yükleme testleri: sentetik CT ve SEG ile analiz, zip güvenliği, boyut sınırları ve web akışı.

Tüm görüntüler bu testte üretilir. Gerçek hasta verisi kullanılmaz.
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import highdicom as hd
import numpy as np
import pydicom
import pytest
from fastapi.testclient import TestClient
from helpers import csrf
from highdicom.seg import (
    SegmentAlgorithmTypeValues,
    Segmentation,
    SegmentationTypeValues,
    SegmentDescription,
)
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.sr.codedict import codes
from sqlalchemy import select

from onkokkds.bt_yukleme import (
    BtYuklemeHatasi,
    bt_analiz_et,
    yuklemeyi_kaydet,
    zip_guvenli_cikar,
)
from onkokkds.models import BtSonucu
from onkokkds.services import register_doctor

CT_SOP = "1.2.840.10008.5.1.4.1.1.2"
EXPLICIT_VR_LE = "1.2.840.10008.1.2.1"
PAROLA = "cok-guclu-parola-2026"


# --- Sentetik görüntü üreticileri --------------------------------------------


def _ct_yaz(klasor: Path, dilim_sayisi: int = 3) -> list[Path]:
    """4x4 piksellik, eksenel, eşit aralıklı sentetik CT dilimleri yazar."""
    seri = "1.2.3.555"
    yollar: list[Path] = []
    for i in range(dilim_sayisi):
        uid = f"1.2.3.555.{i + 1}"
        yol = klasor / f"ct_{i}.dcm"
        meta = FileMetaDataset()
        meta.MediaStorageSOPClassUID = CT_SOP
        meta.MediaStorageSOPInstanceUID = uid
        meta.TransferSyntaxUID = EXPLICIT_VR_LE
        ds = FileDataset(str(yol), {}, file_meta=meta, preamble=b"\0" * 128)
        ds.SOPClassUID = CT_SOP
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
        ds.ImagePositionPatient = [0.0, 0.0, float(i)]
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.SeriesInstanceUID = seri
        ds.StudyInstanceUID = "1.2.3.554"
        ds.FrameOfReferenceUID = "1.2.3.553"
        ds.SliceThickness = 1.0
        ds.PatientID = "SENTETIK"
        ds.PatientName = "SENTETIK"
        ds.StudyDate = "20200101"
        ds.SeriesNumber = 1
        ds.InstanceNumber = i + 1
        ds.RescaleIntercept = -1024
        ds.RescaleSlope = 1
        ds.PixelData = np.full((4, 4), 100 + i, dtype="<i2").tobytes()
        ds.save_as(str(yol), implicit_vr=False, little_endian=True)
        yollar.append(yol)
    return yollar


def _seg_yaz(klasor: Path, ct_yollari: list[Path], etiket: str = "Tumor") -> Path:
    """Ortadaki 2x2 bölgeyi işaretleyen sentetik bir SEG dosyası yazar."""
    ct_ds = [pydicom.dcmread(yol) for yol in ct_yollari]
    maske = np.zeros((len(ct_ds), 4, 4), dtype=np.uint8)
    maske[:, 1:3, 1:3] = 1
    seg = Segmentation(
        source_images=ct_ds,
        pixel_array=maske,
        segmentation_type=SegmentationTypeValues.BINARY,
        segment_descriptions=[
            SegmentDescription(
                segment_number=1,
                segment_label=etiket,
                segmented_property_category=codes.SCT.Tissue,
                segmented_property_type=codes.SCT.Tissue,
                algorithm_type=SegmentAlgorithmTypeValues.MANUAL,
            )
        ],
        series_instance_uid=hd.UID(),
        series_number=1,
        sop_instance_uid=hd.UID(),
        instance_number=1,
        manufacturer="Test",
        manufacturer_model_name="Test",
        software_versions="1.0",
        device_serial_number="1",
    )
    yol = klasor / "seg.dcm"
    seg.save_as(str(yol))
    return yol


def _zip_yaz(hedef: Path, dosyalar: list[tuple[Path, str]]) -> Path:
    with zipfile.ZipFile(hedef, "w") as arsiv:
        for yol, ad in dosyalar:
            arsiv.write(yol, arcname=ad)
    return hedef


def _kamu_zip(tmp_path: Path) -> Path:
    """Bir hastanın CT ve SEG dosyalarını içeren geçerli zip."""
    klasor = tmp_path / "hasta"
    klasor.mkdir()
    ct = _ct_yaz(klasor)
    seg = _seg_yaz(klasor, ct)
    dosyalar = [(yol, yol.name) for yol in [*ct, seg]]
    return _zip_yaz(tmp_path / "kamu.zip", dosyalar)


# --- Analiz ----------------------------------------------------------------


def test_gecerli_zip_analiz_edilir(tmp_path: Path) -> None:
    sonuc = bt_analiz_et(_kamu_zip(tmp_path), "Tumor")
    assert sonuc["segment_adi"] == "Tumor"
    assert sonuc["dilim_sayisi"] == 3
    assert sonuc["dilim_mm"] == pytest.approx(1.0)
    birinci = sonuc["ozellikler"]["birinci_derece"]
    # 3 dilim x 4 voksel, voksel hacmi 0,5 x 0,5 x 1,0 = 0,25 mm³
    assert birinci["hacim_mm3"] == pytest.approx(3.0)
    assert birinci["ortalama_hu"] == pytest.approx(-923.0)


def test_segment_etiketi_buyuk_kucuk_harf_duyarsiz(tmp_path: Path) -> None:
    sonuc = bt_analiz_et(_kamu_zip(tmp_path), "  tumor ")
    assert sonuc["segment_adi"] == "tumor"


def test_yanlis_segment_etiketi_reddedilir(tmp_path: Path) -> None:
    with pytest.raises(BtYuklemeHatasi, match="yok"):
        bt_analiz_et(_kamu_zip(tmp_path), "Heart")


def test_bos_segment_etiketi_reddedilir(tmp_path: Path) -> None:
    with pytest.raises(BtYuklemeHatasi, match="etiketini"):
        bt_analiz_et(_kamu_zip(tmp_path), "   ")


def test_zip_olmayan_dosya_reddedilir(tmp_path: Path) -> None:
    yol = tmp_path / "metin.zip"
    yol.write_text("bu bir zip değil", encoding="utf-8")
    with pytest.raises(BtYuklemeHatasi, match="zip biçiminde değil"):
        bt_analiz_et(yol, "Tumor")


def test_sadece_ct_varsa_seg_eksigi_bildirilir(tmp_path: Path) -> None:
    klasor = tmp_path / "hasta"
    klasor.mkdir()
    ct = _ct_yaz(klasor)
    yol = _zip_yaz(tmp_path / "ct.zip", [(p, p.name) for p in ct])
    with pytest.raises(BtYuklemeHatasi, match="SEG"):
        bt_analiz_et(yol, "Tumor")


def test_sadece_seg_varsa_ct_eksigi_bildirilir(tmp_path: Path) -> None:
    klasor = tmp_path / "hasta"
    klasor.mkdir()
    ct = _ct_yaz(klasor)
    seg = _seg_yaz(klasor, ct)
    yol = _zip_yaz(tmp_path / "seg.zip", [(seg, seg.name)])
    with pytest.raises(BtYuklemeHatasi, match="CT dosyası yok"):
        bt_analiz_et(yol, "Tumor")


# --- Zip güvenliği ve sınırlar ---------------------------------------------


def test_klasor_disina_cikan_yol_reddedilir(tmp_path: Path) -> None:
    yol = tmp_path / "kotu.zip"
    with zipfile.ZipFile(yol, "w") as arsiv:
        arsiv.writestr("../disari.dcm", b"x")
    with pytest.raises(BtYuklemeHatasi, match="güvenli olmayan"):
        zip_guvenli_cikar(yol, tmp_path / "hedef")
    assert not (tmp_path / "disari.dcm").exists()


def test_mutlak_yol_reddedilir(tmp_path: Path) -> None:
    yol = tmp_path / "mutlak.zip"
    with zipfile.ZipFile(yol, "w") as arsiv:
        arsiv.writestr("/etc/okkds_test.dcm", b"x")
    with pytest.raises(BtYuklemeHatasi, match="güvenli olmayan"):
        zip_guvenli_cikar(yol, tmp_path / "hedef")


def test_cok_fazla_dosya_reddedilir(tmp_path: Path) -> None:
    yol = tmp_path / "cok.zip"
    with zipfile.ZipFile(yol, "w") as arsiv:
        arsiv.writestr("a.dcm", b"1")
        arsiv.writestr("b.dcm", b"2")
    with pytest.raises(BtYuklemeHatasi, match="en fazla 1 dosya"):
        zip_guvenli_cikar(yol, tmp_path / "hedef", max_dosya=1)


def test_acik_boyut_siniri_asilirsa_reddedilir(tmp_path: Path) -> None:
    yol = tmp_path / "buyuk.zip"
    with zipfile.ZipFile(yol, "w", compression=zipfile.ZIP_DEFLATED) as arsiv:
        arsiv.writestr("a.dcm", b"0" * 5000)
    with pytest.raises(BtYuklemeHatasi, match="boyut sınırı"):
        zip_guvenli_cikar(yol, tmp_path / "hedef", max_acik=100)


def test_yukleme_siniri_asilirsa_yazma_kesilir(tmp_path: Path) -> None:
    hedef = tmp_path / "y.zip"
    with pytest.raises(BtYuklemeHatasi, match="çok büyük"):
        yuklemeyi_kaydet(io.BytesIO(b"x" * 100), hedef, ust_sinir=10)


def test_bos_yukleme_reddedilir(tmp_path: Path) -> None:
    with pytest.raises(BtYuklemeHatasi, match="boş"):
        yuklemeyi_kaydet(io.BytesIO(b""), tmp_path / "b.zip")


# --- Web akışı ---------------------------------------------------------------

EMAIL = "bt.hekim@ornek.com"


def _hekim_olustur(app, email: str) -> None:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        register_doctor(db, email, "Dr. BT", PAROLA)


def _giris(client: TestClient, email: str) -> None:
    sayfa = client.get("/doktor/giris")
    yanit = client.post(
        "/doktor/giris",
        data={"email": email, "password": PAROLA, "csrf_token": csrf(sayfa.text)},
    )
    assert yanit.status_code == 303


def _hasta_olustur(client: TestClient, ad: str = "Hasta Alfa") -> int:
    sayfa = client.get("/doktor/hastalar")
    yanit = client.post(
        "/doktor/hastalar", data={"display_name": ad, "csrf_token": csrf(sayfa.text)}
    )
    eslesme = re.search(r"/doktor/hasta/(\d+)", yanit.headers["location"])
    assert eslesme
    return int(eslesme.group(1))


def _yukle(client: TestClient, pid: int, zip_yolu: Path, segment: str, token: str) -> object:
    return client.post(
        f"/doktor/hasta/{pid}/bt-yukle",
        data={"segment_adi": segment, "csrf_token": token},
        files={"dosya": ("kamu.zip", zip_yolu.read_bytes(), "application/zip")},
    )


def test_hekim_bt_yukler_ve_sonuc_kaydedilir(app, client, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _hekim_olustur(app, EMAIL)
    _giris(client, EMAIL)
    pid = _hasta_olustur(client)
    token = csrf(client.get(f"/doktor/hasta/{pid}").text)

    yanit = _yukle(client, pid, _kamu_zip(tmp_path), "Tumor", token)
    assert yanit.status_code == 303
    assert yanit.headers["location"] == f"/doktor/hasta/{pid}?bt=1"

    sayfa = client.get(f"/doktor/hasta/{pid}?bt=1")
    assert "BT analizi tamamlandı" in sayfa.text
    assert "Tumor" in sayfa.text
    with app.state.session_factory() as db:
        kayitlar = db.scalars(select(BtSonucu).where(BtSonucu.patient_id == pid)).all()
        assert len(kayitlar) == 1
        assert kayitlar[0].dilim_sayisi == 3


def test_yanlis_segment_hata_sayfasi_gosterir(app, client, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _hekim_olustur(app, EMAIL)
    _giris(client, EMAIL)
    pid = _hasta_olustur(client)
    token = csrf(client.get(f"/doktor/hasta/{pid}").text)

    yanit = _yukle(client, pid, _kamu_zip(tmp_path), "Heart", token)
    assert yanit.status_code == 400
    assert "yok" in yanit.text
    with app.state.session_factory() as db:
        assert db.scalars(select(BtSonucu)).all() == []


def test_baska_hekimin_hastasina_yuklenemez(app, client, new_client, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _hekim_olustur(app, EMAIL)
    _hekim_olustur(app, "diger.hekim@ornek.com")
    _giris(client, EMAIL)
    pid = _hasta_olustur(client)

    diger = new_client()
    _giris(diger, "diger.hekim@ornek.com")
    token = csrf(diger.get("/doktor/hastalar").text)
    yanit = _yukle(diger, pid, _kamu_zip(tmp_path), "Tumor", token)
    assert yanit.status_code == 404


def test_giris_yokken_yuklenemez(client, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    yanit = client.post(
        "/doktor/hasta/1/bt-yukle",
        data={"segment_adi": "Tumor", "csrf_token": "x"},
        files={"dosya": ("kamu.zip", b"x", "application/zip")},
    )
    assert yanit.status_code == 303
    assert yanit.headers["location"] == "/doktor/giris"


def test_csrf_olmadan_yuklenemez(app, client, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _hekim_olustur(app, EMAIL)
    _giris(client, EMAIL)
    pid = _hasta_olustur(client)
    yanit = _yukle(client, pid, _kamu_zip(tmp_path), "Tumor", "yanlis-belirtec")
    assert yanit.status_code == 403
