"""Dilim ısı tablosunu ekranda göstermek için sayılardan renk sınıfı üretir.

Sayılar analiz/goruntu.py içinde hesaplanır. Bu modül yalnızca sunum içindir.
Renkler style.css içinde .isi-0 ... .isi-9 sınıflarıyla verilir.
"""

from __future__ import annotations

from typing import Any

ISI_SINIF_SAYISI = 10  # 0 (boş hücre) ile 9 (en yoğun) arası
# Bu kenardan (piksel) küçük BT dilimlerinde görüntü ve tablo yorumlanmaz; sayfada uyarı çıkar.
KUCUK_DILIM_KENARI = 64


def _aralik_etiketleri(sinirlar: list[int]) -> list[str]:
    son_indeks = len(sinirlar) - 2
    etiketler: list[str] = []
    for i in range(len(sinirlar) - 1):
        if i == son_indeks:
            etiketler.append(f"{sinirlar[i]} ve üzeri")
        else:
            etiketler.append(f"{sinirlar[i]} ile {sinirlar[i + 1]}")
    return etiketler


def _sinif(sayi: int, en_buyuk: int) -> int:
    if sayi <= 0 or en_buyuk <= 0:
        return 0
    return 1 + min(ISI_SINIF_SAYISI - 2, int(sayi / en_buyuk * (ISI_SINIF_SAYISI - 1)))


def isi_tablosu_gorunumu(isi: dict[str, Any] | None) -> dict[str, Any] | None:
    """Kayıtlı ısı tablosunu şablon için hazırlar. Tablo yoksa None döner."""
    if not isi or not isi.get("satirlar"):
        return None
    en_buyuk = max(max(satir["sayilar"]) for satir in isi["satirlar"])
    satirlar = []
    for satir in isi["satirlar"]:
        hucreler = [{"sayi": sayi, "sinif": _sinif(sayi, en_buyuk)} for sayi in satir["sayilar"]]
        satirlar.append(
            {
                "dilim": satir["dilim"],
                "alan_mm2": satir["alan_mm2"],
                "hucreler": hucreler,
            }
        )
    kenar = isi.get("en_kucuk_kenar")
    return {
        "etiketler": _aralik_etiketleri(isi["sinirlar"]),
        "satirlar": satirlar,
        "en_kucuk_kenar": kenar,
        "kucuk_dilim": kenar is not None and kenar < KUCUK_DILIM_KENARI,
    }
