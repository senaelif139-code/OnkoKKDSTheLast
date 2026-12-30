"""Hekim için histoloji ve moleküler bulgu girişi ve kural eşleşmesi.

Bu modül tanı koymaz ve tedavi seçmez. Girilen bulguları kural kütüphanesiyle eşleştirir.
Kurallar taslaktır. Kaynak doğrulaması biyoloji ekibinde beklenir. Yalnızca hekim sayfasında
gösterilir. Hasta paneline gönderilmez.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from .analiz.kural_motoru import molekuler_oneriler


class MolekulerHatasi(ValueError):
    """Kullanıcıya gösterilebilecek Türkçe doğrulama hatası."""


# Ekranda görünen alan adı -> kural kütüphanesindeki alan adı.
ALAN_KURAL_ADI: dict[str, str] = {
    "Histoloji": "histoloji",
    "EGFR": "egfr",
    "ALK": "alk",
    "KRAS": "kras",
}

_SONUC: dict[str, str] = {
    "pozitif": "pozitif",
    "negatif": "negatif",
    "test edilmedi": "test_edilmedi",
    "bilinmiyor": "bilinmiyor",
}

# Alan -> ekranda seçilebilen sonuç -> kural kütüphanesindeki değer.
ALAN_SECENEKLERI: dict[str, dict[str, str]] = {
    "Histoloji": {
        "adenokarsinom": "adenokarsinom",
        "skuamöz": "skuamoz",
        "diğer": "diger",
        "bilinmiyor": "bilinmiyor",
    },
    "EGFR": _SONUC,
    "ALK": _SONUC,
    "KRAS": _SONUC,
}

# Form için tüm sonuçlar (tekrarsız, sırayla).
TUM_SONUCLAR: list[str] = list(
    dict.fromkeys(s for seçenek in ALAN_SECENEKLERI.values() for s in seçenek)
)

SEVIYE_ADI: dict[str, str] = {
    "bilgi": "Bilgi",
    "dikkat": "Dikkat",
    "uyari": "Uyarı",
    "oneri": "Öneri",
}


def bulgu_dogrula(alan: str, sonuc: str) -> str:
    """Formdan gelen alan ve sonucu kontrol eder. Geçerliyse kural değerini döner."""
    secenekler = ALAN_SECENEKLERI.get(alan)
    if secenekler is None:
        raise MolekulerHatasi("Seçilen alan listede yok.")
    kural_degeri = secenekler.get(sonuc)
    if kural_degeri is None:
        raise MolekulerHatasi(f"{alan} için seçilen sonuç bu alana uygun değil.")
    return kural_degeri


def kural_degeri(alan: str, sonuc: str) -> str | None:
    """Kayıtlı (alan, sonuç) çiftinin kural değerini döner. Bilinmiyorsa None."""
    return ALAN_SECENEKLERI.get(alan, {}).get(sonuc)


def degerlendir(bulgular: dict[str, str]) -> list[dict[str, Any]]:
    """Kural değerlerinden eşleşen önerileri çıkarır.

    bulgular: kural alan adı -> kural değeri, ör. {"histoloji": "adenokarsinom", "egfr": "pozitif"}.
    Girilmeyen alanlar kural motorunda "eksik" sayılır.
    """
    kayit = SimpleNamespace(
        histoloji=bulgular.get("histoloji"),
        egfr=bulgular.get("egfr"),
        alk=bulgular.get("alk"),
        kras=bulgular.get("kras"),
    )
    return [
        {
            "kural_id": oneri.kural_id,
            "seviye_adi": SEVIYE_ADI.get(oneri.seviye, oneri.seviye),
            "baslik": oneri.baslik,
            "metin": oneri.metin,
            "kaynak": oneri.kaynak,
            "dogrulandi": oneri.dogrulandi,
            "ilac_sinifi": oneri.ilac_sinifi,
        }
        for oneri in molekuler_oneriler(kayit)  # type: ignore[arg-type]
    ]
