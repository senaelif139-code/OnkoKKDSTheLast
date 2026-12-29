"""Tümör dilimleri ısı görseli: akciğer CT dilimlerinde tümör kısmının HU değerine göre renklenmesi.

Görsel bellekte üretilir ve PNG bayt dizisi olarak döner. PNG, standart kütüphanelerle yazılır;
yeni bir bağımlılık gerektirmez. Görselin saklanıp saklanmayacağına bu modül karar vermez.
"""

from __future__ import annotations

import struct
import zlib

import numpy as np

from .goruntu import CtHacmi

AKCIGER_PENCERESI = (-1350.0, 150.0)  # W1500 L-600: akciğer dokusu için gri skala
ISI_ARALIGI = (-100.0, 200.0)  # tümör voksellerinin renk aralığı; hastalar arasında sabit
KIRPMA_PAYI = 8  # tümör kutusunun etrafında bırakılan piksel
EN_FAZLA_KARE = 12  # görselde en fazla gösterilecek tümörlü dilim
KOLON = 4  # yan yana en fazla kare sayısı
ARA = 2  # kareler arası boşluk (piksel)
HEDEF_KENAR = 160  # kareler, en uzun kenarı bu civarında olacak şekilde büyütülür
OLCEK_EN_BUYUK = 16  # büyütme katsayısının üst sınırı

# Soğuk (koyu mor) → sıcak (kırmızı) → en sıcak (sarı)
_RENK_DURAKLARI = np.array([[40, 0, 120], [240, 60, 40], [255, 240, 60]], dtype=float)
_RENK_KONUMLARI = np.array([0.0, 0.5, 1.0])


def _gri(hu: np.ndarray) -> np.ndarray:
    alt, ust = AKCIGER_PENCERESI
    oran = (np.clip(hu, alt, ust) - alt) / (ust - alt)
    return (oran * 255).astype(np.uint8)


def _isi_rgb(hu: np.ndarray) -> np.ndarray:
    alt, ust = ISI_ARALIGI
    oran = (np.clip(hu, alt, ust) - alt) / (ust - alt)
    kanallar = [np.interp(oran, _RENK_KONUMLARI, _RENK_DURAKLARI[:, k]) for k in range(3)]
    return np.stack(kanallar, axis=-1).astype(np.uint8)


def _birlesik_kutu(maske: np.ndarray) -> tuple[slice, slice]:
    """Tüm dilimlerdeki tümörü kapsayan dikdörtgen; etrafına KIRPMA_PAYI kadar pay bırakır."""
    birlesik = maske.any(axis=0)
    satirlar = np.flatnonzero(birlesik.any(axis=1))
    sutunlar = np.flatnonzero(birlesik.any(axis=0))
    yukseklik, genislik = birlesik.shape
    return (
        slice(
            max(0, int(satirlar[0]) - KIRPMA_PAYI),
            min(yukseklik, int(satirlar[-1]) + 1 + KIRPMA_PAYI),
        ),
        slice(
            max(0, int(sutunlar[0]) - KIRPMA_PAYI),
            min(genislik, int(sutunlar[-1]) + 1 + KIRPMA_PAYI),
        ),
    )


def _kare(hacim: CtHacmi, maske: np.ndarray, z: int, kutu: tuple[slice, slice]) -> np.ndarray:
    satir, sutun = kutu
    hu = hacim.hu[z][satir, sutun]
    gri = _gri(hu)
    rgb = np.stack([gri, gri, gri], axis=-1)
    tumor = maske[z][satir, sutun]
    rgb[tumor] = _isi_rgb(hu[tumor])
    return rgb


def _olcek(boyut: tuple[int, int]) -> int:
    """Küçük kesitler okunsun diye en uzun kenarı HEDEF_KENAR civarına büyütme katsayısı."""
    return min(OLCEK_EN_BUYUK, max(1, -(-HEDEF_KENAR // max(boyut))))


def _png(rgb: np.ndarray) -> bytes:
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    yukseklik, genislik, _ = rgb.shape
    ham = b"".join(b"\x00" + rgb[satir].tobytes() for satir in range(yukseklik))

    def parca(tip: bytes, veri: bytes) -> bytes:
        crc = zlib.crc32(tip + veri) & 0xFFFFFFFF
        return struct.pack(">I", len(veri)) + tip + veri + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", genislik, yukseklik, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + parca(b"IHDR", ihdr)
        + parca(b"IDAT", zlib.compress(ham, 9))
        + parca(b"IEND", b"")
    )


def isi_montaji_png(hacim: CtHacmi, maske: np.ndarray) -> bytes:
    """Tümörlü dilimleri yan yana dizen ısı görselini PNG bayt dizisi olarak döner.

    En fazla EN_FAZLA_KARE dilim, tümörlü dilimler arasından eşit aralıkla seçilir.
    """
    if maske.shape != hacim.hu.shape:
        raise ValueError("Maske ve CT boyutu eşleşmiyor.")
    tumorlu = [z for z in range(maske.shape[0]) if maske[z].any()]
    if not tumorlu:
        raise ValueError("Maske boş.")
    konumlar = np.linspace(0, len(tumorlu) - 1, num=min(len(tumorlu), EN_FAZLA_KARE))
    secim = sorted({tumorlu[int(i)] for i in np.round(konumlar)})

    kutu = _birlesik_kutu(maske)
    kareler = [_kare(hacim, maske, z, kutu) for z in secim]
    olcek = _olcek(kareler[0].shape[:2])
    kareler = [np.repeat(np.repeat(kare, olcek, axis=0), olcek, axis=1) for kare in kareler]
    h, w = kareler[0].shape[:2]
    kolon = min(KOLON, len(kareler))
    satir_sayisi = -(-len(kareler) // kolon)
    tuval = np.zeros(
        (satir_sayisi * h + (satir_sayisi - 1) * ARA, kolon * w + (kolon - 1) * ARA, 3),
        dtype=np.uint8,
    )
    for i, kare in enumerate(kareler):
        satir, sutun = divmod(i, kolon)
        y, x = satir * (h + ARA), sutun * (w + ARA)
        tuval[y : y + h, x : x + w] = kare
    return _png(tuval)
