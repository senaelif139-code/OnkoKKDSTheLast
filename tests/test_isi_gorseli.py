"""Tümör dilimleri ısı görseli: PNG biçimi, boyut ve renklerin doğruluğu."""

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


def test_png_gecerli_ve_boyutu_dogru():
    hacim, maske = _ornek(3)
    png = isi_montaji_png(hacim, maske)
    genislik, yukseklik, piksel = _png_coz(png)
    # Tümör kutusu 5..9 + 8 piksel pay, görüntü sınırıyla kırpılır: 0..17 → 18 piksel.
    # 18 piksellik kare, en uzun kenarı 160 olacak şekilde 9 kat büyütülür: 162 piksel.
    # Üç dilim tek satırda: 3 * 162 + 2 * 2 boşluk = 490.
    assert (genislik, yukseklik) == (490, 162)
    assert piksel.shape == (162, 490, 3)


def test_tumor_renkli_arka_plan_gri():
    hacim, maske = _ornek(1)
    _, _, piksel = _png_coz(isi_montaji_png(hacim, maske))
    # Kesitteki (5, 5) noktası büyütülmüş görüntüde 45..53 aralığındaki blokta yer alır.
    tumor_pikseli = piksel[49, 49]
    arka_plan = piksel[0, 0]
    # Tümör HU 50 → renk skalasının ortası: kırmızıya yakın, gri değil.
    assert not (tumor_pikseli[0] == tumor_pikseli[1] == tumor_pikseli[2])
    assert list(tumor_pikseli) == [240, 60, 40]
    # Arka plan HU -1000 → gri; üç kanal eşit.
    assert arka_plan[0] == arka_plan[1] == arka_plan[2]


def test_renk_ve_gri_skala_sinirlari():
    assert list(_isi_rgb(np.array([-100.0]))[0]) == [40, 0, 120]
    assert list(_isi_rgb(np.array([200.0]))[0]) == [255, 240, 60]
    assert list(_isi_rgb(np.array([500.0]))[0]) == [255, 240, 60]  # aralık dışı kırpılır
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


def test_cok_dilimde_en_fazla_12_kare():
    hacim, maske = _ornek(30)
    genislik, yukseklik, _ = _png_coz(isi_montaji_png(hacim, maske))
    # 12 kare (her biri 162 piksel), 4 kolon, 3 satır: 4 * 162 + 3 * 2 ve 3 * 162 + 2 * 2
    assert (genislik, yukseklik) == (4 * 162 + 3 * 2, 3 * 162 + 2 * 2)


def test_bt_analizi_gorseli_uretir(tmp_path):  # type: ignore[no-untyped-def]
    from test_bt_yukleme import _kamu_zip

    from onkokkds.bt_yukleme import bt_analiz_et

    sonuc = bt_analiz_et(_kamu_zip(tmp_path), "Tumor")
    png = sonuc["isi_png"]
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    genislik, yukseklik, _ = _png_coz(png)
    # Sentetik tümör çok küçüktür (kesit 16x4 piksel); görsel yine de okunabilir boyutta olmalı.
    assert yukseklik >= 40
    assert genislik >= 160
