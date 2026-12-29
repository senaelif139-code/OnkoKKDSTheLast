"""Hekimin yüklediği kamu BT verisini işler: zip açma, güvenlik sınırları ve analiz.

Yalnızca kamu veri seti için kullanılır. Gerçek hasta verisi bu yolla yüklenmez
(bkz. docs/KARARLAR.md, 2026-12-21). Görüntüler geçici klasörde işlenir ve iş bitince silinir.
Sunucuda yalnızca özet sayılar saklanır.
"""

from __future__ import annotations

import tempfile
import zipfile
from pathlib import Path
from typing import Any, BinaryIO

import pydicom

from .analiz.goruntu import ct_serisi_yukle, doku_ozellikleri, seg_maskesi_yukle
from .analiz.isi_gorseli import isi_montaji_png

MAX_YUKLEME_BAYT = 1024**3  # yüklenen zip dosyasının en fazla boyutu (1 GB)
MAX_ACIK_BAYT = 3 * 1024**3  # zip açıldığında toplam boyut sınırı (3 GB)
MAX_DOSYA_SAYISI = 2000  # zip içindeki en fazla dosya sayısı
PARCA_BAYT = 1024 * 1024


class BtYuklemeHatasi(Exception):
    """Kullanıcıya gösterilebilecek, iç ayrıntı içermeyen hata."""


def yuklemeyi_kaydet(kaynak: BinaryIO, hedef: Path, ust_sinir: int = MAX_YUKLEME_BAYT) -> None:
    """Yüklenen dosyayı parça parça diske yazar. Sınır aşılırsa yazmayı keser."""
    toplam = 0
    with hedef.open("wb") as cikis:
        while parca := kaynak.read(PARCA_BAYT):
            toplam += len(parca)
            if toplam > ust_sinir:
                raise BtYuklemeHatasi("Dosya çok büyük. En fazla 1 GB yüklenebilir.")
            cikis.write(parca)
    if toplam == 0:
        raise BtYuklemeHatasi("Yüklenen dosya boş.")


def zip_guvenli_cikar(
    zip_yolu: Path,
    klasor: Path,
    *,
    max_dosya: int = MAX_DOSYA_SAYISI,
    max_acik: int = MAX_ACIK_BAYT,
) -> None:
    """Zip'i açar. Dosya yolu klasör dışına çıkarsa, çok fazla dosya varsa ya da boyut sınırı
    aşılırsa işlemi reddeder."""
    if not zipfile.is_zipfile(zip_yolu):
        raise BtYuklemeHatasi("Yüklenen dosya zip biçiminde değil.")
    kok = klasor.resolve()
    with zipfile.ZipFile(zip_yolu) as arsiv:
        uyeler = [uye for uye in arsiv.infolist() if not uye.is_dir()]
        if len(uyeler) > max_dosya:
            raise BtYuklemeHatasi(f"Zip içinde en fazla {max_dosya} dosya olabilir.")
        if sum(uye.file_size for uye in uyeler) > max_acik:
            raise BtYuklemeHatasi("Zip açıldığında boyut sınırı aşılıyor.")
        for uye in uyeler:
            ad = uye.filename.replace("\\", "/")
            if ad.startswith("/") or ".." in Path(ad).parts or Path(ad).is_absolute():
                raise BtYuklemeHatasi("Zip içinde güvenli olmayan bir dosya yolu var.")
            hedef = (kok / ad).resolve()
            if kok not in hedef.parents:
                raise BtYuklemeHatasi("Zip içinde güvenli olmayan bir dosya yolu var.")
            hedef.parent.mkdir(parents=True, exist_ok=True)
            kopyalanan = 0
            with arsiv.open(uye) as kaynak, hedef.open("wb") as cikis:
                while parca := kaynak.read(PARCA_BAYT):
                    kopyalanan += len(parca)
                    if kopyalanan > max_acik:
                        raise BtYuklemeHatasi("Zip açıldığında boyut sınırı aşılıyor.")
                    cikis.write(parca)


def _modaliteleri_ayir(klasor: Path) -> tuple[list[Path], list[Path]]:
    """Klasördeki .dcm dosyalarını CT ve SEG olarak ayırır. Diğer modaliteler yok sayılır."""
    ct_yollari: list[Path] = []
    seg_yollari: list[Path] = []
    for yol in sorted(klasor.rglob("*")):
        if not yol.is_file() or yol.suffix.lower() != ".dcm":
            continue
        try:
            ds = pydicom.dcmread(yol, stop_before_pixels=True)
        except Exception:  # noqa: BLE001 - bozuk dosya ayrıntısı kullanıcıya gösterilmez
            raise BtYuklemeHatasi("Zip içinde DICOM olarak okunamayan bir dosya var.") from None
        modalite = str(getattr(ds, "Modality", ""))
        if modalite == "CT":
            ct_yollari.append(yol)
        elif modalite == "SEG":
            seg_yollari.append(yol)
    return ct_yollari, seg_yollari


def bt_analiz_et(zip_yolu: Path, segment_adi: str) -> dict[str, Any]:
    """Zip'teki CT serisini ve SEG dosyasını okuyup doku özelliklerini hesaplar.

    Döner: segment adı, dilim sayısı, piksel ve dilim aralığı, doku özellikleri.
    """
    segment_adi = segment_adi.strip()
    if not segment_adi:
        raise BtYuklemeHatasi("Tümör segmentinin etiketini girin (ör. Tumor).")
    with tempfile.TemporaryDirectory(prefix="okkds_bt_") as gecici:
        klasor = Path(gecici)
        zip_guvenli_cikar(zip_yolu, klasor)
        ct_yollari, seg_yollari = _modaliteleri_ayir(klasor)
        if not ct_yollari:
            raise BtYuklemeHatasi("Zip içinde CT dosyası yok.")
        if len(seg_yollari) != 1:
            raise BtYuklemeHatasi("Zip içinde tam bir SEG (segmentasyon) dosyası olmalı.")
        try:
            hacim = ct_serisi_yukle(klasor)
            maske = seg_maskesi_yukle(hacim, seg_yollari[0], segment_adi)
            ozellikler = doku_ozellikleri(hacim, maske)
            isi_png = isi_montaji_png(hacim, maske)
        except ValueError as hata:
            raise BtYuklemeHatasi(str(hata)) from None
        except Exception:  # noqa: BLE001 - beklenmeyen görüntü hatası, ayrıntı gösterilmez
            raise BtYuklemeHatasi(
                "Görüntü işlenemedi. Dosyaları ve segment etiketini kontrol edin."
            ) from None
    return {
        "segment_adi": segment_adi,
        "dilim_sayisi": int(hacim.hu.shape[0]),
        "piksel_mm": f"{hacim.piksel_mm[0]:.3f} x {hacim.piksel_mm[1]:.3f}",
        "dilim_mm": float(hacim.dilim_mm),
        "ozellikler": ozellikler,
        "isi_png": isi_png,
    }
