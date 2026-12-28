"""Uygulama ayarları. Değerler OKKDS_ önekli ortam değişkenlerinden veya .env dosyasından okunur."""

from __future__ import annotations

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# Geliştirme varsayılanları. Üretimde bunlar kullanılamaz (validate_settings kontrol eder).
DEV_SECRET_KEY = "gelistirme-icin-degistirin-en-az-32-karakter"
DEV_CODE_HMAC_KEY = "gelistirme-hmac-anahtari-en-az-32-karakter"
MIN_SECRET_LEN = 32
# İlk hekim kurulum sayfası bu uzunluktan kısa bir kodla açılmaz.
KURULUM_KODU_MIN_LEN = 16


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OKKDS_", env_file=".env", extra="ignore")

    environment: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "sqlite:///./data/onkokkds.db"
    # Oturum imzası için gizli anahtar.
    secret_key: str = DEV_SECRET_KEY
    # Erişim kodlarının aranabilir karması için HMAC anahtarı.
    code_hmac_key: str = DEV_CODE_HMAC_KEY
    # Şifreli saklama için Fernet anahtarı. Boşsa secret_key'den türetilir (yalnızca geliştirme).
    fernet_key: str | None = None
    access_code_ttl_days: int = 90
    session_max_age_seconds: int = 7200
    login_max_attempts: int = 5
    login_window_seconds: int = 900
    # Kamu klinik CSV'si (yalnızca kamu veri seti). Boşsa kamu vaka sayfaları devre dışı kalır.
    kamu_klinik_csv: str = "data/raw/klinik.csv"
    # Demo analizinin çıktı klasörü (analiz.json ve rapor.html).
    sonuc_dizini: str = "results"
    # İlk hekim hesabını siteden açmak için kod. Boşsa ya da kısaysa kurulum sayfası kapalıdır.
    kurulum_kodu: str = ""


def validate_settings(settings: Settings) -> None:
    """Üretim ortamında zayıf ya da eksik anahtarlarla başlamayı engeller."""
    if settings.environment != "prod":
        return

    problems: list[str] = []
    for name, value, default in (
        ("OKKDS_SECRET_KEY", settings.secret_key, DEV_SECRET_KEY),
        ("OKKDS_CODE_HMAC_KEY", settings.code_hmac_key, DEV_CODE_HMAC_KEY),
    ):
        if value == default or len(value) < MIN_SECRET_LEN:
            problems.append(
                f"{name} en az {MIN_SECRET_LEN} karakter ve varsayılan olmayan bir değer olmalı"
            )
    if not settings.fernet_key:
        problems.append("OKKDS_FERNET_KEY tanımlanmalı")

    if problems:
        raise RuntimeError("Üretim ayarları eksik: " + "; ".join(problems))
