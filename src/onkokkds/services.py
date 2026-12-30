"""İş kuralları: hekim hesabı, hasta kaydı, erişim kodu yaşam döngüsü ve denetim günlüğü.

Web katmanı bu fonksiyonları çağırır. Kod üretimi, karma ve şifreleme security.py içindedir.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import (
    AccessCode,
    AuditLog,
    BtIsiGorseli,
    BtSonucu,
    Doctor,
    KlinikOlcum,
    MolekulerBulgu,
    Patient,
    PaylasilanSonuc,
    utcnow,
)
from .security import (
    DUMMY_HASH,
    generate_access_code,
    hash_password,
    is_well_formed,
    lookup_hash,
    normalize_code,
    verify_password,
)

PASSWORD_MIN_LEN = 12
DISPLAY_NAME_MIN_LEN = 2
DISPLAY_NAME_MAX_LEN = 60
_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
# Beş ya da daha fazla ardışık rakam kimlik, telefon
# veya hesap numarası olabilir. Takma adda kabul edilmez.
_LONG_DIGITS_RE = re.compile(r"\d{5,}")


class DomainError(Exception):
    """Kullanıcıya gösterilebilecek iş kuralı hatası."""


def as_utc(value: datetime) -> datetime:
    """Veritabanındaki zamanı UTC'ye çevirir. Saat dilimsiz değerler UTC kabul edilir (SQLite)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass(frozen=True)
class CodeVault:
    """Erişim kodu işlemleri: aranabilir HMAC karması ve Fernet ile şifreli saklama."""

    hmac_key: str
    fernet: Fernet
    ttl_days: int

    def lookup(self, code: str) -> str:
        return lookup_hash(code, self.hmac_key)

    def seal(self, code: str) -> str:
        return self.fernet.encrypt(code.encode("utf-8")).decode("ascii")

    def unseal(self, token: str) -> str:
        return self.fernet.decrypt(token.encode("ascii")).decode("utf-8")


def audit(db: Session, actor: str, action: str, target: str, detail: str | None = None) -> None:
    db.add(AuditLog(at=utcnow(), actor=actor, action=action, target=target, detail=detail))


# --- Hekim hesapları -------------------------------------------------------


def _normalize_email(raw: str) -> str:
    return raw.strip().lower()


def register_doctor(db: Session, email: str, name: str, password: str) -> Doctor:
    email = _normalize_email(email)
    if len(email) > 254 or not _EMAIL_RE.fullmatch(email):
        raise DomainError("Geçerli bir e-posta adresi girin.")

    name = " ".join(name.split())
    if not name or len(name) > 120:
        raise DomainError("Ad soyad 1 ile 120 karakter arasında olmalı.")

    if len(password) < PASSWORD_MIN_LEN:
        raise DomainError(f"Parola en az {PASSWORD_MIN_LEN} karakter olmalı.")

    if db.scalar(select(Doctor.id).where(Doctor.email == email)) is not None:
        raise DomainError("Bu e-posta ile kayıtlı bir hesap var.")

    doctor = Doctor(
        email=email,
        name=name,
        password_hash=hash_password(password),
        created_at=utcnow(),
    )
    db.add(doctor)
    db.flush()
    audit(db, "sistem", "doktor_kayit", f"doktor:{doctor.id}")
    db.commit()
    return doctor


def authenticate_doctor(db: Session, email: str, password: str) -> Doctor | None:
    doctor = db.scalar(select(Doctor).where(Doctor.email == _normalize_email(email)))
    if doctor is None:
        # Hesap yoksa da aynı süre harcanır. Böylece hangi e-postanın kayıtlı olduğu anlaşılmaz.
        verify_password(DUMMY_HASH, password)
        return None
    if not verify_password(doctor.password_hash, password):
        return None
    audit(db, f"doktor:{doctor.id}", "doktor_giris", f"doktor:{doctor.id}")
    db.commit()
    return doctor


# --- Hastalar ve erişim kodları --------------------------------------------


def clean_display_name(raw: str) -> str:
    name = " ".join(raw.split())
    if not DISPLAY_NAME_MIN_LEN <= len(name) <= DISPLAY_NAME_MAX_LEN:
        raise DomainError(
            f"Takma ad {DISPLAY_NAME_MIN_LEN} ile {DISPLAY_NAME_MAX_LEN} karakter arasında olmalı."
        )
    if _LONG_DIGITS_RE.search(name):
        raise DomainError(
            "Takma ad kimlik, telefon veya hesap numarası gibi uzun rakam dizisi içermemeli."
        )
    return name


def _is_usable(code: AccessCode) -> bool:
    return (not code.revoked) and as_utc(code.expires_at) > utcnow()


