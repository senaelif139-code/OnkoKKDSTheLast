"""Klinik etiket dosyası için yükleyici ve doğrulayıcı (Bölüm 1).

Bu modül yalnızca kamu veri setlerinin klinik CSV dosyası için tasarlanmıştır.
Gerçek hasta verisi bu modüle yüklenmez (bkz. docs/KARARLAR.md).

NSCLC-Radiogenomics klinik dosyasında iki biçim sorunu var ve burada düzeltilir:
- Başlık satırı tek bir dış tırnak içinde gelir ve iç tırnaklar çiftlenmiştir.
- Bazı sütun adlarının sonunda boşluk vardır ("Histology ").

Yalnızca standart kütüphane kullanılır. Sayısal analiz Bölüm 3'te eklenecek.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

# Bu sütunlar yoksa dosya reddedilir.
GEREKLI_SUTUNLAR = (
    "Case ID",
    "Patient affiliation",
    "Age at Histological Diagnosis",
    "Gender",
    "Histology",
    "EGFR mutation status",
    "KRAS mutation status",
    "ALK translocation status",
    "Survival Status",
    "CT Date",
)

# Bu değerler "veri yok" anlamına gelir. Mutasyon alanları ayrıca işlenir.
EKSIK_JETONLAR = frozenset(
    {"", "n/a", "na", "not collected", "not assessed", "not recorded in database", "unknown"}
)

HISTOLOJI = {
    "adenocarcinoma": "adenokarsinom",
    "squamous cell carcinoma": "skuamoz",
    "nsclc nos (not otherwise specified)": "nos",
}
SAGKALIM = {"alive": "yasiyor", "dead": "olu"}
EVET_HAYIR = {"yes": True, "no": False}
MUTASYON_KODLARI = {"mutant": "pozitif", "translocated": "pozitif", "wildtype": "negatif"}


@dataclass(frozen=True)
class Sorun:
    seviye: Literal["hata", "uyari"]
    satir: int
    alan: str
    mesaj: str


@dataclass(frozen=True)
class KlinikKayit:
    hasta_no: str
    merkez: str | None
    yas: int | None
    cinsiyet: str | None
    sigara: str | None
    kilo_lb: float | None
    histoloji: str | None
    egfr: str | None
    kras: str | None
    alk: str | None
    t_evre: str | None
    n_evre: str | None
    m_evre: str | None
    nuks: bool | None
    durum: str | None  # "yasiyor" | "olu" | None
    olum_gunu: int | None
    ct_tarihi: date | None
    # Ameliyat tarihinden itibaren takip süresi (gün). Ölü hastada "Time to Death (days)",
    # yaşayanda "Date of Last Known Alive" eksi ameliyat tarihi. Ameliyat tarihi CT tarihine
    # "Days between CT and surgery" eklenerek bulunur. Ölü vakalarda bu kaynakla tutarlılık
    # doğrulanmıştır (63 vakanın 47'si tam eşleşiyor, fark medyanı 0 gün).
    takip_gunu: int | None = None


@dataclass(frozen=True)
class YuklemeSonucu:
    kayitlar: tuple[KlinikKayit, ...]
    sorunlar: tuple[Sorun, ...]
    satir_sayisi: int


# --- Alan çözücüleri: değer yoksa None, biçim bozuksa ValueError ------------


def _bos(ham: str) -> bool:
    return ham.strip().lower() in EKSIK_JETONLAR


def _metin(ham: str) -> str | None:
    return None if _bos(ham) else ham.strip()


def _tam_sayi(ham: str, en_kucuk: int, en_buyuk: int) -> int | None:
    if _bos(ham):
        return None
    try:
        deger = int(ham.strip())
    except ValueError as exc:
        raise ValueError(f"Tam sayı bekleniyordu, gelen: {ham!r}") from exc
    if not en_kucuk <= deger <= en_buyuk:
        raise ValueError(f"Beklenen aralığın dışında: {deger}")
    return deger


def _ondalik(ham: str) -> float | None:
    if _bos(ham):
        return None
    try:
        return float(ham.strip())
    except ValueError as exc:
        raise ValueError(f"Sayı bekleniyordu, gelen: {ham!r}") from exc


def _tarih(ham: str) -> date | None:
    if _bos(ham):
        return None
    try:
        return datetime.strptime(ham.strip(), "%m/%d/%Y").date()
    except ValueError as exc:
        raise ValueError(f"Tarih okunamadı (ay/gün/yıl bekleniyor): {ham!r}") from exc


def _sozluk(ham: str, harita: dict[str, object], ad: str) -> object | None:
    if _bos(ham):
        return None
    anahtar = ham.strip().lower()
    if anahtar not in harita:
        raise ValueError(f"Bilinmeyen {ad} değeri: {ham!r}")
    return harita[anahtar]


def _mutasyon(ham: str) -> str | None:
    anahtar = ham.strip().lower()
    if anahtar in {"", "n/a", "na"}:
        return None
    if anahtar == "not collected":
        return "test_edilmedi"
    if anahtar == "unknown":
        return "bilinmiyor"
    if anahtar in MUTASYON_KODLARI:
        return MUTASYON_KODLARI[anahtar]
    raise ValueError(f"Bilinmeyen mutasyon değeri: {ham!r}")


# --- Dosya okuma ------------------------------------------------------------


def _dis_tirnagi_ac(satir: str) -> str:
    """Tüm satırı dış tırnağa alınmış satırların tırnağını açar.

    Kaynak dosyada hem başlık hem bazı veri satırları bu biçimde gelir. Normal satırlar
    (40 alan) olduğu gibi kalır. Tek alana denk gelen ve iki yanı tırnaklı satırlar açılır.
    """
    if len(next(csv.reader([satir]))) == 1 and satir.startswith('"') and satir.endswith('"'):
        return satir[1:-1].replace('""', '"')
    return satir


def _satirlari_oku(metin: str) -> list[list[str]]:
    satirlar = [_dis_tirnagi_ac(s) for s in metin.splitlines()]
    return list(csv.reader(io.StringIO("\n".join(satirlar))))


def _takip_gunu(
    durum: str | None,
    olum_gunu: int | None,
    ct_tarihi: date | None,
    son_canli: date | None,
    ameliyat_gun: int | None,
) -> int | None:
    """Ameliyat tarihinden takip süresi. Ameliyat tarihi = CT tarihi + ameliyata kadar gün."""
    if durum == "olu":
        return olum_gunu
    if durum == "yasiyor" and son_canli is not None and ct_tarihi and ameliyat_gun is not None:
        ameliyat = ct_tarihi + timedelta(days=ameliyat_gun)
        fark = (son_canli - ameliyat).days
        return fark if fark >= 0 else None
    return None


def _satiri_coz(
    satir: list[str],
    sut: dict[str, int],
    satir_no: int,
    sorunlar: list[Sorun],
) -> KlinikKayit:
    def al(
        alan: str,
        cozucu: Callable[[str], Any],
        seviye: Literal["hata", "uyari"] = "uyari",
    ) -> Any:
        if alan not in sut:
            return None  # İsteğe bağlı sütun dosyada yoksa atlanır.
        try:
            return cozucu(satir[sut[alan]])
        except ValueError as exc:
            sorunlar.append(Sorun(seviye, satir_no, alan, str(exc)))
            return None

    durum = al("Survival Status", lambda h: _sozluk(h, SAGKALIM, "sağkalım durumu"), "hata")
    olum_gunu = al("Time to Death (days)", lambda h: _tam_sayi(h, 0, 100000))
    ct_tarihi = al("CT Date", _tarih)
    son_canli = al("Date of Last Known Alive", _tarih)
    ameliyat_gun = al("Days between CT and surgery", lambda h: _tam_sayi(h, -3650, 3650))
    takip_gunu = _takip_gunu(durum, olum_gunu, ct_tarihi, son_canli, ameliyat_gun)

    return KlinikKayit(
        hasta_no=satir[sut["Case ID"]].strip(),
        merkez=al("Patient affiliation", _metin),
        yas=al("Age at Histological Diagnosis", lambda h: _tam_sayi(h, 0, 120)),
        cinsiyet=al("Gender", _metin),
        sigara=al("Smoking status", _metin),
        kilo_lb=al("Weight (lbs)", _ondalik),
        histoloji=al("Histology", lambda h: _sozluk(h, HISTOLOJI, "histoloji"), "hata"),
        egfr=al("EGFR mutation status", _mutasyon),
        kras=al("KRAS mutation status", _mutasyon),
        alk=al("ALK translocation status", _mutasyon),
        t_evre=al("Pathological T stage", _metin),
        n_evre=al("Pathological N stage", _metin),
        m_evre=al("Pathological M stage", _metin),
        nuks=al("Recurrence", lambda h: _sozluk(h, EVET_HAYIR, "nüks")),
        durum=durum,
        olum_gunu=olum_gunu,
        ct_tarihi=ct_tarihi,
        takip_gunu=takip_gunu,
    )


def yukle_klinik_metin(metin: str) -> YuklemeSonucu:
    """CSV metnini okur. Zorunlu sütun yoksa ValueError fırlatır."""
    tablo = _satirlari_oku(metin)
    if not tablo:
        raise ValueError("Dosya boş.")

    basliklar = [h.strip() for h in tablo[0]]
    eksik = [s for s in GEREKLI_SUTUNLAR if s not in basliklar]
    if eksik:
        raise ValueError("Zorunlu sütunlar eksik: " + ", ".join(eksik))
    sut = {ad: i for i, ad in enumerate(basliklar)}

    kayitlar: list[KlinikKayit] = []
    sorunlar: list[Sorun] = []
    gorulen: set[str] = set()
    satir_sayisi = 0

    for satir_no, satir in enumerate(tablo[1:], start=2):  # Başlık 1. satırdır.
        if not any(h.strip() for h in satir):
            continue
        satir_sayisi += 1
        if len(satir) != len(basliklar):
            sorunlar.append(
                Sorun(
                    "hata", satir_no, "-", f"{len(satir)} sütun var, {len(basliklar)} bekleniyordu"
                )
            )
            continue
        hasta_no = satir[sut["Case ID"]].strip()
        if not hasta_no:
            sorunlar.append(Sorun("hata", satir_no, "Case ID", "Hasta kimliği boş"))
            continue
        if hasta_no in gorulen:
            sorunlar.append(Sorun("hata", satir_no, "Case ID", f"Yinelenen kimlik: {hasta_no}"))
            continue
        gorulen.add(hasta_no)
        kayitlar.append(_satiri_coz(satir, sut, satir_no, sorunlar))

    return YuklemeSonucu(
        kayitlar=tuple(kayitlar),
        sorunlar=tuple(sorunlar),
        satir_sayisi=satir_sayisi,
    )


def yukle_klinik_csv(yol: Path | str) -> YuklemeSonucu:
    return yukle_klinik_metin(Path(yol).read_text(encoding="utf-8-sig"))


# --- Özet -------------------------------------------------------------------

_ORAN_ALANLARI = (
    "merkez",
    "yas",
    "cinsiyet",
    "sigara",
    "kilo_lb",
    "histoloji",
    "egfr",
    "kras",
    "alk",
    "t_evre",
    "n_evre",
    "m_evre",
    "nuks",
    "durum",
    "olum_gunu",
    "ct_tarihi",
)


def _say(degerler: list[object]) -> dict[str, int]:
    return dict(Counter("eksik" if d is None else str(d) for d in degerler))


def ozet(sonuc: YuklemeSonucu) -> dict[str, object]:
    kayitlar = sonuc.kayitlar
    n = len(kayitlar)
    eksik_oran = {
        alan: (round(sum(1 for k in kayitlar if getattr(k, alan) is None) / n, 3) if n else None)
        for alan in _ORAN_ALANLARI
    }
    hata = sum(1 for s in sonuc.sorunlar if s.seviye == "hata")
    return {
        "satir_sayisi": sonuc.satir_sayisi,
        "kayit_sayisi": n,
        "merkez": _say([k.merkez for k in kayitlar]),
        "histoloji": _say([k.histoloji for k in kayitlar]),
        "egfr": _say([k.egfr for k in kayitlar]),
        "kras": _say([k.kras for k in kayitlar]),
        "alk": _say([k.alk for k in kayitlar]),
        "durum": _say([k.durum for k in kayitlar]),
        "eksik_oran": eksik_oran,
        "sorun_sayisi": {
            "hata": hata,
            "uyari": len(sonuc.sorunlar) - hata,
        },
        "ilk_sorunlar": [asdict(s) for s in sonuc.sorunlar[:50]],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Klinik CSV dosyasını yükler ve doğrular.")
    parser.add_argument("csv", type=Path, help="NSCLC-Radiogenomics klinik CSV dosyası")
    parser.add_argument("--rapor", type=Path, help="Özet JSON dosyasının yazılacağı yol")
    args = parser.parse_args(argv)

    sonuc = yukle_klinik_csv(args.csv)
    veri = ozet(sonuc)
    print(f"Satır: {veri['satir_sayisi']} · Kayıt: {veri['kayit_sayisi']}")
    print(f"Hata: {veri['sorun_sayisi']['hata']} · Uyarı: {veri['sorun_sayisi']['uyari']}")
    print(f"Histoloji: {veri['histoloji']}")
    print(f"EGFR: {veri['egfr']}")
    if args.rapor:
        args.rapor.parent.mkdir(parents=True, exist_ok=True)
        args.rapor.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Rapor yazıldı: {args.rapor}")
    return 1 if veri["sorun_sayisi"]["hata"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
