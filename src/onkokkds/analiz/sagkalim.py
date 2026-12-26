"""Sağkalım analizi: Kaplan–Meier, Greenwood güven aralığı, log-rank ve ters KM ile takip süresi.

Takip süresi ameliyat tarihinden gün olarak alınır (KlinikKayit.takip_gunu). Karşılaştırma,
histolojisi adenokarsinom ve EGFR durumu bilinen vakalarla sınırlıdır (temel modelle aynı
evren). Sonuçlar bir ilişki analizidir, nedensellik ya da tedavi etkisi iddiası taşımaz. Tedavi
ve evre kontrol edilmemiştir.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy.stats import CensoredData, logrank

from ..klinik_veri import KlinikKayit

Z_95 = 1.959963984540054
YIL_GUN = 365.25
MIN_RISK_GUVENILIR = 10  # Risk kümesi bu sayının altına düşerse tahmin güvenilir sayılmaz


def kaplan_meier(sure: Sequence[float], olay: Sequence[int]) -> list[dict[str, Any]]:
    """Olay zamanlarında Kaplan–Meier basamakları.

    Her basamakta olay zamanı, risk sayısı, olay sayısı, sağkalım olasılığı ve Greenwood
    toplamı (Σ d / (n (n - d))) döner.
    """
    s_arr = np.asarray(sure, dtype=float)
    o_arr = np.asarray(olay, dtype=int)
    basamaklar: list[dict[str, Any]] = []
    s_deger = 1.0
    gs = 0.0
    for t in sorted({float(x) for x, o in zip(s_arr, o_arr, strict=True) if o == 1}):
        n = int((s_arr >= t).sum())
        d = int(((s_arr == t) & (o_arr == 1)).sum())
        s_deger *= 1.0 - d / n
        if n - d > 0:
            gs += d / (n * (n - d))
        basamaklar.append({"t": t, "n_risk": n, "d": d, "s": s_deger, "gs": gs})
    return basamaklar


def olasilik_ve_aralik(
    sure: Sequence[float], basamaklar: Sequence[dict[str, Any]], t: float
) -> dict[str, Any]:
    """t anında sağkalım olasılığı ve %95 log-log Greenwood güven aralığı.

    n_risk, t anında hâlâ takipte olan hasta sayısıdır. Güvenilirlik eşiğinin altındaysa
    tahmin yine de yazılır ama "guvenilir" alanı False olur.
    """
    s_arr = np.asarray(sure, dtype=float)
    onceki = [b for b in basamaklar if b["t"] <= t]
    if onceki:
        s, gs = onceki[-1]["s"], onceki[-1]["gs"]
    else:
        s, gs = 1.0, 0.0

    if s <= 0.0:
        alt, ust = 0.0, 0.0
    elif s >= 1.0 or gs == 0.0:
        alt, ust = s, s
    else:
        teta = math.log(-math.log(s))
        se_teta = math.sqrt(gs) / abs(math.log(s))
        alt = math.exp(-math.exp(teta + Z_95 * se_teta))
        ust = math.exp(-math.exp(teta - Z_95 * se_teta))

    n_risk = int((s_arr >= t).sum())
    return {
        "s": round(s, 4),
        "alt": round(alt, 4),
        "ust": round(ust, 4),
        "n_risk": n_risk,
        "guvenilir": n_risk >= MIN_RISK_GUVENILIR,
    }


def medyan_sagkalim(basamaklar: Sequence[dict[str, Any]]) -> float | None:
    """Sağkalım olasılığının 0,5'in altına ilk indiği zaman. Hiç inmezse None."""
    for b in basamaklar:
        if b["s"] <= 0.5:
            return b["t"]
    return None


def medyan_takip(sure: Sequence[float], olay: Sequence[int]) -> float | None:
    """Ters Kaplan–Meier: olay ile sansür yer değiştirir. Sonuç medyan takip süresidir."""
    ters = [1 - int(o) for o in olay]
    return medyan_sagkalim(kaplan_meier(sure, ters))