def _issue_code(db: Session, vault: CodeVault, patient: Patient) -> str:
    code = generate_access_code()
    now = utcnow()
    db.add(
        AccessCode(
            patient_id=patient.id,
            lookup_hash=vault.lookup(code),
            code_encrypted=vault.seal(code),
            created_at=now,
            expires_at=now + timedelta(days=vault.ttl_days),
            revoked=False,
        )
    )
    db.flush()
    return code


def create_patient(db: Session, vault: CodeVault, doctor: Doctor, display_name: str) -> Patient:
    name = clean_display_name(display_name)
    patient = Patient(doctor_id=doctor.id, display_name=name, created_at=utcnow())
    db.add(patient)
    db.flush()
    _issue_code(db, vault, patient)
    audit(db, f"doktor:{doctor.id}", "hasta_olustur", f"hasta:{patient.id}")
    audit(db, f"doktor:{doctor.id}", "kod_uretildi", f"hasta:{patient.id}")
    db.commit()
    return patient


def list_patients(db: Session, doctor: Doctor) -> list[Patient]:
    statement = (
        select(Patient)
        .where(Patient.doctor_id == doctor.id)
        .order_by(Patient.created_at.desc(), Patient.id.desc())
    )
    return list(db.scalars(statement).all())


def get_patient_for_doctor(db: Session, doctor: Doctor, patient_id: int) -> Patient | None:
    """Yalnızca bu hekime ait hastayı döner. Başka hekimin hastası için None döner."""
    return db.scalar(
        select(Patient).where(Patient.id == patient_id, Patient.doctor_id == doctor.id)
    )


def delete_patient(db: Session, doctor: Doctor, patient: Patient) -> None:
    """Hastayı ve ona bağlı tüm kayıtları kalıcı olarak siler.

    Silinenler: erişim kodları, BT özetleri, BT ısı görselleri, EKG ve kan ölçümleri,
    histoloji ve moleküler bulgular, hasta paneline açılan sonuçlar.
    Denetim günlüğüne yalnızca silme olayı yazılır, hasta adı yazılmaz.
    """
    patient_id = patient.id
    bt_ids = list(db.scalars(select(BtSonucu.id).where(BtSonucu.patient_id == patient_id)).all())
    if bt_ids:
        db.execute(delete(BtIsiGorseli).where(BtIsiGorseli.bt_sonucu_id.in_(bt_ids)))
    for model in (BtSonucu, KlinikOlcum, MolekulerBulgu, PaylasilanSonuc, AccessCode):
        db.execute(delete(model).where(model.patient_id == patient_id))
    db.delete(patient)
    audit(db, f"doktor:{doctor.id}", "hasta_sil", f"hasta:{patient_id}")
    db.commit()


def active_code(db: Session, patient: Patient) -> AccessCode | None:
    codes = db.scalars(
        select(AccessCode)
        .where(AccessCode.patient_id == patient.id, AccessCode.revoked.is_(False))
        .order_by(AccessCode.id.desc())
    ).all()
    now = utcnow()
    return next((code for code in codes if as_utc(code.expires_at) > now), None)


def reveal_active_code(db: Session, vault: CodeVault, doctor: Doctor, patient: Patient) -> str:
    code_row = active_code(db, patient)
    if code_row is None:
        raise DomainError("Bu hastanın aktif erişim kodu yok. Yeni kod üretin.")
    code = vault.unseal(code_row.code_encrypted)
    audit(db, f"doktor:{doctor.id}", "kod_goster", f"hasta:{patient.id}")
    db.commit()
    return code


def reissue_code(db: Session, vault: CodeVault, doctor: Doctor, patient: Patient) -> str:
    """Hastanın bütün açık kodlarını iptal eder ve yeni kod üretir."""
    old_codes = db.scalars(
        select(AccessCode).where(AccessCode.patient_id == patient.id, AccessCode.revoked.is_(False))
    ).all()
    for old in old_codes:
        old.revoked = True
    db.flush()
    code = _issue_code(db, vault, patient)
    audit(db, f"doktor:{doctor.id}", "kod_yenilendi", f"hasta:{patient.id}")
    db.commit()
    return code


def authenticate_access_code(db: Session, vault: CodeVault, raw: str) -> AccessCode | None:
    code = normalize_code(raw)
    if not is_well_formed(code):
        return None
    code_row = db.scalar(select(AccessCode).where(AccessCode.lookup_hash == vault.lookup(code)))
    if code_row is None or not _is_usable(code_row):
        return None
    audit(db, f"kod:{code_row.id}", "hasta_giris", f"hasta:{code_row.patient_id}")
    db.commit()
    return code_row


def active_access_code_by_id(db: Session, access_code_id: int) -> AccessCode | None:
    """Oturumdaki kodu her istekte yeniden kontrol eder. İptal anında etkili olur."""
    code_row = db.get(AccessCode, access_code_id)
    if code_row is None or not _is_usable(code_row):
        return None
    return code_row
