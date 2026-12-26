"""Parola, erişim kodu ve anahtar işlemleri.

Erişim kodu biçimi: OKKDS-XXXXXX. Gövdede 32 karakterlik alfabe kullanılır.
Alfabede 0, O, 1 ve I yoktur; bu karakterler okunurken karıştığı için çıkarılmıştır.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet

CODE_PREFIX = "OKKDS-"
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 24 harf + 8 rakam = 32
CODE_BODY_LEN = 6
MASKED_CODE = "OKKDS-••••••"

_CODE_RE = re.compile(rf"{CODE_PREFIX}[{CODE_ALPHABET}]{{{CODE_BODY_LEN}}}")
_hasher = PasswordHasher()
# Kullanıcı bulunamadığında da aynı süre harcanması için kullanılır (zamanlama saldırısını azaltır).
DUMMY_HASH = _hasher.hash("zamanlama-esitleme-icin-rastgele-metin")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def generate_access_code() -> str:
    body = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_BODY_LEN))
    return CODE_PREFIX + body


def normalize_code(raw: str) -> str:
    """Boşlukları siler, büyük harfe çevirir. Önek yoksa ekler."""
    cleaned = "".join(raw.split()).upper()
    if len(cleaned) == CODE_BODY_LEN:
        cleaned = CODE_PREFIX + cleaned
    return cleaned


def is_well_formed(code: str) -> bool:
    return _CODE_RE.fullmatch(code) is not None


def lookup_hash(code: str, key: str) -> str:
    message = normalize_code(code).encode("utf-8")
    return hmac.new(key.encode("utf-8"), message, hashlib.sha256).hexdigest()


def make_fernet(fernet_key: str | None, secret_key: str) -> Fernet:
    """Fernet anahtarı varsa onu kullanır. Yoksa secret_key'den türetir (yalnızca geliştirme)."""
    if fernet_key:
        return Fernet(fernet_key.encode("ascii"))
    digest = hashlib.sha256(b"fernet:" + secret_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))
