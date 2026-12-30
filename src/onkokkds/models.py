"""Veri modeli: hekim, hasta (takma ad), erişim kodu ve denetim günlüğü.

Gerçek hasta kimliği bu tablolarda tutulmaz. Hasta adı bir takma addır.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    patients: Mapped[list[Patient]] = relationship(back_populates="doctor")


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    display_name: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    doctor: Mapped[Doctor] = relationship(back_populates="patients")
    codes: Mapped[list[AccessCode]] = relationship(back_populates="patient")


class AccessCode(Base):
    __tablename__ = "access_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    # HMAC-SHA256 karması. Düz kod veritabanında yer almaz.
    lookup_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # Hekimin kodu yeniden görebilmesi için Fernet ile şifreli saklanan kod.
    code_encrypted: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)

    patient: Mapped[Patient] = relationship(back_populates="codes")


class AuditLog(Base):
    """Hasta verisine ve erişim koduna dokunan her işlemin kaydı."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    actor: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(120))
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)


class HekimKarari(Base):
    """Hekimin bir kural önerisi hakkındaki kararı. Karar hekime aittir, sistem öneri üretir."""

    __tablename__ = "hekim_kararlari"

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    # Kamu veri setindeki vaka kimliği (ör. R01-003). Hasta kimliği değildir.
    vaka_no: Mapped[str] = mapped_column(String(20), index=True)
    kural_id: Mapped[str] = mapped_column(String(40))
    karar: Mapped[str] = mapped_column(String(10))  # kabul | reddet | ertele
    not_metni: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BtSonucu(Base):
    """Bir hastaya yüklenen BT'den çıkarılan özet sayılar. Görüntünün kendisi saklanmaz."""

    __tablename__ = "bt_sonuclari"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    segment_adi: Mapped[str] = mapped_column(String(60))
    dilim_sayisi: Mapped[int]
    piksel_mm: Mapped[str] = mapped_column(String(40))
    dilim_mm: Mapped[float]
    ozellikler_json: Mapped[str] = mapped_column(Text)


class KlinikOlcum(Base):
    """Yalnızca test hastalarına girilen EKG ve kan değeri. Gerçek hasta verisi girilmez."""

    __tablename__ = "klinik_olcumleri"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    olcum_turu: Mapped[str] = mapped_column(String(10))  # ekg | kan
    alan: Mapped[str] = mapped_column(String(40))
    deger: Mapped[float]
    birim: Mapped[str] = mapped_column(String(12))


class MolekulerBulgu(Base):
    """Hekimin girdiği histoloji ve moleküler bulgu. Yalnızca test hastası; tanı değildir."""

    __tablename__ = "molekuler_bulgular"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    alan: Mapped[str] = mapped_column(String(20))  # Histoloji | EGFR | ALK | KRAS
    deger: Mapped[str] = mapped_column(String(30))


class PaylasilanSonuc(Base):
    """Hekimin bir sonucu hasta paneline açması. Kayıt yoksa sonuç hastaya gösterilmez."""

    __tablename__ = "paylasilan_sonuclar"
    __table_args__ = (UniqueConstraint("patient_id", "kaynak", "kaynak_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"))
    kaynak: Mapped[str] = mapped_column(String(10))  # olcum | bt
    kaynak_id: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BtIsiGorseli(Base):
    """BT özetinin tümör dilimleri ısı görseli (PNG). Yalnızca ilgili hekim görebilir."""

    __tablename__ = "bt_isi_gorselleri"

    id: Mapped[int] = mapped_column(primary_key=True)
    bt_sonucu_id: Mapped[int] = mapped_column(
        ForeignKey("bt_sonuclari.id"), unique=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    png: Mapped[bytes] = mapped_column(LargeBinary)