def _sansurlu(sure: Sequence[float], olay: Sequence[int]) -> CensoredData:
    s = np.asarray(sure, dtype=float)
    o = np.asarray(olay, dtype=int)
    return CensoredData(uncensored=s[o == 1].tolist(), right=s[o == 0].tolist())


def logrank_p(
    sure_a: Sequence[float],
    olay_a: Sequence[int],
    sure_b: Sequence[float],
    olay_b: Sequence[int],
) -> float | None:
    """İki grup için iki yönlü log-rank testi p değeri.

    Bir grupta hiç olay yoksa test tanımsızdır ve None döner.
    """
    if sum(olay_a) == 0 or sum(olay_b) == 0:
        return None
    with np.errstate(invalid="ignore", divide="ignore"):
        sonuc = logrank(x=_sansurlu(sure_a, olay_a), y=_sansurlu(sure_b, olay_b))
    p = float(sonuc.pvalue)
    return p if math.isfinite(p) else None


def _grup_ozeti(sure: list[float], olay: list[int]) -> dict[str, Any]:
    basamaklar = kaplan_meier(sure, olay)
    medyan = medyan_sagkalim(basamaklar)
    takip = medyan_takip(sure, olay)
    yillar = {
        f"{yil}_yil": olasilik_ve_aralik(sure, basamaklar, yil * YIL_GUN) for yil in (1, 3, 5)
    }
    return {
        "n": len(sure),
        "olay": int(sum(olay)),
        "medyan_sagkalim_gun": None if medyan is None else round(medyan, 1),
        "medyan_sagkalim_yil": None if medyan is None else round(medyan / YIL_GUN, 2),
        "medyan_takip_gun": None if takip is None else round(takip, 1),
        "medyan_takip_yil": None if takip is None else round(takip / YIL_GUN, 2),
        "sagkalim": yillar,
    }


def sagkalim_analizi(kayitlar: Sequence[KlinikKayit]) -> dict[str, Any]:
    """Adenokarsinomda EGFR pozitif ve negatif grupların sağkalım karşılaştırması."""
    secilen = [
        k
        for k in kayitlar
        if k.histoloji == "adenokarsinom"
        and k.egfr in ("pozitif", "negatif")
        and k.durum in ("olu", "yasiyor")
    ]
    takip_eksik = sum(1 for k in secilen if k.takip_gunu is None)

    gruplar: dict[str, dict[str, list[Any]]] = {
        "EGFR pozitif": {"sure": [], "olay": []},
        "EGFR negatif": {"sure": [], "olay": []},
    }
    for k in secilen:
        if k.takip_gunu is None:
            continue
        ad = "EGFR pozitif" if k.egfr == "pozitif" else "EGFR negatif"
        gruplar[ad]["sure"].append(float(k.takip_gunu))
        gruplar[ad]["olay"].append(1 if k.durum == "olu" else 0)

    ozetler = {ad: _grup_ozeti(v["sure"], v["olay"]) for ad, v in gruplar.items()}
    p = logrank_p(
        gruplar["EGFR pozitif"]["sure"],
        gruplar["EGFR pozitif"]["olay"],
        gruplar["EGFR negatif"]["sure"],
        gruplar["EGFR negatif"]["olay"],
    )
    return {
        "hedef": "Adenokarsinomda EGFR durumuna göre sağkalım",
        "takip_tanimi": (
            "Ameliyat tarihinden itibaren gün. Ölü vakada ölüm süresi, yaşayan vakada son bilinen "
            "yaşam tarihi."
        ),
        "yontem": "Kaplan–Meier, %95 log-log Greenwood güven aralığı, iki yönlü log-rank testi",
        "dislanan_takip_eksik": takip_eksik,
        "gruplar": ozetler,
        "log_rank_p": None if p is None else round(p, 4),
        "not": (
            "Bu bir ilişki analizidir. Evre, tedavi ve yaş bu karşılaştırmada düzeltilmemiştir. "
            "Sağkalım farkı EGFR'nin nedensel etkisi olarak yorumlanmaz. Risk kümesi "
            f"{MIN_RISK_GUVENILIR} kişinin altına düşen zaman noktalarındaki tahminler güvenilir "
            "sayılmaz."
        ),
    }
