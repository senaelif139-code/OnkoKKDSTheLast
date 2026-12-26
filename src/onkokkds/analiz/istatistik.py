"""EGFR gruplarının karşılaştırması ve delta analizi.

Karşılaştırma yalnızca adenokarsinom alt grubunda yapılır (skuamözde EGFR pozitifliği nadirdir).
Çoklu karşılaştırma için Holm düzeltmesi uygulanır. Delta analizi takip ölçümü yoksa
"kapsam dışı" döndürür.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy import stats

from ..klinik_veri import KlinikKayit

SUREKLI_ALANLAR = {"yas": "Yaş (yıl)", "kilo_lb": "Kilo (lb)"}
KATEGORIK_ALANLAR = {"cinsiyet": "Cinsiyet", "sigara": "Sigara durumu"}


def holm_duzeltmesi(p_degerleri: Sequence[float]) -> list[float]:
    """Holm-Bonferroni düzeltilmiş p değerleri (girdi sırasıyla aynı sırada döner)."""
    m = len(p_degerleri)
    sirali = sorted(range(m), key=lambda i: p_degerleri[i])
    duzeltilmis = [0.0] * m
    enbuyuk = 0.0
    for sira, i in enumerate(sirali):
        deger = min(1.0, (m - sira) * p_degerleri[i])
        enbuyuk = max(enbuyuk, deger)
        duzeltilmis[i] = enbuyuk
    return duzeltilmis


def _grup_ayir(kayitlar: Sequence[KlinikKayit]) -> tuple[list[KlinikKayit], list[KlinikKayit]]:
    adeno = [k for k in kayitlar if k.histoloji == "adenokarsinom"]
    pozitif = [k for k in adeno if k.egfr == "pozitif"]
    negatif = [k for k in adeno if k.egfr == "negatif"]
    return pozitif, negatif


def _ozet_sayi(degerler: list[float]) -> dict[str, float]:
    arr = np.asarray(degerler, dtype=float)
    return {
        "n": int(arr.size),
        "medyan": round(float(np.median(arr)), 2),
        "q1": round(float(np.percentile(arr, 25)), 2),
        "q3": round(float(np.percentile(arr, 75)), 2),
    }


def egfr_gruplari(kayitlar: Sequence[KlinikKayit]) -> dict[str, Any]:
    """EGFR pozitif ve negatif adenokarsinom vakalarını karşılaştırır."""
    pozitif, negatif = _grup_ayir(kayitlar)
    if not pozitif or not negatif:
        raise ValueError("Karşılaştırma için her iki grupta da vaka gerekir.")

    testler: list[dict[str, Any]] = []

    for alan, etiket in SUREKLI_ALANLAR.items():
        a = [float(getattr(k, alan)) for k in pozitif if getattr(k, alan) is not None]
        b = [float(getattr(k, alan)) for k in negatif if getattr(k, alan) is not None]
        if not a or not b:
            continue
        _, p = stats.mannwhitneyu(a, b, alternative="two-sided")
        testler.append(
            {
                "alan": etiket,
                "yontem": "Mann-Whitney U",
                "pozitif": _ozet_sayi(a),
                "negatif": _ozet_sayi(b),
                "p": float(p),
            }
        )

    for alan, etiket in KATEGORIK_ALANLAR.items():
        kategoriler = sorted(
            {getattr(k, alan) for k in pozitif + negatif if getattr(k, alan) is not None}
        )
        tablo = np.array(
            [
                [sum(1 for k in grup if getattr(k, alan) == kat) for kat in kategoriler]
                for grup in (pozitif, negatif)
            ]
        )
        if tablo.shape == (2, 2):
            _, p = stats.fisher_exact(tablo)
            yontem = "Fisher kesin testi"
        else:
            _, p, _, beklenen = stats.chi2_contingency(tablo)
            yontem = "Ki-kare"
            if (beklenen < 5).any():
                yontem += " (beklenen hücre sayısı < 5, yorum dikkatli yapılmalı)"
        testler.append(
            {
                "alan": etiket,
                "yontem": yontem,
                "kategoriler": kategoriler,
                "pozitif_dagilim": tablo[0].tolist(),
                "negatif_dagilim": tablo[1].tolist(),
                "p": float(p),
            }
        )

    duzeltilmis = holm_duzeltmesi([t["p"] for t in testler])
    for test, p_adj in zip(testler, duzeltilmis, strict=True):
        test["p"] = round(test["p"], 6)
        test["p_holm"] = round(p_adj, 6)

    return {
        "karsilastirma": "EGFR pozitif ve negatif, yalnızca adenokarsinom",
        "pozitif_n": len(pozitif),
        "negatif_n": len(negatif),
        "duzeltme": "Holm",
        "testler": testler,
    }


def delta_analizi(olcum_ciftleri: Sequence[tuple[float, float]] | None) -> dict[str, Any]:
    """Başlangıç ve takip ölçümü çiftlerinden ortalama göreli değişim.

    Çift yoksa ya da iki çiftten azsa analiz 'kapsam dışı' olarak işaretlenir.
    """
    if not olcum_ciftleri or len(olcum_ciftleri) < 2:
        return {
            "durum": "kapsam_disi",
            "neden": "Takip ölçümü (başlangıç ve takip tümör çapı) bu veri setinde yok.",
        }
    bazlar = np.asarray([c[0] for c in olcum_ciftleri], dtype=float)
    takip = np.asarray([c[1] for c in olcum_ciftleri], dtype=float)
    if (bazlar <= 0).any():
        raise ValueError("Başlangıç ölçümü sıfırdan büyük olmalı.")
    degisim = (takip - bazlar) / bazlar * 100.0
    return {
        "durum": "hesaplandi",
        "n": int(len(olcum_ciftleri)),
        "ortalama_degisim_yuzde": round(float(degisim.mean()), 2),
        "medyan_degisim_yuzde": round(float(np.median(degisim)), 2),
    }
