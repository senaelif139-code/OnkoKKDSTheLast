"""Kural motoru: moleküler öneriler ve yan etki uyarıları.

Bu modül yalnızca öneri üretir. Tedavi kararı vermez ve doz uygulamaz.
Her öneri "hekim değerlendirmesi gerekir" işaretiyle döner. Yalnızca standart kütüphane kullanır.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

from ..klinik_veri import KlinikKayit

BASE_DIR = Path(__file__).parent
Seviye = Literal["bilgi", "dikkat", "uyari", "oneri"]


@dataclass(frozen=True)
class Oneri:
    kural_id: str
    seviye: Seviye
    baslik: str
    metin: str
    kaynak: str
    dogrulandi: bool
    hekim_degerlendirmesi_gerekir: bool = True
    doz: dict[str, Any] | None = None
    ilac_sinifi: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class OlcumDurumu:
    olcum_id: str
    durum: Literal["degerlendirildi", "olculmedi"]
    neden: str
    tetiklendi: bool = False


@cache
def kurallari_yukle() -> dict[str, Any]:
    return json.loads((BASE_DIR / "kurallar.json").read_text(encoding="utf-8"))


@cache
def yan_etki_esiklerini_yukle() -> dict[str, Any]:
    return json.loads((BASE_DIR / "yan_etki_esikleri.json").read_text(encoding="utf-8"))


# --- Moleküler kurallar -------------------------------------------------------


def _alan_degeri(kayit: KlinikKayit, alan: str) -> str:
    deger = getattr(kayit, alan)
    return "eksik" if deger is None else str(deger)


def _kosul_uyuyor(kayit: KlinikKayit, kosul: dict[str, list[str]]) -> bool:
    return all(_alan_degeri(kayit, alan) in izinli for alan, izinli in kosul.items())


def molekuler_oneriler(kayit: KlinikKayit, kurallar: dict[str, Any] | None = None) -> list[Oneri]:
    """Bir vaka için eşleşen moleküler kuralları döndürür."""
    kural_seti = kurallar if kurallar is not None else kurallari_yukle()
    sonuc: list[Oneri] = []
    for kural in kural_seti["kurallar"]:
        if _kosul_uyuyor(kayit, kural["kosul"]):
            sonuc.append(
                Oneri(
                    kural_id=kural["id"],
                    seviye=kural["seviye"],
                    baslik=kural["baslik"],
                    metin=kural["metin"],
                    kaynak=kural["kaynak"],
                    dogrulandi=bool(kural["dogrulandi"]),
                    ilac_sinifi=kural.get("ilac_sinifi"),
                )
            )
    return sonuc


# --- Yan etki ölçümleri -------------------------------------------------------


def _karsilastir(deger: float, operator: str, esik: float) -> bool:
    if operator == ">":
        return deger > esik
    if operator == ">=":
        return deger >= esik
    raise ValueError(f"Bilinmeyen karşılaştırma: {operator!r}")


def yan_etki_degerlendir(
    olcumler: dict[str, float | None],
    esikler: dict[str, Any] | None = None,
) -> tuple[list[Oneri], list[OlcumDurumu]]:
    """Ölçüm değerlerini eşiklerle karşılaştırır.

    Ölçüm yoksa o kural 'olculmedi' olarak raporlanır ve öneri üretilmez.
    Eşik aşılırsa uyarı ve (tanımlıysa) doz azaltma önerisi döner.
    """
    tanim = esikler if esikler is not None else yan_etki_esiklerini_yukle()
    oneriler: list[Oneri] = []
    durumlar: list[OlcumDurumu] = []

    for olcum in tanim["olcumler"]:
        ham = olcumler.get(olcum["alan"])
        if ham is None:
            durumlar.append(
                OlcumDurumu(
                    olcum_id=olcum["id"],
                    durum="olculmedi",
                    neden=f"{olcum['aciklama']} ölçümü bu vakada yok, değerlendirilemedi.",
                )
            )
            continue

        tetiklendi = _karsilastir(float(ham), olcum["karsilastirma"], float(olcum["esik"]))
        durumlar.append(
            OlcumDurumu(
                olcum_id=olcum["id"],
                durum="degerlendirildi",
                neden=(
                    f"{olcum['aciklama']}: {ham} {olcum['birim']} "
                    f"(eşik {olcum['karsilastirma']} {olcum['esik']} {olcum['birim']}"
                    f"{', taslak' if not olcum['dogrulandi'] else ''})"
                ),
                tetiklendi=tetiklendi,
            )
        )
        if not tetiklendi:
            continue

        oneriler.append(
            Oneri(
                kural_id=f"YAN-{olcum['id']}-01",
                seviye="uyari",
                baslik=f"{olcum['aciklama']} eşiği aşıldı",
                metin=(
                    f"{olcum['aciklama']} ölçümü ({ham} {olcum['birim']}) taslak eşiği aşıyor. "
                    "Hekimin değerlendirmesi gerekir."
                ),
                kaynak=olcum["kaynak"],
                dogrulandi=bool(olcum["dogrulandi"]),
            )
        )
        doz = olcum.get("doz_onerisi")
        if doz:
            oneriler.append(
                Oneri(
                    kural_id=f"DOZ-{olcum['id']}-01",
                    seviye="oneri",
                    baslik="Doz azaltma önerisi (yalnızca öneri)",
                    metin=(
                        f"Mevcut doz {doz['mevcut_mg']} mg, önerilen basamak "
                        f"{doz['onerilen_mg']} mg. {doz['aciklama']} "
                        "Bu öneriyi yalnızca hekim kontrol etmelidir."
                    ),
                    kaynak=olcum["kaynak"],
                    dogrulandi=bool(olcum["dogrulandi"]),
                    doz={"mevcut_mg": doz["mevcut_mg"], "onerilen_mg": doz["onerilen_mg"]},
                )
            )

    return oneriler, durumlar
