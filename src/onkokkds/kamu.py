"""Kamu veri setindeki vakalar: önbellekli yükleme, vaka arama ve öneri üretimi.

Bu vakalar hasta verisi değildir. Kamu veri setinin kimliklerini (ör. R01-003) taşır.
Yalnızca standart kütüphane kullanır, böylece web uygulaması numpy olmadan çalışır.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from .analiz.kural_motoru import OlcumDurumu, Oneri, molekuler_oneriler, yan_etki_degerlendir
from .klinik_veri import KlinikKayit, YuklemeSonucu, yukle_klinik_csv

VAKA_NO_DESENI = re.compile(r"^[A-Za-z0-9-]{1,20}$")
MODEL_ONERISI_YOLU = Path(__file__).parent / "analiz" / "model_onerisi.json"
MODEL_KURAL_ID = "model_egfr"
_onbellek: dict[str, tuple[int, YuklemeSonucu]] = {}


@lru_cache(maxsize=1)
def _model_onerisi_verisi() -> dict[str, Any]:
    """Hasta bazında çapraz doğrulama tahminleri. Eğitim araçlarıyla önceden üretilmiştir."""
    with MODEL_ONERISI_YOLU.open(encoding="utf-8") as dosya:
        return json.load(dosya)


def _sayi_tr(deger: float) -> str:
    return f"{deger:.2f}".replace(".", ",")


def model_onerisi_bul(kayit: KlinikKayit) -> Oneri | None:
    """Vakanın EGFR model önerisini döner.

    Öneri yalnızca vakanın kimliği ve klinik alanları (yaş, cinsiyet, sigara) önceden
    üretilen kayıtla birebir eşleşirse verilir. Eşleşmezse öneri yoktur; böylece eski
    bir dosya yanlış vakaya öneri üretmez.
    """
    veri = _model_onerisi_verisi()
    satir = next((v for v in veri["vakalar"] if v["hasta_no"] == kayit.hasta_no), None)
    if satir is None:
        return None
    if (kayit.yas, kayit.cinsiyet, kayit.sigara) != (
        satir["yas"],
        satir["cinsiyet"],
        satir["sigara"],
    ):
        return None
    tahmin = satir["model_tahmini"]
    gercek = satir["egfr_gercek"]
    return Oneri(
        kural_id=MODEL_KURAL_ID,
        seviye="bilgi",
        baslik="Model önerisi: EGFR durumu (araştırma)",
        metin=(
            f"Klinik temel model bu vakayı EGFR {tahmin} olarak sınıflandırdı. "
            "Model yalnızca yaş, cinsiyet ve sigara durumunu kullanır. "
            f"Bu veri setinde vakanın kayıtlı EGFR sonucu: {gercek}. "
            f"Çapraz doğrulamada duyarlılık {_sayi_tr(veri['duyarlilik'])}, "
            f"özgüllük {_sayi_tr(veri['ozgulluk'])}, "
            f"AUC {_sayi_tr(veri['auc'])}. "
            "Bu bir araştırma çıktısıdır, tanı değildir."
        ),
        kaynak=("Klinik temel model, 5 katlı çapraz doğrulama, eşik 0,5 (model_onerisi.json)"),
        dogrulandi=False,
    )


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
    oneriler = molekuler + yan_oneriler
    model = model_onerisi_bul(kayit)
    if model is not None:
        oneriler.append(model)
    return oneriler, durumlar
