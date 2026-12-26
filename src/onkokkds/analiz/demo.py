"""Tek komutla demo: kamu klinik verisini yükler, analizi çalıştırır, sonuç dosyalarını yazar.

Kullanım (proje kökünden):
    python -m onkokkds.analiz.demo --csv data/raw/klinik.csv --cikti results

Çıktılar: results/analiz.json (web sitesi bunu okur) ve results/rapor.html.
Aynı girdi aynı çıktıyı üretir: sabit tohum ve sıralı JSON.
Doğrulama hata verirse hiçbir çıktı yazılmaz.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from ..klinik_veri import KlinikKayit, ozet, yukle_klinik_csv
from .dogrulama import SEED, klinik_temel_model
from .ek_dogrulama import ek_dogrulama_tumu
from .istatistik import delta_analizi, egfr_gruplari
from .kural_motoru import (
    kurallari_yukle,
    molekuler_oneriler,
    yan_etki_degerlendir,
    yan_etki_esiklerini_yukle,
)
from .rapor import html_rapor, rakam_tablosu
from .sagkalim import sagkalim_analizi
from .simulasyon import ETIKET as SIMULASYON_ETIKETI
from .simulasyon import deneysel_ornek

SURUM = "0.2.0"
VARSAYILAN_CSV = Path("data/raw/klinik.csv")
SINIRLILIKLAR = [
    "Veri seti ağırlıklı olarak cerrahi hastalarını içerir. İleri evre karar için sınırlıdır.",
    "EGFR karşılaştırması ve temel model yalnızca adenokarsinom alt grubunda yapılır.",
    "Klinik temel model dış veri seti ile doğrulanmadı. Performans iddiası yapılmaz.",
    "Merkezler arası test aynı kamu veri setinin iki merkezidir. Tam dış doğrulama değildir.",
    "Kalibrasyon sorunu vardır. Sınıf ağırlığı protokolde kilitlidir, keşifsel analiz ayrıdır.",
    "Kural metinleri ve yan etki eşikleri kaynaktan doğrulanmadı (taslak).",
    "Bu veri setinde yan etki ölçümü (ör. QTc) yoktur. Yan etki modülü tetiklenmez.",
    "İlaç önerileri yalnızca sınıf düzeyindedir. Ajan ve doz hekim kararıdır.",
    "RECIST modülü yalnızca sentetik testlerle doğrulandı. Gerçek ölçüm verisi yoktur.",
    "BT tabanlı doku öznitelikleri bu çalışmada hesaplanmadı (görüntüler indirilmedi).",
    "Takip ölçümü olmadığı için delta analizi yapılmadı.",
    "Sağkalım karşılaştırması evre ve tedaviyi düzeltmez. EGFR farkı nedensel değildir.",
    "Deneysel simülasyon klinik iddia taşımaz. Parametreler varsayımdır.",
    "Çıktılar tedavi kararı değildir. Karar hekimin sorumluluğundadır.",
]


def _sha256(yol: Path) -> str:
    return hashlib.sha256(yol.read_bytes()).hexdigest()


def _kural_ozeti(kayitlar: list[KlinikKayit]) -> dict[str, Any]:
    kurallar = kurallari_yukle()
    sayac: Counter[str] = Counter()
    en_az_bir = 0
    for kayit in kayitlar:
        oneriler = molekuler_oneriler(kayit, kurallar)
        if oneriler:
            en_az_bir += 1
        for oneri in oneriler:
            sayac[oneri.kural_id] += 1
    return {
        "surum": kurallar["surum"],
        "vaka_sayisi": len(kayitlar),
        "en_az_bir_oneri_olan_vaka": en_az_bir,
        "kural_sayilari": dict(sorted(sayac.items())),
    }


def _yan_etki_ozeti(kayit_sayisi: int) -> dict[str, Any]:
    """Veri setinde ölçüm yok. Her vaka için her ölçüm 'ölçülmedi' olarak raporlanır."""
    esikler = yan_etki_esiklerini_yukle()
    _, durumlar = yan_etki_degerlendir({}, esikler)
    olculmedi = sum(1 for d in durumlar if d.durum == "olculmedi")
    return {
        "surum": esikler["surum"],
        "olcum_turleri": [o["id"] for o in esikler["olcumler"]],
        "olculmedi_sayisi": olculmedi * kayit_sayisi,
        "tetiklenen_sayisi": 0,
        "not": "Bu veri setinde yan etki ölçümü yoktur. Eşikler ve doz önerileri taslaktır.",
    }


def calistir(csv_yolu: Path, cikti_dizini: Path) -> dict[str, Any]:
    """Analizi çalıştırır, sonuç dosyalarını yazar ve sonuç sözlüğünü döndürür.

    Veri doğrulamasında hata varsa ValueError fırlatır ve dosya yazılmaz.
    """
    sonuc = yukle_klinik_csv(csv_yolu)
    veri_ozeti = ozet(sonuc)
    if veri_ozeti["sorun_sayisi"]["hata"]:
        raise ValueError(
            f"Veri doğrulamasında {veri_ozeti['sorun_sayisi']['hata']} hata var. "
            "Önce 'python -m onkokkds.klinik_veri' ile ayrıntıya bakın."
        )

    kayitlar = sonuc.kayitlar
    analiz: dict[str, Any] = {
        "meta": {
            "surum": SURUM,
            "tohum": SEED,
            "veri_seti": "NSCLC-Radiogenomics klinik etiketleri (TCIA)",
            "csv_sha256": _sha256(csv_yolu),
            "kural_surumu": kurallari_yukle()["surum"],
        },
        "klinik_ozet": veri_ozeti,
        "egfr_karsilastirma": egfr_gruplari(kayitlar),
        "temel_model": klinik_temel_model(kayitlar),
        "sagkalim": sagkalim_analizi(kayitlar),
        "kurallar": _kural_ozeti(kayitlar),
        "yan_etki": _yan_etki_ozeti(len(kayitlar)),
        "ek_dogrulama": ek_dogrulama_tumu(kayitlar),
        "delta": delta_analizi(None),
        "goruntu_ozellikleri": {
            "durum": "kapsam_disi",
            "neden": (
                "BT görüntüleri ekip tarafından TCIA'dan indirilip data/raw altına konduktan sonra "
                "hesaplanır. Bu çalışmada hesaplanmadı. Kod sentetik testlerle doğrulandı."
            ),
        },
        "direnc_modulu": {
            "durum": "sentetik_testle_dogrulandi",
            "kural": "RECIST 1.1 (hedef lezyon toplamı). Eşikler taslaktır.",
            "veri": "Kamu veri setinde seri BT ve tedavi yanıtı yoktur. Sonuç üretilmedi.",
        },
        "deneysel_simulasyon": {
            "etiket": SIMULASYON_ETIKETI,
            "dosya": "deneysel_simulasyon.json",
        },
        "sinirliliklar": SINIRLILIKLAR,
    }

    cikti_dizini.mkdir(parents=True, exist_ok=True)
    (cikti_dizini / "analiz.json").write_text(
        json.dumps(analiz, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (cikti_dizini / "rapor.html").write_text(html_rapor(analiz), encoding="utf-8")
    (cikti_dizini / "rakamlar.md").write_text(rakam_tablosu(analiz), encoding="utf-8")
    (cikti_dizini / "deneysel_simulasyon.json").write_text(
        json.dumps(deneysel_ornek(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return analiz


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OnkoKKDS demo analizi (kamu veri seti).")
    parser.add_argument("--csv", type=Path, default=VARSAYILAN_CSV, help="Klinik CSV yolu")
    parser.add_argument("--cikti", type=Path, default=Path("results"), help="Çıktı klasörü")
    args = parser.parse_args(argv)

    try:
        analiz = calistir(args.csv, args.cikti)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 1

    model = analiz["temel_model"]
    print(f"Vaka: {analiz['klinik_ozet']['kayit_sayisi']}")
    print(
        f"Temel model (adenokarsinom, n={model['n']}): AUC {model['auc']} "
        f"[%95 GA {model['auc_guven_araligi_95'][0]}–{model['auc_guven_araligi_95'][1]}]"
    )
    print(f"Çıktılar: {args.cikti / 'analiz.json'}, {args.cikti / 'rapor.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
