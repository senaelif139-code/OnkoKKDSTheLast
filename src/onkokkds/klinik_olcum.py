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


# --- Değerlendirme -----------------------------------------------------------
#
# Derece eşikleri ekibin CTCAE v5.0 Quick Reference belgesinden alınmıştır (QT uzaması,
# anemi, trombosit ve nötrofil azalması, ALT/AST ve kreatinin/bilirubin artışı).
# Artış ve azalma dereceleri üst sınıra (ULN) ve alt sınıra (LLN) göre hesaplanır.
# Aşağıdaki ULN/LLN değerleri yalnızca varsayılan başlangıç değerleridir. Laboratuvarın
# kendi aralığı esastır. Kalp hızı için CTCAE derecesi semptoma dayandığından sayıyla
# derecelendirilmez. Bu değerlendirme tanı değildir. Yorum hekime aittir.

ULN_VARSAYILAN: dict[str, float] = {
    "ALT (U/L)": 40.0,
    "AST (U/L)": 40.0,
    "Kreatinin (mg/dL)": 1.3,
    "Bilirubin (mg/dL)": 1.2,
}
LLN_VARSAYILAN: dict[str, float] = {
    "Hemoglobin (g/dL)": 12.0,
    "Trombosit (10^9/L)": 150.0,
    "Nötrofil (10^9/L)": 1.5,
}
# Artış: ULN'nin katları (derece 1, 2, 3, ... için sınırlar).
_ARTIS_CARPANLARI: dict[str, tuple[float, ...]] = {
    "ALT (U/L)": (3.0, 5.0, 20.0),
    "AST (U/L)": (3.0, 5.0, 20.0),
    "Kreatinin (mg/dL)": (1.5, 3.0, 6.0),
    "Bilirubin (mg/dL)": (1.5, 3.0, 10.0),
}
# Azalma: (ilk derece, derece sınırları). Sınırlar LLN'den aşağı doğru gider.
_AZALMA_SINIRLARI: dict[str, tuple[int, tuple[float, ...]]] = {
    "Hemoglobin (g/dL)": (1, (10.0, 8.0)),
    "Trombosit (10^9/L)": (1, (75.0, 50.0, 25.0)),
    "Nötrofil (10^9/L)": (2, (1.0, 0.5)),
}


@dataclass(frozen=True)
class Yorum:
    etiket: str  # Ekranda görünen kısa değerlendirme
    dikkat: bool  # Normal dışıysa True
    aciklama: str  # Kaynak ve varsayım notu


def _artis_derecesi(deger: float, uln: float, carpanlar: tuple[float, ...]) -> int:
    if deger <= uln:
        return 0
    for derece, carpan in enumerate(carpanlar, start=1):
        if deger <= carpan * uln:
            return derece
    return len(carpanlar) + 1


def _azalma_derecesi(deger: float, lln: float, ilk_derece: int, sinirlar: tuple[float, ...]) -> int:
    if deger >= lln:
        return 0
    derece = ilk_derece
    for sinir in sinirlar:
        if deger >= sinir:
            return derece
        derece += 1
    return derece


def _derece_yorumu(derece: int, yon: str, aciklama: str) -> Yorum:
    if derece == 0:
        return Yorum("Normal", False, aciklama)
    return Yorum(f"Derece {derece} ({yon})", True, aciklama)


def olcum_yorumu(alan: str, deger: float) -> Yorum:
    """Bir EKG ya da kan değerini genel aralık ve CTCAE derecelerine göre yorumlar."""
    if alan == "QTc (ms)":
        derece = 3 if deger >= 501 else 2 if deger >= 481 else 1 if deger >= 450 else 0
        return _derece_yorumu(
            derece,
            "yüksek",
            "CTCAE v5.0 QT uzaması (ortalama QTc). Tek ölçüm bu eşiklere tam uymayabilir.",
        )
    if alan == "Kalp hızı (dk)":
        not_ = "Genel yetişkin aralığı 60–100/dk. CTCAE derecesi semptoma dayanır."
        if deger < 60:
            return Yorum("Düşük (60 altı)", True, not_)
        if deger > 100:
            return Yorum("Yüksek (100 üstü)", True, not_)
        return Yorum("Normal", False, not_)
    if alan in _AZALMA_SINIRLARI:
        ilk, sinirlar = _AZALMA_SINIRLARI[alan]
        lln = LLN_VARSAYILAN[alan]
        derece = _azalma_derecesi(deger, lln, ilk, sinirlar)
        return _derece_yorumu(
            derece,
            "düşük",
            f"CTCAE v5.0 azalma dereceleri. Alt sınır {lln:g} varsayıldı. "
            "Laboratuvarın kendi aralığı esastır.",
        )
    if alan in _ARTIS_CARPANLARI:
        uln = ULN_VARSAYILAN[alan]
        derece = _artis_derecesi(deger, uln, _ARTIS_CARPANLARI[alan])
        return _derece_yorumu(
            derece,
            "yüksek",
            f"CTCAE v5.0 artış dereceleri. Üst sınır {uln:g} varsayıldı. "
            "Laboratuvarın kendi aralığı esastır.",
        )
    return Yorum("Değerlendirilmedi", False, "Bu alan için derece tanımı yok.")
