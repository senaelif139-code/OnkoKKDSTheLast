"""RECIST 1.1 yanıt sınıflandırması (hedef lezyon toplamı üzerinden).

Bu modül yalnızca ölçüm toplamlarından yanıt kategorisi üretir. Hedef lezyon seçimi, ölçüm ve
kategori kararı hekim değerlendirmesi gerektirir. Her sonuç "hekim değerlendirmesi gerekir"
işaretiyle döner.

Kapsam sınırları (bilinçli olarak dışarıda):
- Hedef dışı lezyonlar ve yeni lezyon dışındaki klinik değerlendirme.
- Lenf düğümü kısa eksen kuralı (15 mm eşiği).
- Ölçüm hatası ve lezyon seçimi.
- Tam genel yanıt algoritması (hedef ve hedef dışı birlikte).

Kaynak: Eisenhauer ve ark., Eur J Cancer 2009;45:228–247 (RECIST 1.1). Eşikler C üyesi
tarafından kaynaktan doğrulanacaktır (docs/KURAL_DOGRULAMA.md).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass

PR_AZALMA_ORANI = 0.30  # baz çapa göre en az %30 azalma
PD_ARTIS_ORANI = 0.20  # en küçük toplama göre en az %20 artış
PD_MUTLAK_ARTIS_MM = 5.0  # ve en az 5 mm mutlak artış
DOGRULANMADI_NOTU = "Eşikler taslaktır. C üyesi kaynaktan doğrulayacaktır."


@dataclass(frozen=True)
class YanitSonucu:
    kategori: str  # "CR" | "PR" | "SD" | "PD"
    neden: str
    hekim_degerlendirmesi_gerekir: bool = True

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def hedef_toplam(lezyon_capları_mm: Sequence[float]) -> float:
    """Hedef lezyonların çaplarının toplamı (SOD). Boş ya da negatif değer kabul edilmez."""
    if not lezyon_capları_mm:
        raise ValueError("En az bir hedef lezyon gerekli.")
    if any(c < 0 for c in lezyon_capları_mm):
        raise ValueError("Lezyon çapı negatif olamaz.")
    return float(sum(lezyon_capları_mm))


def yanit_siniflandir(
    baz_mm: float,
    en_kucuk_mm: float,
    mevcut_mm: float,
    yeni_lezyon: bool = False,
) -> YanitSonucu:
    """Tek bir zaman noktasında RECIST 1.1 kategorisi.

    Sıra: yeni lezyon → PD. Toplam sıfır → CR. Nadirden ≥%20 ve ≥5 mm artış → PD.
    Baza göre ≥%30 azalma → PR. Aksi halde SD.
    PD kontrolü PR'dan önce yapılır, çünkü RECIST'e göre ilerleme en küçük toplama göre ölçülür.
    """
    if baz_mm <= 0:
        raise ValueError("Baz toplamı sıfırdan büyük olmalı.")
    if en_kucuk_mm < 0 or mevcut_mm < 0:
        raise ValueError("Toplam negatif olamaz.")
    if en_kucuk_mm > baz_mm:
        raise ValueError("En küçük toplam baz toplamından büyük olamaz.")

    if yeni_lezyon:
        return YanitSonucu("PD", "Yeni lezyon saptandı: RECIST 1.1'e göre ilerleme.")
    if mevcut_mm == 0:
        return YanitSonucu("CR", "Hedef lezyonların tamamı kayboldu (toplam 0 mm).")

    artis = mevcut_mm - en_kucuk_mm
    artis_orani_yeterli = en_kucuk_mm == 0 or artis >= PD_ARTIS_ORANI * en_kucuk_mm
    if artis >= PD_MUTLAK_ARTIS_MM and artis_orani_yeterli:
        if en_kucuk_mm > 0:
            oran_metni = f"%{round(100 * artis / en_kucuk_mm)}"
        else:
            oran_metni = "sıfırdan artış"
        return YanitSonucu(
            "PD",
            f"Toplam {en_kucuk_mm:g} mm'den {mevcut_mm:g} mm'ye çıktı "
            f"(+{artis:g} mm, en küçük toplama göre {oran_metni}).",
        )

    if mevcut_mm <= baz_mm * (1 - PR_AZALMA_ORANI):
        return YanitSonucu(
            "PR",
            f"Toplam baza göre %{round(100 * (1 - mevcut_mm / baz_mm))} azaldı "
            f"({baz_mm:g} mm'den {mevcut_mm:g} mm'ye).",
        )
    return YanitSonucu(
        "SD", f"Ne yeterli azalma ne de ilerleme var ({baz_mm:g} → {mevcut_mm:g} mm)."
    )


def yanit_serisi(
    baz_mm: float,
    takipler: Sequence[tuple[float, bool]],
) -> list[YanitSonucu]:
    """Takip ölçümlerini sırayla sınıflandırır. En küçük toplam her adımda güncellenir.

    takipler: (hedef toplamı mm, yeni lezyon var mı) çiftlerinin sıralı listesi.
    """
    en_kucuk = baz_mm
    sonuclar: list[YanitSonucu] = []
    for mevcut, yeni in takipler:
        sonuclar.append(yanit_siniflandir(baz_mm, en_kucuk, mevcut, yeni))
        en_kucuk = min(en_kucuk, mevcut)
    return sonuclar
