"""Tümör dilimleri ısı görseli: tümörün başı, ortası ve sonundan dilimler, tam ve büyütülmüş.

Görsel bellekte üretilir ve PNG bayt dizisi olarak döner. PNG, standart kütüphanelerle yazılır;
yeni bir bağımlılık gerektirmez. Görselin saklanıp saklanmayacağına bu modül karar vermez.

Düzen: üstteki satır tam dilimleri, alttaki satır aynı dilimlerin tümör kısmının büyütülmüş
halini gösterir.
"""

from __future__ import annotations

import struct
import zlib

import numpy as np

from .goruntu import CtHacmi

AKCIGER_PENCERESI = (-1350.0, 150.0)  # W1500 L-600: akciğer dokusu için gri skala
ISI_YUZDELIKLERI = (2.0, 98.0)  # renk aralığı: bu hastanın tümör HU değerlerinin yüzdelikleri
KARE_KENAR = 256  # her kare bu boyutlu bir kutuya sığdırılır
OLCEK_EN_BUYUK = 64  # küçük kareler için büyütme katsayısının üst sınırı
EN_FAZLA_DILIM = 3  # tümörün başı, ortası ve sonu
KIRPMA_PAYI = 12  # büyütülmüş tümör kutusunun etrafındaki pay (piksel)
ARA = 2  # kareler arası boşluk (piksel)

# Soğuk (koyu mor) → sıcak (kırmızı) → en sıcak (sarı)
_RENK_DURAKLARI = np.array([[40, 0, 120], [240, 60, 40], [255, 240, 60]], dtype=float)
_RENK_KONUMLARI = np.array([0.0, 0.5, 1.0])


def _gri(hu: np.ndarray) -> np.ndarray:
    alt, ust = AKCIGER_PENCERESI
    oran = (np.clip(hu, alt, ust) - alt) / (ust - alt)
    return (oran * 255).astype(np.uint8)


def _isi_rgb(hu: np.ndarray, aralik: tuple[float, float]) -> np.ndarray:
    alt, ust = aralik
    oran = (np.clip(hu, alt, ust) - alt) / (ust - alt)
    kanallar = [np.interp(oran, _RENK_KONUMLARI, _RENK_DURAKLARI[:, k]) for k in range(3)]
    return np.stack(kanallar, axis=-1).astype(np.uint8)


def _blok_topla(deger: np.ndarray, f: int) -> np.ndarray:
    """Değerleri f x f bloklar halinde toplar. Kenarlar sıfırla tamamlanır."""
    yukseklik, genislik = deger.shape[:2]
    ph, pw = -(-yukseklik // f) * f, -(-genislik // f) * f
    dolgu = [(0, ph - yukseklik), (0, pw - genislik)] + [(0, 0)] * (deger.ndim - 2)
    p = np.pad(deger, dolgu)
    return p.reshape(ph // f, f, pw // f, f, *p.shape[2:]).sum(axis=(1, 3))


def _kare(hu: np.ndarray, tumor: np.ndarray, f: int, aralik: tuple[float, float]) -> np.ndarray:
    """Tek dilimin RGB karesi (2B). f > 1 ise f x f bloklara indirgenir.

    Blokta tümör varsa blok tümör renginin ortalamasını alır; yoksa gri dokunun ortalamasını.
    Böylece küçük tümörler indirgemede kaybolmaz.
    """
    gri = np.stack([_gri(hu)] * 3, axis=-1).astype(float)
    if f == 1:
        isi = _isi_rgb(hu, aralik).astype(float)
        return np.where(tumor[..., None], isi, gri).astype(np.uint8)
    alan = _blok_topla(np.ones(hu.shape), f)
    gri_ort = _blok_topla(gri, f) / alan[..., None]
    tumor_say = _blok_topla(tumor.astype(float), f)
    isi_toplam = _blok_topla(_isi_rgb(hu, aralik).astype(float) * tumor[..., None], f)
    isi_ort = isi_toplam / np.maximum(tumor_say, 1.0)[..., None]
    return np.where((tumor_say > 0)[..., None], isi_ort, gri_ort).astype(np.uint8)


def _sigdir(hu: np.ndarray, tumor: np.ndarray, aralik: tuple[float, float]) -> np.ndarray:
    """Kareyi en uzun kenarı KARE_KENAR'ı aşmayacak şekilde küçültür ya da büyütür."""
    en_uzun = max(hu.shape)
    if en_uzun > KARE_KENAR:
        return _kare(hu, tumor, -(-en_uzun // KARE_KENAR), aralik)
    k = min(OLCEK_EN_BUYUK, max(1, KARE_KENAR // en_uzun))
    kare = _kare(hu, tumor, 1, aralik)
    return np.repeat(np.repeat(kare, k, axis=0), k, axis=1)


def _kutula(kare: np.ndarray) -> np.ndarray:
    """Kareyi KARE_KENAR x KARE_KENAR siyah bir kutunun ortasına yerleştirir."""
    h, w = kare.shape[:2]
    tuval = np.zeros((KARE_KENAR, KARE_KENAR, 3), dtype=np.uint8)
    y, x = (KARE_KENAR - h) // 2, (KARE_KENAR - w) // 2
    tuval[y : y + h, x : x + w] = kare
    return tuval


def _tumor_kutusu(maske: np.ndarray) -> tuple[slice, slice]:
    """Seçilen dilimlerdeki tümörü kapsayan kutu; etrafına KIRPMA_PAYI kadar pay bırakır."""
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
    """Tümörün başı, ortası ve sonundan en fazla üç dilimi PNG olarak döner.

    Üst satır tam dilimleri, alt satır tümör kısmının büyütülmüş halini gösterir.
    Renkler bu hastanın tümör değerleri içinde göreli ayarlanır.
    """
    if maske.shape != hacim.hu.shape:
        raise ValueError("Maske ve CT boyutu eşleşmiyor.")
    tumorlu = [z for z in range(maske.shape[0]) if maske[z].any()]
    if not tumorlu:
        raise ValueError("Maske boş.")
    konumlar = np.linspace(0, len(tumorlu) - 1, num=min(len(tumorlu), EN_FAZLA_DILIM))
    secim = sorted({tumorlu[int(i)] for i in np.round(konumlar)})

    alt, ust = np.percentile(hacim.hu[maske], ISI_YUZDELIKLERI)
    if ust - alt < 1.0:
        alt, ust = alt - 0.5, ust + 0.5
    aralik = (float(alt), float(ust))

    kutu = _tumor_kutusu(maske[secim])
    tam = [_kutula(_sigdir(hacim.hu[z], maske[z], aralik)) for z in secim]
    buyutulmus = [_kutula(_sigdir(hacim.hu[z][kutu], maske[z][kutu], aralik)) for z in secim]

    kolon = len(secim)
    tuval = np.zeros(
        (2 * KARE_KENAR + ARA, kolon * KARE_KENAR + (kolon - 1) * ARA, 3), dtype=np.uint8
    )
    for sutun, (ust_kare, alt_kare) in enumerate(zip(tam, buyutulmus, strict=True)):
        x = sutun * (KARE_KENAR + ARA)
        tuval[:KARE_KENAR, x : x + KARE_KENAR] = ust_kare
        tuval[KARE_KENAR + ARA :, x : x + KARE_KENAR] = alt_kare
    return _png(tuval)
