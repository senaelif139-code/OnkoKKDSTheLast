"""Test amaçlı EKG ve kan ölçümleri: izinli alanlar ve makul değer aralıkları.

Bu değerler yalnızca yapay test hastaları için girilir. Gerçek hasta verisi girilmez.
Aralıklar yazım hatalarını (örneğin 7 yerine 70) yakalamak için vardır, tıbbi eşik değildir.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


class OlcumHatasi(ValueError):
    """Kullanıcıya gösterilebilecek Türkçe doğrulama hatası."""


@dataclass(frozen=True)
class AlanTanimi:
    tur: str  # "ekg" ya da "kan"
    birim: str
    alt: float
    ust: float


# Alan adı (ekranda görünen ve saklanan metin) -> tanım.
ALANLAR: dict[str, AlanTanimi] = {
    "QTc (ms)": AlanTanimi("ekg", "ms", 300, 700),
    "Kalp hızı (dk)": AlanTanimi("ekg", "/dk", 30, 220),
    "Hemoglobin (g/dL)": AlanTanimi("kan", "g/dL", 3, 20),
    "Trombosit (10^9/L)": AlanTanimi("kan", "10^9/L", 1, 1000),
    "Nötrofil (10^9/L)": AlanTanimi("kan", "10^9/L", 0, 50),
    "ALT (U/L)": AlanTanimi("kan", "U/L", 0, 2000),
    "AST (U/L)": AlanTanimi("kan", "U/L", 0, 2000),
    "Kreatinin (mg/dL)": AlanTanimi("kan", "mg/dL", 0.1, 15),
    "Bilirubin (mg/dL)": AlanTanimi("kan", "mg/dL", 0, 30),
}

TUR_ADLARI = {"ekg": "EKG", "kan": "Kan"}


@dataclass(frozen=True)
class TemizOlcum:
    tur: str
    alan: str
    birim: str
    deger: float


def olcum_dogrula(alan: str, deger: str) -> TemizOlcum:
    """Formdan gelen alan ve değeri kontrol eder. Hatalıysa OlcumHatasi fırlatır."""
    tanim = ALANLAR.get(alan)
    if tanim is None:
        raise OlcumHatasi("Seçilen alan listede yok.")
    metin = (deger or "").strip().replace(",", ".")
    try:
        sayi = float(metin)
    except ValueError as exc:
        raise OlcumHatasi("Değer bir sayı olmalı. Örnek: 412 ya da 1,2") from exc
    if not math.isfinite(sayi):
        raise OlcumHatasi("Değer geçerli bir sayı olmalı.")
    if not tanim.alt <= sayi <= tanim.ust:
        raise OlcumHatasi(
            f"{alan} için değer {tanim.alt:g} ile {tanim.ust:g} arasında olmalı. "
            "Yazım hatası olabilir."
        )
    return TemizOlcum(tur=tanim.tur, alan=alan, birim=tanim.birim, deger=sayi)
