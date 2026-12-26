"""Ek doğrulama analizleri: merkezler arası test, tekrarlı CV, alt gruplar, eksik veri
duyarlılığı, keşifsel kalibrasyon ve BT artımlı değer.

Protokol: birincil model (dogrulama.klinik_temel_model) değiştirilmez. Bu modüldeki her analiz
ya bir sağlamlık kontrolüdür ya da açıkça keşifseldir. Raporda ve sonuç dosyasında öyle etiketlenir.
Tüm rastgele işlemler sabit tohumla yapılır.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from ..klinik_veri import KlinikKayit
from .dogrulama import (
    BOOTSTRAP_SAYISI,
    SEED,
    auc_guven_araligi,
    brier_skoru,
    egfr_temel_model_verisi,
    esik_metrikleri,
    kalibrasyon_tablosu,
    temel_model_kur,
    temel_vakalar,
)

ALT_GRUP_MIN_SINIF = 5


def _oof_olasilik(
    X: np.ndarray, y: np.ndarray, tohum: int, sinif_agirligi: str | None = "balanced"
) -> np.ndarray:
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=tohum)
    model = temel_model_kur(tohum, sinif_agirligi)
    return cross_val_predict(model, X, y, cv=cv, method="predict_proba")[:, 1]


# --- Merkezler arası doğrulama (madde 2) ----------------------------------------


def _yon_sonucu(
    kayitlar: Sequence[KlinikKayit],
    egitim: str,
    test: str,
    tohum: int,
    yeniden_ornekleme: int,
) -> dict[str, Any]:
    X_e, y_e = egfr_temel_model_verisi([k for k in kayitlar if k.merkez == egitim])
    X_t, y_t = egfr_temel_model_verisi([k for k in kayitlar if k.merkez == test])
    if y_t.min() == y_t.max():
        raise ValueError(f"{test} merkezinde iki sınıf yok, AUC hesaplanamaz.")

    model = temel_model_kur(tohum).fit(X_e, y_e)
    skor = model.predict_proba(X_t)[:, 1]
    auc, alt, ust = auc_guven_araligi(y_t, skor, tohum=tohum, yeniden_ornekleme=yeniden_ornekleme)
    return {
        "yon": f"{egitim} → {test}",
        "egitim_n": int(len(y_e)),
        "egitim_pozitif": int(y_e.sum()),
        "test_n": int(len(y_t)),
        "test_pozitif": int(y_t.sum()),
        "auc": round(auc, 4),
        "auc_guven_araligi_95": [round(alt, 4), round(ust, 4)],
        "brier": brier_skoru(y_t, skor),
        "brier_referans_prevalans": round(float(y_t.mean() * (1 - y_t.mean())), 4),
        "ortalama_tahmin": round(float(skor.mean()), 4),
        "gozlenen_oran": round(float(y_t.mean()), 4),
        "metrikler": esik_metrikleri(y_t, skor, esik=0.5),
    }


def merkezler_arasi(
    kayitlar: Sequence[KlinikKayit],
    merkezler: tuple[str, str] = ("Stanford", "VA"),
    tohum: int = SEED,
    yeniden_ornekleme: int = BOOTSTRAP_SAYISI,
) -> dict[str, Any]:
    """Model bir merkezde eğitilir, katsayılar ve eşik sabit tutulup diğer merkezde test edilir.

    Her iki yön de raporlanır. Yön seçimi sonuca göre yapılmaz.
    """
    a, b = merkezler
    return {
        "yontem": (
            "Model bir merkezde eğitilir. Katsayılar ve 0,5 eşiği sabit tutulup diğer merkezde "
            "test edilir."
        ),
        "ileri": _yon_sonucu(kayitlar, a, b, tohum, yeniden_ornekleme),
        "geri": _yon_sonucu(kayitlar, b, a, tohum, yeniden_ornekleme),
        "not": (
            "Her iki merkez de aynı kamu veri setinden gelir. Bu tam dış doğrulama değildir. "
            "Farklı kurumdan veri gelene kadar sonuç bu sınırla okunur."
        ),
    }


# --- Tekrarlı CV ve iç içe CV kontrolü (madde 1) --------------------------------


def tekrarli_cv(
    kayitlar: Sequence[KlinikKayit], tekrar: int = 10, tohum: int = SEED
) -> dict[str, Any]:
    """5 katlı CV'yi farklı bölünmelerle tekrarlar ve AUC'nin dağılımını raporlar.

    Model hiperparametre ayarlamadığı için iç içe CV'nin ayrıca seçim yanlılığı yoktur. Bu
    kontrol, sonucun tek bir bölünme tesadüfüne bağlı olmadığını gösterir.
    """
    X, y = egfr_temel_model_verisi(kayitlar)
    aucler = np.asarray(
        [roc_auc_score(y, _oof_olasilik(X, y, tohum + i)) for i in range(tekrar)],
        dtype=float,
    )
    return {
        "tekrar": tekrar,
        "n": int(len(y)),
        "ortalama_auc": round(float(aucler.mean()), 4),
        "standart_sapma": round(float(aucler.std(ddof=1)), 4),
        "en_dusuk": round(float(aucler.min()), 4),
        "en_yuksek": round(float(aucler.max()), 4),
        "not": (
            "Hiperparametre ayarlanmadığı için iç içe CV'nin seçim yanlılığı yoktur. Bu tekrarlar "
            "bölünme tesadüfüne bağlılığı ölçer."
        ),
    }


# --- Alt gruplar (madde 1) ----------------------------------------------------------


def _alt_grup_satiri(
    etiket: str, y: np.ndarray, skor: np.ndarray, tohum: int, yeniden_ornekleme: int
) -> dict[str, Any]:
    satir: dict[str, Any] = {
        "grup": etiket,
        "n": int(len(y)),
        "pozitif": int(y.sum()),
    }
    negatif = int(len(y) - y.sum())
    if int(y.sum()) < ALT_GRUP_MIN_SINIF or negatif < ALT_GRUP_MIN_SINIF:
        satir["auc"] = None
        satir["auc_guven_araligi_95"] = None
        satir["not"] = "Yeterli pozitif ya da negatif yok."
        return satir
    auc, alt, ust = auc_guven_araligi(y, skor, tohum=tohum, yeniden_ornekleme=yeniden_ornekleme)
    satir["auc"] = round(auc, 4)
    satir["auc_guven_araligi_95"] = [round(alt, 4), round(ust, 4)]
    satir["not"] = ""
    return satir


def alt_gruplar(
    kayitlar: Sequence[KlinikKayit],
    tohum: int = SEED,
    yeniden_ornekleme: int = BOOTSTRAP_SAYISI,
) -> dict[str, Any]:
    """Birincil modelin dışarıda bırakma (out-of-fold) tahminleriyle alt grup AUC'leri.

    Alt grup AUC'leri karşılaştırma içindir. Gruplar arası fark testi yapılmaz ve çoklu
    karşılaştırma düzeltmesi uygulanmaz.
    """
    vakalar = temel_vakalar(kayitlar)
    X, y = egfr_temel_model_verisi(kayitlar)
    skor = _oof_olasilik(X, y, tohum)
    boyutlar: dict[str, Callable[[KlinikKayit], str | None]] = {
        "merkez": lambda k: k.merkez,
        "cinsiyet": lambda k: k.cinsiyet,
        "sigara": lambda k: k.sigara,
    }
    sonuc: dict[str, Any] = {
        "not": (
            "Alt gruplarda AUC güven aralıkları geniştir. Gruplar arası fark testi yapılmadı ve "
            "çoklu karşılaştırma düzeltmesi uygulanmadı. Sonuçlar keşifseldir."
        ),
        "min_sinif": ALT_GRUP_MIN_SINIF,
    }
    for ad, anahtar in boyutlar.items():
        satirlar = []
        degerler = sorted({str(anahtar(k)) for k in vakalar})
        for deger in degerler:
            maske = np.asarray([str(anahtar(k)) == deger for k in vakalar], dtype=bool)
            satirlar.append(
                _alt_grup_satiri(deger, y[maske], skor[maske], tohum, yeniden_ornekleme)
            )
        sonuc[ad] = satirlar
    return sonuc


# --- Eksik veri duyarlılığı (madde 1) -----------------------------------------------


def eksik_veri_duyarlilik(
    kayitlar: Sequence[KlinikKayit],
    tohum: int = SEED,
    yeniden_ornekleme: int = BOOTSTRAP_SAYISI,
) -> dict[str, Any]:
    """Birincil analizde dışlanan vakaların etkisini ölçer.

    Duyarlılık analizi: eksik yaş medyanla, eksik cinsiyet kipçe doldurulur ve her eksik alan için
    bir gösterge değişkeni eklenir. Böylece tüm EGFR bilinen adenokarsinomlar kullanılır.
    """
    tum = [
        k for k in kayitlar if k.histoloji == "adenokarsinom" and k.egfr in ("pozitif", "negatif")
    ]
    tam = temel_vakalar(kayitlar)
    eksik_sayilari = {
        "yas": sum(1 for k in tum if k.yas is None),
        "cinsiyet": sum(1 for k in tum if k.cinsiyet is None),
        "sigara": sum(1 for k in tum if k.sigara is None),
    }

    X_tam, y_tam = egfr_temel_model_verisi(kayitlar)
    auc_tam, alt_tam, ust_tam = auc_guven_araligi(
        y_tam, _oof_olasilik(X_tam, y_tam, tohum), tohum=tohum, yeniden_ornekleme=yeniden_ornekleme
    )

    yaslar = [k.yas for k in tum if k.yas is not None]
    yas_medyan = float(np.median(yaslar))
    cinsiyet_kip = Counter(k.cinsiyet for k in tum if k.cinsiyet is not None).most_common(1)[0][0]
    satirlar = []
    etiketler = []
    for k in tum:
        cinsiyet = k.cinsiyet if k.cinsiyet is not None else cinsiyet_kip
        satirlar.append(
            [
                float(k.yas) if k.yas is not None else yas_medyan,
                1.0 if cinsiyet == "Female" else 0.0,
                1.0 if k.sigara == "Former" else 0.0,
                1.0 if k.sigara == "Current" else 0.0,
                1.0 if k.yas is None else 0.0,
                1.0 if k.cinsiyet is None else 0.0,
                1.0 if k.sigara is None else 0.0,
            ]
        )
        etiketler.append(1 if k.egfr == "pozitif" else 0)
    X_gen = np.asarray(satirlar, dtype=float)
    y_gen = np.asarray(etiketler, dtype=int)
    auc_gen, alt_gen, ust_gen = auc_guven_araligi(
        y_gen,
        _oof_olasilik(X_gen, y_gen, tohum),
        tohum=tohum,
        yeniden_ornekleme=yeniden_ornekleme,
    )
    return {
        "adenokarsinom_egfr_bilinen": len(tum),
        "tam_klinik_vaka": len(tam),
        "dislanan": len(tum) - len(tam),
        "eksik_alan_sayilari": eksik_sayilari,
        "birincil_tam_vaka": {
            "n": int(len(y_tam)),
            "auc": round(auc_tam, 4),
            "auc_guven_araligi_95": [round(alt_tam, 4), round(ust_tam, 4)],
        },
        "genisletilmis": {
            "n": int(len(y_gen)),
            "auc": round(auc_gen, 4),
            "auc_guven_araligi_95": [round(alt_gen, 4), round(ust_gen, 4)],
            "yontem": (
                "Eksik yaş medyanla, eksik cinsiyet kipçe doldurulur. "
                "Eksiklik göstergeleri eklenir."
            ),
        },
        "not": (
            "Genişletilmiş analiz, dışlanan vakaların birincil sonucu ne ölçüde değiştirdiğini "
            "gösterir. Eksik veri mekanizması bilinmediği için bu bir duyarlılık kontrolüdür."
        ),
    }


# --- Keşifsel kalibrasyon (madde 1, protokol dışı) ------------------------------------


def kesifsel_kalibrasyon(kayitlar: Sequence[KlinikKayit], tohum: int = SEED) -> dict[str, Any]:
    """Sınıf ağırlığı olmadan aynı modelin kalibrasyonuna bakar. Protokol dışıdır.

    Birincil sonucun yerini almaz. Yalnızca kalibrasyon sorununun kaynağını araştırmak için
    kullanılır. Protokolde sınıf ağırlığı kilitlidir.
    """
    X, y = egfr_temel_model_verisi(kayitlar)
    skor = _oof_olasilik(X, y, tohum, sinif_agirligi=None)
    return {
        "etiket": "KEŞİFSEL. Protokol dışıdır, birincil sonucun yerini almaz.",
        "sinif_agirligi": "yok",
        "auc": round(float(roc_auc_score(y, skor)), 4),
        "brier": brier_skoru(y, skor),
        "brier_referans_prevalans": round(float(y.mean() * (1 - y.mean())), 4),
        "kalibrasyon": kalibrasyon_tablosu(y, skor),
    }


# --- BT artımlı değer (madde 5) -----------------------------------------------------


def artimli_deger(
    X_klinik: np.ndarray,
    X_bt: np.ndarray,
    y: np.ndarray,
    tohum: int = SEED,
    yeniden_ornekleme: int = BOOTSTRAP_SAYISI,
    alfa: float = 0.05,
) -> dict[str, Any]:
    """Klinik modele BT özniteliklerini eklemenin AUC'ye katkısını ölçer.

    İki model aynı CV bölünmelerini kullanır. Fark, hasta düzeyinde eşleştirilmiş bootstrap ile
    yüzdelik güven aralığına sahiptir. Pozitif fark, BT'nin katkı yaptığını gösterir.
    """
    X_k = np.asarray(X_klinik, dtype=float)
    X_b = np.asarray(X_bt, dtype=float)
    y_arr = np.asarray(y, dtype=int)
    if not (X_k.shape[0] == X_b.shape[0] == y_arr.shape[0]):
        raise ValueError("Klinik, BT ve etiket satır sayıları eşleşmiyor.")
    if y_arr.min() == y_arr.max():
        raise ValueError("İki sınıf gerekli.")

    s_k = _oof_olasilik(X_k, y_arr, tohum)
    s_b = _oof_olasilik(np.hstack([X_k, X_b]), y_arr, tohum)
    rng = np.random.default_rng(tohum)
    n = len(y_arr)
    farklar: list[float] = []
    for _ in range(yeniden_ornekleme):
        idx = rng.integers(0, n, size=n)
        yb = y_arr[idx]
        if yb.min() == yb.max():
            continue
        farklar.append(float(roc_auc_score(yb, s_b[idx]) - roc_auc_score(yb, s_k[idx])))
    if not farklar:
        raise ValueError("Bootstrap için yeterli sınıf çeşitliliği yok.")
    alt, ust = np.quantile(farklar, [alfa / 2, 1 - alfa / 2])
    return {
        "n": int(n),
        "bt_ozellik_sayisi": int(X_b.shape[1]),
        "auc_klinik": round(float(roc_auc_score(y_arr, s_k)), 4),
        "auc_klinik_bt": round(float(roc_auc_score(y_arr, s_b)), 4),
        "fark": round(float(roc_auc_score(y_arr, s_b) - roc_auc_score(y_arr, s_k)), 4),
        "fark_guven_araligi_95": [round(float(alt), 4), round(float(ust), 4)],
        "not": (
            "Aynı CV bölünmeleri kullanılır. Pozitif fark BT'nin ek bilgi taşıdığına işarettir. "
            "Kanıt için dış veri gerekir."
        ),
    }


def _dene(analiz: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """Veri bir analizi desteklemiyorsa çökmek yerine nedenini kaydeder."""
    try:
        return analiz()
    except ValueError as exc:
        return {"durum": "hesaplanamadi", "neden": str(exc)}


def ek_dogrulama_tumu(kayitlar: Sequence[KlinikKayit], tohum: int = SEED) -> dict[str, Any]:
    """Demo için tüm ek analizleri çalıştırır. BT artımlı değer bu veri setinde yapılmaz.

    Bir analiz veriyle yapılamıyorsa (ör. merkez adı yoksa) "hesaplanamadi" ve neden döner.
    """
    return {
        "merkezler_arasi": _dene(lambda: merkezler_arasi(kayitlar, tohum=tohum)),
        "tekrarli_cv": _dene(lambda: tekrarli_cv(kayitlar, tohum=tohum)),
        "alt_gruplar": _dene(lambda: alt_gruplar(kayitlar, tohum=tohum)),
        "eksik_veri": _dene(lambda: eksik_veri_duyarlilik(kayitlar, tohum=tohum)),
        "kesifsel_kalibrasyon": _dene(lambda: kesifsel_kalibrasyon(kayitlar, tohum=tohum)),
        "artimli_deger": {
            "durum": "veri_bekleniyor",
            "neden": (
                "BT öznitelikleri bu çalışmada hesaplanmadı. Analiz kodu hazır, veri gerekiyor."
            ),
        },
    }
