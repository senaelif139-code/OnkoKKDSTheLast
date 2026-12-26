"""GLCM doku öznitelikleri: entropi, homojenlik, kontrast.

Parametreler sabittir: 32 gri seviye, mesafe 1, dört yön (0, 45, 90, 135 derece).
Yönler ortalanır, matris simetriktir ve normalize edilir.
Yalnızca maske içindeki piksel çiftleri sayılır. Bu modül numpy gerektirir
(requirements-analiz.txt).
"""

from __future__ import annotations

import numpy as np

GRI_SEVIYESI = 32
MESAFE = 1
ACILAR = (0, 45, 90, 135)

# (satır farkı, sütun farkı) için yön vektörleri. Satır y, sütun x eksenidir.
_YON_VEKTORLERI = {
    0: (0, 1),
    45: (-1, 1),
    90: (-1, 0),
    135: (-1, -1),
}


def kuantize_et(goruntu: np.ndarray, maske: np.ndarray, seviye: int = GRI_SEVIYESI) -> np.ndarray:
    """Görüntüyü maske içindeki min-maks aralığına göre 0..seviye-1 tamsayılarına çevirir."""
    roi = goruntu[maske.astype(bool)]
    alt, ust = float(roi.min()), float(roi.max())
    if ust <= alt:
        return np.zeros(goruntu.shape, dtype=np.int64)
    olcekli = (goruntu.astype(np.float64) - alt) / (ust - alt)
    return np.clip((olcekli * seviye).astype(np.int64), 0, seviye - 1)


def glcm_matrisi(
    kuantize: np.ndarray,
    maske: np.ndarray,
    aci: int,
    seviye: int = GRI_SEVIYESI,
    mesafe: int = MESAFE,
) -> np.ndarray:
    """Tek bir yön için normalize, simetrik GLCM döndürür."""
    dy, dx = _YON_VEKTORLERI[aci]
    dy, dx = dy * mesafe, dx * mesafe
    h, w = kuantize.shape
    matris = np.zeros((seviye, seviye), dtype=np.float64)
    maske_bool = maske.astype(bool)

    for y in range(h):
        for x in range(w):
            ny, nx = y + dy, x + dx
            if not (0 <= ny < h and 0 <= nx < w):
                continue
            if not (maske_bool[y, x] and maske_bool[ny, nx]):
                continue
            i, j = kuantize[y, x], kuantize[ny, nx]
            matris[i, j] += 1
            matris[j, i] += 1

    toplam = matris.sum()
    if toplam == 0:
        return matris
    return matris / toplam


def _ozellikler(p: np.ndarray) -> dict[str, float]:
    seviye = p.shape[0]
    i, j = np.indices((seviye, seviye))
    fark2 = (i - j).astype(np.float64) ** 2
    sifir_olmayan = p[p > 0]
    entropi = float(-(sifir_olmayan * np.log2(sifir_olmayan)).sum())
    homojenlik = float((p / (1.0 + fark2)).sum())
    kontrast = float((p * fark2).sum())
    return {"entropi": entropi, "homojenlik": homojenlik, "kontrast": kontrast}


def glcm_ozellikleri(
    goruntu: np.ndarray,
    maske: np.ndarray,
    aciler: tuple[int, ...] = ACILAR,
    seviye: int = GRI_SEVIYESI,
) -> dict[str, float]:
    """ROI için yönler üzerinden ortalanmış üç öznitelik döndürür.

    Maske boşsa ya da ROI içinde hiç piksel çifti yoksa ValueError fırlatır.
    """
    if goruntu.shape != maske.shape:
        raise ValueError("Görüntü ve maske boyutları eşleşmiyor.")
    if not maske.any():
        raise ValueError("Maske boş.")

    kuantize = kuantize_et(goruntu, maske, seviye)
    ozellik_listesi: list[dict[str, float]] = []
    for aci in aciler:
        p = glcm_matrisi(kuantize, maske, aci, seviye)
        if p.sum() == 0:
            raise ValueError("ROI içinde komşu piksel çifti yok.")
        ozellik_listesi.append(_ozellikler(p))

    anahtarlar = ("entropi", "homojenlik", "kontrast")
    return {
        anahtar: float(np.mean([o[anahtar] for o in ozellik_listesi])) for anahtar in anahtarlar
    }
