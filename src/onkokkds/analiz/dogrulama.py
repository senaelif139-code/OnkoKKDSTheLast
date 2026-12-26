"""Doğrulama: AUC, bootstrap güven aralığı, eşik metrikleri ve klinik temel model.

Tüm rastgele işlemler sabit tohumla (varsayılan 42) yapılır. Aynı girdi aynı çıktıyı üretir.
Klinik temel model yalnızca karşılaştırma içindir. Radyomik model eklendiğinde aynı protokolle
karşılaştırılacaktır. Sonuçlar dış doğrulama olmadan klinik performans iddiası taşımaz.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, permutation_test_score
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler

from ..klinik_veri import KlinikKayit

SEED = 42
BOOTSTRAP_SAYISI = 1000


def auc_guven_araligi(
    y: Sequence[int],
    skor: Sequence[float],
    tohum: int = SEED,
    yeniden_ornekleme: int = BOOTSTRAP_SAYISI,
    alfa: float = 0.05,
) -> tuple[float, float, float]:
    """AUC ve hasta düzeyinde bootstrap yüzdelik güven aralığı döndürür."""
    y_arr = np.asarray(y, dtype=int)
    s_arr = np.asarray(skor, dtype=float)
    auc = float(roc_auc_score(y_arr, s_arr))

    rng = np.random.default_rng(tohum)
    n = len(y_arr)
    degerler: list[float] = []
    for _ in range(yeniden_ornekleme):
        idx = rng.integers(0, n, size=n)
        yb = y_arr[idx]
        if yb.min() == yb.max():
            continue  # Tek sınıflı örneklemde AUC tanımsız
        degerler.append(float(roc_auc_score(yb, s_arr[idx])))
    if not degerler:
        raise ValueError("Bootstrap için yeterli sınıf çeşitliliği yok.")
    alt, ust = np.quantile(degerler, [alfa / 2, 1 - alfa / 2])
    return auc, float(alt), float(ust)


def esik_metrikleri(y: Sequence[int], skor: Sequence[float], esik: float = 0.5) -> dict[str, Any]:
    """Verilen eşikte karışıklık matrisi ve türetilmiş metrikler."""
    y_arr = np.asarray(y, dtype=int)
    tahmin = (np.asarray(skor, dtype=float) >= esik).astype(int)
    tp = int(((tahmin == 1) & (y_arr == 1)).sum())
    fp = int(((tahmin == 1) & (y_arr == 0)).sum())
    tn = int(((tahmin == 0) & (y_arr == 0)).sum())
    fn = int(((tahmin == 0) & (y_arr == 1)).sum())

    def oran(pay: int, payda: int) -> float | None:
        return round(pay / payda, 4) if payda else None

    return {
        "esik": esik,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "duyarlilik": oran(tp, tp + fn),
        "ozgulluk": oran(tn, tn + fp),
        "pozitif_ongorucu_deger": oran(tp, tp + fp),
        "negatif_ongorucu_deger": oran(tn, tn + fn),
    }


def brier_skoru(y: Sequence[int], skor: Sequence[float]) -> float:
    """Olasılık tahminlerinin ortalama karesel hatası. Düşük değer daha iyidir."""
    y_arr = np.asarray(y, dtype=float)
    s_arr = np.asarray(skor, dtype=float)
    return round(float(np.mean((s_arr - y_arr) ** 2)), 4)


def kalibrasyon_tablosu(
    y: Sequence[int], skor: Sequence[float], kutu: int = 5
) -> list[dict[str, Any]]:
    """Tahminleri sıralayıp eşit büyüklükte gruplara böler.

    Her grupta ortalama tahmin ile gözlenen pozitif oranı karşılaştırılır.
    Mükemmel kalibrasyonda iki değer birbirine yakındır.
    """
    y_arr = np.asarray(y, dtype=float)
    s_arr = np.asarray(skor, dtype=float)
    sira = np.argsort(s_arr, kind="stable")
    gruplar: list[dict[str, Any]] = []
    for idx in np.array_split(sira, kutu):
        if len(idx) == 0:
            continue
        gruplar.append(
            {
                "n": int(len(idx)),
                "ortalama_tahmin": round(float(s_arr[idx].mean()), 4),
                "gozlenen_oran": round(float(y_arr[idx].mean()), 4),
            }
        )
    return gruplar


def karar_egrisi(
    y: Sequence[int],
    skor: Sequence[float],
    esikler: Sequence[float] = (0.1, 0.2, 0.3, 0.4, 0.5),
) -> list[dict[str, Any]]:
    """Her olasılık eşiğinde net fayda: model, herkesi tedavi et ve hiç kimseyi tedavi etme.

    Net fayda = TP/N - FP/N * (pt / (1 - pt)). Model, "herkes pozitif" ve "hiç kimse
    pozitif değil" stratejilerinden bu eşiklerde daha iyi değilse klinik fayda yoktur.
    """
    y_arr = np.asarray(y, dtype=int)
    s_arr = np.asarray(skor, dtype=float)
    n = len(y_arr)
    pay = float(y_arr.mean())
    sonuc: list[dict[str, Any]] = []
    for pt in esikler:
        w = pt / (1 - pt)
        tahmin = s_arr >= pt
        tp = int((tahmin & (y_arr == 1)).sum())
        fp = int((tahmin & (y_arr == 0)).sum())
        sonuc.append(
            {
                "esik": round(float(pt), 4),
                "model": round(tp / n - fp / n * w, 4),
                "hepsini_tedavi_et": round(pay - (1 - pay) * w, 4),
                "hicbirini_tedavi_etme": 0.0,
            }
        )
    return sonuc


# --- Klinik temel model -------------------------------------------------------

KLINIK_OZELLIKLER = ("yas", "kadin", "sigara_eski", "sigara_guncel")
PERMUTASYON_SAYISI = 200


def _ozellik_vektoru(kayit: KlinikKayit) -> list[float]:
    return [
        float(kayit.yas),
        1.0 if kayit.cinsiyet == "Female" else 0.0,
        1.0 if kayit.sigara == "Former" else 0.0,
        1.0 if kayit.sigara == "Current" else 0.0,
    ]


def temel_vakalar(kayitlar: Sequence[KlinikKayit]) -> list[KlinikKayit]:
    """Adenokarsinom ve EGFR durumu bilinen, klinik alanları tam vakalar."""
    return [
        k
        for k in kayitlar
        if k.histoloji == "adenokarsinom"
        and k.egfr in ("pozitif", "negatif")
        and k.yas is not None
        and k.cinsiyet is not None
        and k.sigara is not None
    ]


def temel_model_kur(tohum: int = SEED, sinif_agirligi: str | None = "balanced") -> Pipeline:
    """Protokoldeki temel model. Birincil analiz sinif_agirligi='balanced' ile çalışır."""
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(class_weight=sinif_agirligi, max_iter=1000, random_state=tohum),
    )


def egfr_temel_model_verisi(kayitlar: Sequence[KlinikKayit]) -> tuple[np.ndarray, np.ndarray]:
    """Adenokarsinom, EGFR durumu bilinen ve klinik alanları eksiksiz vakaları seçer."""
    vakalar = temel_vakalar(kayitlar)
    if not vakalar:
        raise ValueError("Temel model için yeterli vaka yok.")
    X = np.asarray([_ozellik_vektoru(k) for k in vakalar], dtype=float)
    y = np.asarray([1 if k.egfr == "pozitif" else 0 for k in vakalar], dtype=int)
    return X, y


def klinik_temel_model(
    kayitlar: Sequence[KlinikKayit],
    tohum: int = SEED,
    permutasyon_sayisi: int = PERMUTASYON_SAYISI,
) -> dict[str, Any]:
    """Adenokarsinomda EGFR pozitifliğini klinik değişkenlerle tahmin eden basit model.

    Değerlendirme 5 katlı tabakalı çapraz doğrulamayla yapılır. AUC ve güven aralığı,
    dışarıda bırakılmış (out-of-fold) tahminler üzerinden hesaplanır. Ek olarak Brier skoru,
    kalibrasyon tablosu, karar eğrisi ve etiketleri karıştırarak yapılan permütasyon testi
    raporlanır.
    """
    X, y = egfr_temel_model_verisi(kayitlar)
    if y.min() == y.max():
        raise ValueError("Temel model için iki sınıf gerekli.")

    model = temel_model_kur(tohum)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=tohum)
    oof = cross_val_predict(model, X, y, cv=cv, method="predict_proba")[:, 1]

    auc, alt, ust = auc_guven_araligi(y, oof, tohum=tohum)
    gozlenen_skor, permutasyon_skorlari, permutasyon_p = permutation_test_score(
        model,
        X,
        y,
        cv=cv,
        scoring="roc_auc",
        n_permutations=permutasyon_sayisi,
        random_state=tohum,
        n_jobs=1,
    )
    return {
        "hedef": "EGFR pozitif (yalnızca adenokarsinom)",
        "ozellikler": list(KLINIK_OZELLIKLER),
        "n": int(len(y)),
        "pozitif": int(y.sum()),
        "negatif": int(len(y) - y.sum()),
        "yontem": "5 katlı tabakalı çapraz doğrulama, dengeli sınıf ağırlığı, lojistik regresyon",
        "tohum": tohum,
        "auc": round(auc, 4),
        "auc_guven_araligi_95": [round(alt, 4), round(ust, 4)],
        "metrikler": esik_metrikleri(y, oof, esik=0.5),
        "brier": brier_skoru(y, oof),
        "brier_referans_prevalans": round(float(y.mean() * (1 - y.mean())), 4),
        "kalibrasyon": kalibrasyon_tablosu(y, oof),
        "karar_egrisi": karar_egrisi(y, oof),
        "permutasyon": {
            "yontem": "etiketler karıştırılarak aynı CV hattı tekrarlandı (fold ortalaması AUC)",
            "permutasyon_sayisi": permutasyon_sayisi,
            "gozlenen_auc_fold_ortalamasi": round(float(gozlenen_skor), 4),
            "karisik_etiket_ortalama_auc": round(float(permutasyon_skorlari.mean()), 4),
            "p": round(float(permutasyon_p), 4),
        },
        "not": (
            "Klinik temel model karşılaştırma taban çizgisidir. Eşik önceden sabitlenmiştir, "
            "veriye göre ayarlanmamıştır. Kalibrasyon, karar eğrisi ve permütasyon sonuçları "
            "iç doğrulamadır. Dış veri seti olmadan klinik performans iddiası yapılmaz."
        ),
    }
