"""BT işleme (madde 4): DICOM CT serisini okuma, SEG maskesini CT ile hizalama, doku öznitelikleri.

Durum: Kod sentetik DICOM dosyalarıyla test edilmiştir (tests/test_goruntu.py). Gerçek
NSCLC-Radiogenomics CT ve SEG dosyalarıyla bu ortamda çalıştırılmadı, çünkü görüntüler bu
ortamda yok. İlk gerçek çalıştırma veri ekibinin yapacağı adımdır ve sonucu raporda belirtilir.

Veri konumu: görüntüler repo dışında tutulur (data/raw, git'e girmez).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import highdicom.seg as hd_seg
import numpy as np
import pydicom
from scipy.stats import kurtosis, skew

from .ozellik import glcm_ozellikleri

HU_ARALIK = (-1000.0, 400.0)
HISTOGRAM_KUTU = 64
# Dilim ısı tablosunun HU kutu sınırları (alt sınır dahil, üst sınır hariç; son kutu 3072'ye kadar)
ISI_HU_SINIRLARI = (-1024, -300, -100, 0, 100, 300, 3072)
ARALIK_TOLERANSI_MM = 0.1  # dilimler arası aralık medyandan bu kadar sapabilir
EKSENEL_YON = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)  # ImageOrientationPatient, eksenel dilim


@dataclass(frozen=True)
class CtHacmi:
    hu: np.ndarray  # (z, y, x), Hounsfield birimi
    piksel_mm: tuple[float, float]  # satır ve sütun aralığı
    dilim_mm: float  # dilimler arası aralık (medyan)
    sop_uidler: tuple[str, ...]  # z sırasına göre CT SOP Instance UID'leri


def ct_serisi_yukle(klasor: Path) -> CtHacmi:
    """Klasördeki CT dilimlerini okur, konum sırasına dizer ve HU'ya çevirir.

    Modality CT olmayan dosyalar atlanır. Boyut, piksel aralığı veya dilim aralığı tutarsızsa
    ValueError fırlatır. Sessizce düzeltme yapılmaz.
    """
    dosyalar = sorted(klasor.rglob("*.dcm"))
    if not dosyalar:
        raise ValueError("Klasörde .dcm dosyası yok.")

    dilimler: list[pydicom.Dataset] = []
    for yol in dosyalar:
        ds = pydicom.dcmread(yol)
        if getattr(ds, "Modality", None) != "CT":
            continue
        if "ImagePositionPatient" not in ds or "ImageOrientationPatient" not in ds:
            raise ValueError(f"Konum ya da yön bilgisi yok: {yol.name}")
        dilimler.append(ds)
    if len(dilimler) < 2:
        raise ValueError("En az iki CT dilimi gerekli.")

    seriler = {str(d.SeriesInstanceUID) for d in dilimler}
    if len(seriler) > 1:
        raise ValueError("Klasörde birden fazla CT serisi var. Yalnızca tek seri verin.")
    yonler = {tuple(round(float(x), 3) for x in d.ImageOrientationPatient) for d in dilimler}
    if len(yonler) > 1:
        raise ValueError("Dilimlerin görüntü yönü farklı. Seri karışık olabilir.")
    if not np.allclose(np.asarray(next(iter(yonler))), EKSENEL_YON, atol=1e-3):
        raise ValueError("Seri eksenel değil. Yalnızca eksenel CT serisi kullanılmalı.")

    dilimler.sort(key=lambda d: float(d.ImagePositionPatient[2]))
    ilk = dilimler[0]
    piksel = (float(ilk.PixelSpacing[0]), float(ilk.PixelSpacing[1]))
    sekil = (int(ilk.Rows), int(ilk.Columns))

    hu_dilimleri: list[np.ndarray] = []
    for ds in dilimler:
        ds_piksel = (float(ds.PixelSpacing[0]), float(ds.PixelSpacing[1]))
        if (int(ds.Rows), int(ds.Columns)) != sekil or ds_piksel != piksel:
            raise ValueError("Dilimler arasında boyut ya da piksel aralığı farklı.")
        ham = ds.pixel_array.astype(np.float64)
        egim = float(getattr(ds, "RescaleSlope", 1.0))
        kayma = float(getattr(ds, "RescaleIntercept", 0.0))
        hu_dilimleri.append(ham * egim + kayma)

    konumlar = np.asarray([float(d.ImagePositionPatient[2]) for d in dilimler])
    araliklar = np.diff(konumlar)
    if np.any(araliklar <= 0):
        raise ValueError("İki dilimin konumu aynı ya da ters sırada.")
    dilim_mm = float(np.median(araliklar))
    if np.max(np.abs(araliklar - dilim_mm)) > ARALIK_TOLERANSI_MM:
        raise ValueError("Dilimler arası aralık düzensiz. Seri elle kontrol edilmeli.")

    return CtHacmi(
        hu=np.stack(hu_dilimleri, axis=0),
        piksel_mm=piksel,
        dilim_mm=dilim_mm,
        sop_uidler=tuple(str(d.SOPInstanceUID) for d in dilimler),
    )


def segment_etiketleri(seg_yolu: Path) -> dict[int, str]:
    """SEG dosyasındaki segment numaralarını ve etiketlerini döndürür."""
    seg = hd_seg.segread(str(seg_yolu))
    return {int(n): str(seg.get_segment_description(n).segment_label) for n in seg.segment_numbers}


def segment_numarasi_sec(etiketler: dict[int, str], segment_adi: str) -> int:
    """Etikete göre tek bir segment numarası seçer. Eşleşme yoksa ya da birden fazlaysa hata verir.

    Tüm segmentler birleştirilmez. Aksi halde kalp gibi tümör dışı bir yapı maskeye girebilir.
    """
    aranan = segment_adi.strip().lower()
    eslesen = [n for n, etiket in etiketler.items() if etiket.strip().lower() == aranan]
    if not eslesen:
        raise ValueError(
            f"'{segment_adi}' etiketli segment yok. Mevcut etiketler: {sorted(etiketler.values())}"
        )
    if len(eslesen) > 1:
        raise ValueError(f"'{segment_adi}' etiketi birden fazla segmentte var. Seçim belirsiz.")
    return eslesen[0]


def eksik_sop_uidler(ct_uidler: tuple[str, ...], seg_uidler: set[str]) -> list[str]:
    """CT dilimlerinden SEG tarafından referans verilmeyenleri döndürür."""
    return [uid for uid in ct_uidler if uid not in seg_uidler]


def seg_maskesi_yukle(hacim: CtHacmi, seg_yolu: Path, segment_adi: str) -> np.ndarray:
    """Verilen segmentin maskesini CT dilimlerine göre hizalar. Dönen dizi (z, y, x) boolean'dır.

    Her CT dilimi SEG içinde referans verilmelidir. Eksik dilim ya da eşleşmeyen segment adı
    ValueError fırlatır. Sessizce boş maske üretilmez.
    """
    seg = hd_seg.segread(str(seg_yolu))
    etiketler = {
        int(n): str(seg.get_segment_description(n).segment_label) for n in seg.segment_numbers
    }
    numara = segment_numarasi_sec(etiketler, segment_adi)
    seg_uidler = {str(kaynak[2]) for kaynak in seg.get_source_image_uids()}
    eksik = eksik_sop_uidler(hacim.sop_uidler, seg_uidler)
    if eksik:
        raise ValueError(f"SEG, CT dilimlerinin {len(eksik)} tanesini referans vermiyor.")
    dizi = seg.get_pixels_by_source_instance(
        source_sop_instance_uids=list(hacim.sop_uidler),
        segment_numbers=[numara],
        combine_segments=True,
    )
    maske = np.asarray(dizi) > 0
    if maske.shape != hacim.hu.shape:
        raise ValueError(f"SEG boyutu {maske.shape}, CT boyutu {hacim.hu.shape}. Eşleşmiyor.")
    return maske


def _kutu(maske2d: np.ndarray) -> tuple[slice, slice]:
    satirlar = np.flatnonzero(maske2d.any(axis=1))
    sutunlar = np.flatnonzero(maske2d.any(axis=0))
    return (
        slice(int(satirlar[0]), int(satirlar[-1]) + 1),
        slice(int(sutunlar[0]), int(sutunlar[-1]) + 1),
    )


def dilim_isi_tablosu(hacim: CtHacmi, maske: np.ndarray) -> dict[str, Any]:
    """Tümör vokselleri dilim dilim HU kutularına göre sayılır.

    Yalnızca sayılar döner. Görüntü ya da hasta verisi bu tabloya girmez.
    """
    alt, ust = ISI_HU_SINIRLARI[0], ISI_HU_SINIRLARI[-1] - 1
    sy, sx = hacim.piksel_mm
    satirlar: list[dict[str, Any]] = []
    for z in range(hacim.hu.shape[0]):
        m2 = maske[z]
        voksel_sayisi = int(m2.sum())
        if voksel_sayisi == 0:
            continue
        sayilar, _ = np.histogram(np.clip(hacim.hu[z][m2], alt, ust), bins=ISI_HU_SINIRLARI)
        satirlar.append(
            {
                "dilim": z + 1,
                "alan_mm2": round(voksel_sayisi * sy * sx, 2),
                "sayilar": [int(sayi) for sayi in sayilar],
            }
        )
    return {
        "sinirlar": list(ISI_HU_SINIRLARI),
        "satirlar": satirlar,
        "en_kucuk_kenar": int(min(hacim.hu.shape[1], hacim.hu.shape[2])),
    }


def doku_ozellikleri(hacim: CtHacmi, maske: np.ndarray) -> dict[str, Any]:
    """Tümör içi birinci derece öznitelikler ve dilim bazlı 2B GLCM.

    GLCM her dilimde yalnızca ROI kutusu üzerinde hesaplanır. Sonuç tam dilimle aynıdır, çünkü
    kuantizasyon ve komşuluk yalnızca maske içinde yapılır. Bu, Python döngüsünü hızlandırır.
    3B GLCM bu sürümde yoktur.
    """
    if maske.shape != hacim.hu.shape:
        raise ValueError("Maske ve CT boyutu eşleşmiyor.")
    if not maske.any():
        raise ValueError("Maske boş.")

    vokseller = hacim.hu[maske]
    sy, sx = hacim.piksel_mm
    voksel_hacmi = sy * sx * hacim.dilim_mm
    standart_sapma = float(vokseller.std())
    histogram, _ = np.histogram(
        np.clip(vokseller, *HU_ARALIK), bins=HISTOGRAM_KUTU, range=HU_ARALIK
    )
    olasilik = histogram / histogram.sum()
    olasilik = olasilik[olasilik > 0]
    birinci = {
        "voksel_sayisi": int(vokseller.size),
        "hacim_mm3": round(float(vokseller.size * voksel_hacmi), 2),
        "ortalama_hu": round(float(vokseller.mean()), 2),
        "std_hu": round(standart_sapma, 2),
        "medyan_hu": round(float(np.median(vokseller)), 2),
        "p10_hu": round(float(np.percentile(vokseller, 10)), 2),
        "p90_hu": round(float(np.percentile(vokseller, 90)), 2),
        "carpiklik": round(float(skew(vokseller)), 4) if standart_sapma > 0 else 0.0,
        "basiklik": round(float(kurtosis(vokseller)), 4) if standart_sapma > 0 else 0.0,
        "entropi_bit": round(float(-(olasilik * np.log2(olasilik)).sum()), 4),
    }

    glcm_listesi: list[dict[str, float]] = []
    for z in range(hacim.hu.shape[0]):
        m2 = maske[z]
        if int(m2.sum()) < 2:
            continue
        satir, sutun = _kutu(m2)
        try:
            glcm_listesi.append(glcm_ozellikleri(hacim.hu[z][satir, sutun], m2[satir, sutun]))
        except ValueError:
            continue
    glcm = None
    if glcm_listesi:
        glcm = {
            anahtar: round(float(np.mean([g[anahtar] for g in glcm_listesi])), 4)
            for anahtar in ("entropi", "homojenlik", "kontrast")
        }
    return {
        "birinci_derece": birinci,
        "glcm_2b_dilim_ortalamasi": glcm,
        "glcm_dilim_sayisi": len(glcm_listesi),
        "dilim_isi": dilim_isi_tablosu(hacim, maske),
        "not": (
            "Öznitelikler yalnızca tümör maskesi içinde hesaplanır. Görüntü ve SEG gerçek veriyle "
            "doğrulanmadan sonuç yorumlanmaz. Radyomik özellik tanımları IBSI'ye göre "
            "doğrulanacaktır."
        ),
    }
