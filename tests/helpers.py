"""Test yardımcıları: HTML'den CSRF belirtecini ve gösterilen erişim kodunu okur."""

from __future__ import annotations

import csv
import io
import re

_CSRF_RE = re.compile(r'name="csrf_token" value="([^"]+)"')
_KOD_RE = re.compile(r'<code id="kod">(OKKDS-[A-HJ-NP-Z2-9]{6})</code>')


def csrf(html: str) -> str:
    match = _CSRF_RE.search(html)
    assert match, "Sayfada CSRF belirteci yok"
    return match.group(1)


def shown_code(html: str) -> str:
    match = _KOD_RE.search(html)
    assert match, "Sayfada erişim kodu yok"
    return match.group(1)


# --- Sentetik kamu CSV'si (gerçek hasta verisi değildir) ----------------------

# Kaynak dosyanın 40 sütun adı, gerçek sırasıyla (yalnızca sütun adları).
GERCEK_BASLIKLAR = [
    "Case ID", "Patient affiliation", "Age at Histological Diagnosis", "Weight (lbs)",
    "Gender", "Ethnicity", "Smoking status", "Pack Years", "Quit Smoking Year", "%GG",
    "Tumor Location (choice=RUL)", "Tumor Location (choice=RML)", "Tumor Location (choice=RLL)",
    "Tumor Location (choice=LUL)", "Tumor Location (choice=LLL)",
    "Tumor Location (choice=L Lingula)", "Tumor Location (choice=Unknown)",
    "Histology ", "Pathological T stage", "Pathological N stage", "Pathological M stage",
    "Histopathological Grade", "Lymphovascular invasion",
    "Pleural invasion (elastic, visceral, or parietal)",
    "EGFR mutation status", "KRAS mutation status", "ALK translocation status",
    "Adjuvant Treatment", "Chemotherapy", "Radiation", "Recurrence", "Recurrence Location",
    "Date of Recurrence", "Date of Last Known Alive", "Survival Status", "Date of Death",
    "Time to Death (days)", "CT Date", "Days between CT and surgery", "PET Date",
]  # fmt: skip


def baslik_satiri(basliklar: list[str] | None = None) -> str:
    """Kaynak dosyadaki biçimi üretir: satır dış tırnakta, iç tırnaklar çiftlenmiş."""
    ic = io.StringIO()
    csv.writer(ic, lineterminator="").writerow(basliklar or GERCEK_BASLIKLAR)
    return '"' + ic.getvalue().replace('"', '""') + '"'


def satir_metni(alanlar: dict[str, str]) -> str:
    deger = [alanlar.get(ad, "") for ad in GERCEK_BASLIKLAR]
    ic = io.StringIO()
    csv.writer(ic, lineterminator="").writerow(deger)
    return ic.getvalue()


def kamu_csv(satirlar: list[str], basliklar: list[str] | None = None) -> str:
    return "\r\n".join([baslik_satiri(basliklar), *satirlar]) + "\r\n"


def vaka_satiri(
    hasta_no: str,
    histoloji: str = "Adenocarcinoma",
    egfr: str = "Mutant",
    kras: str = "Wildtype",
    alk: str = "Wildtype",
    durum: str = "Alive",
    cinsiyet: str = "Male",
    sigara: str = "Former",
    yas: str = "60",
) -> str:
    return satir_metni(
        {
            "Case ID": hasta_no,
            "Patient affiliation": "VA",
            "Age at Histological Diagnosis": yas,
            "Weight (lbs)": "150",
            "Gender": cinsiyet,
            "Smoking status": sigara,
            "Histology ": histoloji,
            "EGFR mutation status": egfr,
            "KRAS mutation status": kras,
            "ALK translocation status": alk,
            "Survival Status": durum,
            "CT Date": "1/2/2000",
        }
    )
