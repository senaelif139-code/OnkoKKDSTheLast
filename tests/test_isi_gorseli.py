"""Tümör dilimleri ısı görseli: PNG biçimi, düzen, boyut ve renklerin doğruluğu."""

from __future__ import annotations

import struct
import zlib

import numpy as np
import pytest

from onkokkds.analiz.goruntu import CtHacmi
from onkokkds.analiz.isi_gorseli import _gri, _isi_rgb, isi_montaji_png


def _png_coz(png: bytes) -> tuple[int, int, np.ndarray]:
    """Test için küçük bir PNG çözücü. Görselin gerçekten okunabildiğini doğrular."""
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    pos = 8
    genislik = yukseklik = 0
    idat = b""
    while pos < len(png):
        (uzunluk,) = struct.unpack(">I", png[pos : pos + 4])
        tip = png[pos + 4 : pos + 8]
        veri = png[pos + 8 : pos + 8 + uzunluk]
        crc = struct.unpack(">I", png[pos + 8 + uzunluk : pos + 12 + uzunluk])[0]
        assert zlib.crc32(tip + veri) & 0xFFFFFFFF == crc, tip
        if tip == b"IHDR":
            genislik, yukseklik = struct.unpack(">II", veri[:8])
        if tip == b"IDAT":
            idat += veri
        pos += 12 + uzunluk
    ham = np.frombuffer(zlib.decompress(idat), dtype=np.uint8).reshape(yukseklik, 1 + genislik * 3)
    piksel = ham[:, 1:].reshape(yukseklik, genislik, 3)
    return genislik, yukseklik, piksel


def _ornek(dilim_sayisi: int = 3) -> tuple[CtHacmi, np.ndarray]:
    hu = np.full((dilim_sayisi, 20, 20), -1000.0)
    hu[:, 5:10, 5:10] = 50.0  # tümör: [0, 100) aralığı
    maske = np.zeros((dilim_sayisi, 20, 20), dtype=bool)
    maske[:, 5:10, 5:10] = True
    return CtHacmi(hu=hu, piksel_mm=(0.5, 0.5), dilim_mm=1.0, sop_uidler=()), maske


def test_png_gecerli_ve_iki_satirli_duzen():
    hacim, maske = _ornek(3)
    genislik, yukseklik, piksel = _png_coz(isi_montaji_png(hacim, maske))
    # Üç tümörlü dilim: her sütun 256 piksel, sütunlar arası 2 piksel → 3 * 256 + 2 * 2 = 772.
    # İki satır (tam dilim ve büyütülmüş tümör): 2 * 256 + 2 = 514.
    assert (genislik, yukseklik) == (772, 514)
    assert piksel.shape == (514, 772, 3)


def test_tumor_renkli_arka_plan_gri():
    hacim, maske = _ornek(1)
    _, _, piksel = _png_coz(isi_montaji_png(hacim, maske))
    # 20x20 kesit 240 piksele büyütülür ve 256'lık kutuya 8 piksel pay ile ortalanır.
    # Kesitteki (5, 5) noktası üst satırda 68..79 aralığındaki blokta yer alır.
    assert list(piksel[74, 74]) == [240, 60, 40]
    # Arka plan HU -1000 → gri; üç kanal eşit.
    assert piksel[8, 8][0] == piksel[8, 8][1] == piksel[8, 8][2]


def test_renk_ve_gri_skala_sinirlari():
    assert list(_isi_rgb(np.array([-100.0]), (-100.0, 200.0))[0]) == [40, 0, 120]
    assert list(_isi_rgb(np.array([200.0]), (-100.0, 200.0))[0]) == [255, 240, 60]
    assert list(_isi_rgb(np.array([500.0]), (-100.0, 200.0))[0]) == [255, 240, 60]
    assert _gri(np.array([-1350.0]))[0] == 0
    assert _gri(np.array([150.0]))[0] == 255


def test_bos_maske_hata_verir():
    hacim, maske = _ornek(2)
    maske[:] = False
    with pytest.raises(ValueError, match="Maske boş"):
        isi_montaji_png(hacim, maske)


def test_uyumsuz_boyut_hata_verir():
    hacim, maske = _ornek(2)
    with pytest.raises(ValueError, match="eşleşmiyor"):
        isi_montaji_png(hacim, maske[:1])


def test_cok_tumorlu_dilimde_en_fazla_uc_sutun():
    hacim, maske = _ornek(30)
    genislik, yukseklik, _ = _png_coz(isi_montaji_png(hacim, maske))
    # Tümörün başı, ortası ve sonundan üç dilim: 3 sütun, 2 satır.
    assert (genislik, yukseklik) == (3 * 256 + 2 * 2, 2 * 256 + 2)


def test_buyuk_dilim_bloklara_indirgenir_ve_tumor_kaybolmaz():
    # 600x600 kesit: en uzun kenar 256'yı aştığı için 3x3 bloklara indirgenir (200 piksel).
    hu = np.full((1, 600, 600), -1000.0)
    hu[0, 100:102, 100:102] = 50.0  # 2x2 küçük tümör
    maske = np.zeros((1, 600, 600), dtype=bool)
    maske[0, 100:102, 100:102] = True
    hacim = CtHacmi(hu=hu, piksel_mm=(0.7, 0.7), dilim_mm=1.0, sop_uidler=())

    genislik, yukseklik, piksel = _png_coz(isi_montaji_png(hacim, maske))
    assert (genislik, yukseklik) == (256, 2 * 256 + 2)
    # 200 piksellik kare 256'da 28 piksel pay ile ortalanır. Tümör 33. blokta: 28 + 33 = 61.
    assert list(piksel[61, 61]) == [240, 60, 40]
    assert piksel[28, 28][0] == piksel[28, 28][1] == piksel[28, 28][2]


def test_renkler_hastanin_tumorune_gore_ayarlanir():
    # Tümörün sol kısmı 0 HU, sağ kısmı 100 HU: en soğuk değer mor, en sıcak değer sarı olmalı.
    hu = np.full((1, 20, 20), -1000.0)
    hu[0, 5:10, 5:7] = 0.0
    hu[0, 5:10, 7:10] = 100.0
    maske = np.zeros((1, 20, 20), dtype=bool)
    maske[0, 5:10, 5:10] = True
    hacim = CtHacmi(hu=hu, piksel_mm=(0.5, 0.5), dilim_mm=1.0, sop_uidler=())

    _, _, piksel = _png_coz(isi_montaji_png(hacim, maske))
    # Üst satır: native (5, 5) bloğu 68..79, native (5, 9) bloğu 116..127 aralığında.
    assert list(piksel[74, 74]) == [40, 0, 120]
    assert list(piksel[74, 122]) == [255, 240, 60]


def test_bt_analizi_gorseli_uretir(tmp_path):  # type: ignore[no-untyped-def]
    from test_bt_yukleme import _kamu_zip

    from onkokkds.bt_yukleme import bt_analiz_et

    sonuc = bt_analiz_et(_kamu_zip(tmp_path), "Tumor")
    png = sonuc["isi_png"]
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    genislik, yukseklik, _ = _png_coz(png)
    # Sentetik kesit çok küçüktür (4x4 piksel); görsel yine de okunabilir boyutta büyütülür.
    assert yukseklik == 2 * 256 + 2
    assert genislik >= 256
