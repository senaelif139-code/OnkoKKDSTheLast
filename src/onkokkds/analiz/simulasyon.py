"""DENEYSEL: iki popülasyonlu büyüme ve tedavi modeli. Klinik iddia taşımaz.

Model (varsayım, veriden tahmin edilmemiştir):
    dS/dt = r·S·(1 - N/K) - d·u(t)·S        duyarlı hücreler, ilaçla ölçülü ölüm
    dR/dt = r_R·R·(1 - N/K)                 dirençli hücreler, ilaçtan etkilenmez
    N = S + R,  u(t) = 1 tedavi aralığında, aksi halde 0

Bu bölüm bir tedavi önerisi değildir. Çıktı hiçbir hastaya uygulanamaz. Amaç, direnç
dinamiğinin matematiksel olarak nasıl davrandığını göstermek ve model varsayımlarını açıkça
ortaya koymaktır. Parametreler gerçek ölçümle kalibre edilmemiştir.

Kullanım (proje kökünden):
    python -m onkokkds.analiz.simulasyon --cikti results/deneysel_simulasyon.json
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy.integrate import solve_ivp

ETIKET = "DENEYSEL. Varsayımlı parametreler. Klinik yanıt, sağkalım ya da tedavi önerisi değildir."


@dataclass(frozen=True)
class Parametreler:
    r: float  # duyarlı popülasyon büyüme hızı (1/gün)
    r_r: float  # dirençli popülasyon büyüme hızı (1/gün)
    K: float  # taşıma kapasitesi (hücre birimi)
    d: float  # ilacın duyarlı hücrelere etki hızı (1/gün)
    s0: float  # başlangıçta duyarlı hücre
    r0: float  # başlangıçta dirençli hücre
    tedavi_baslangic: float  # gün
    tedavi_bitis: float  # gün

    def dogrula(self) -> None:
        if self.K <= 0:
            raise ValueError("Taşıma kapasitesi pozitif olmalı.")
        if min(self.r, self.r_r, self.d, self.s0, self.r0) < 0:
            raise ValueError("Hız ve başlangıç değerleri negatif olamaz.")
        if self.s0 + self.r0 <= 0:
            raise ValueError("Başlangıç popülasyonu sıfır olamaz.")
        if self.tedavi_bitis < self.tedavi_baslangic:
            raise ValueError("Tedavi bitişi başlangıçtan önce olamaz.")


def _tedavi_acik(t: float, p: Parametreler) -> float:
    return 1.0 if p.tedavi_baslangic <= t < p.tedavi_bitis else 0.0


def simule_et(p: Parametreler, t_son: float, adim: float = 0.5) -> dict[str, Any]:
    """Modeli 0..t_son aralığında çözer. Dönüş değerleri listedir (JSON'a uygun)."""
    p.dogrula()
    if t_son <= 0 or adim <= 0:
        raise ValueError("Süre ve adım pozitif olmalı.")

    def rhs(t: float, y: np.ndarray) -> list[float]:
        s, r = y
        n = s + r
        buyume = 1.0 - n / p.K
        ds = p.r * s * buyume - p.d * _tedavi_acik(t, p) * s
        dr = p.r_r * r * buyume
        return [ds, dr]

    t_eval = np.arange(0.0, t_son + adim / 2, adim)
    cozum = solve_ivp(
        rhs,
        (0.0, float(t_son)),
        [p.s0, p.r0],
        t_eval=t_eval,
        rtol=1e-8,
        atol=1e-10,
    )
    if not cozum.success:
        raise RuntimeError(f"Sayısal çözüm başarısız: {cozum.message}")

    s = cozum.y[0]
    r = cozum.y[1]
    n = s + r
    oran = np.divide(r, n, out=np.zeros_like(n), where=n > 0)
    return {
        "etiket": ETIKET,
        "parametreler": asdict(p),
        "t_gun": [round(float(x), 4) for x in cozum.t],
        "duyarli": [round(float(x), 4) for x in s],
        "dirençli": [round(float(x), 4) for x in r],
        "toplam": [round(float(x), 4) for x in n],
        "dirençli_oran": [round(float(x), 6) for x in oran],
    }


def deneysel_ornek() -> dict[str, Any]:
    """Tek bir varsayımlı senaryo. Parametreler temsilidir, gerçek bir hastaya ait değildir."""
    p = Parametreler(
        r=0.05,
        r_r=0.05,
        K=1000.0,
        d=0.12,
        s0=950.0,
        r0=5.0,
        tedavi_baslangic=0.0,
        tedavi_bitis=120.0,
    )
    return simule_et(p, t_son=240.0, adim=1.0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deneysel direnç simülasyonu (klinik iddia yok).")
    parser.add_argument("--cikti", type=Path, default=Path("results/deneysel_simulasyon.json"))
    args = parser.parse_args(argv)
    sonuc = deneysel_ornek()
    args.cikti.parent.mkdir(parents=True, exist_ok=True)
    args.cikti.write_text(
        json.dumps(sonuc, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"Yazıldı: {args.cikti}. {ETIKET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
