"""Kamu veri setindeki vakalar: önbellekli yükleme, vaka arama ve öneri üretimi.

Bu vakalar hasta verisi değildir. Kamu veri setinin kimliklerini (ör. R01-003) taşır.
Yalnızca standart kütüphane kullanır, böylece web uygulaması numpy olmadan çalışır.
"""

from __future__ import annotations

import re
from pathlib import Path

from .analiz.kural_motoru import OlcumDurumu, Oneri, molekuler_oneriler, yan_etki_degerlendir
from .klinik_veri import KlinikKayit, YuklemeSonucu, yukle_klinik_csv

VAKA_NO_DESENI = re.compile(r"^[A-Za-z0-9-]{1,20}$")
_onbellek: dict[str, tuple[int, YuklemeSonucu]] = {}


def kamu_sonucu(yol: str) -> YuklemeSonucu | None:
    """CSV'yi yükler. Dosya yoksa None döner. Dosya değişirse yeniden okur."""
    dosya = Path(yol)
    if not dosya.is_file():
        return None
    degisim = dosya.stat().st_mtime_ns
    onceki = _onbellek.get(yol)
    if onceki is not None and onceki[0] == degisim:
        return onceki[1]
    sonuc = yukle_klinik_csv(dosya)
    _onbellek[yol] = (degisim, sonuc)
    return sonuc


def vaka_bul(sonuc: YuklemeSonucu, vaka_no: str) -> KlinikKayit | None:
    if not VAKA_NO_DESENI.fullmatch(vaka_no):
        return None
    for kayit in sonuc.kayitlar:
        if kayit.hasta_no == vaka_no:
            return kayit
    return None


def vaka_degerlendir(kayit: KlinikKayit) -> tuple[list[Oneri], list[OlcumDurumu]]:
    """Moleküler kuralları ve yan etki kurallarını birlikte çalıştırır.

    Kamu veri setinde yan etki ölçümü yoktur. Bu nedenle yan etki kuralları 'ölçülmedi'
    olarak döner ve öneri üretmez.
    """
    molekuler = molekuler_oneriler(kayit)
    yan_oneriler, durumlar = yan_etki_degerlendir({})
    return molekuler + yan_oneriler, durumlar
