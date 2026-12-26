"""Güvenlik ve kural birimi testleri. Ağ ya da web sunucusu gerekmez."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from onkokkds.config import Settings, validate_settings
from onkokkds.ratelimit import RateLimiter
from onkokkds.security import (
    CODE_ALPHABET,
    CODE_PREFIX,
    generate_access_code,
    hash_password,
    is_well_formed,
    lookup_hash,
    make_fernet,
    normalize_code,
    verify_password,
)
from onkokkds.services import CodeVault, DomainError, clean_display_name


def test_alphabet_has_32_unique_symbols_without_ambiguous_ones() -> None:
    assert len(CODE_ALPHABET) == 32
    assert len(set(CODE_ALPHABET)) == 32
    for ambiguous in "0O1I":
        assert ambiguous not in CODE_ALPHABET


def test_generated_codes_are_well_formed_and_unambiguous() -> None:
    codes = {generate_access_code() for _ in range(500)}
    assert len(codes) == 500
    for code in codes:
        assert code.startswith(CODE_PREFIX)
        assert len(code) == len(CODE_PREFIX) + 6
        assert is_well_formed(code)
        assert not set(code[len(CODE_PREFIX) :]) & set("0O1I")


def test_normalize_accepts_case_spaces_and_bare_body() -> None:
    assert normalize_code("  okkds-abc234 ") == "OKKDS-ABC234"
    assert normalize_code("abc234") == "OKKDS-ABC234"
    assert is_well_formed(normalize_code("abc 234"))


@pytest.mark.parametrize(
    "bad",
    ["", "OKKDS-", "OKKDS-ABC23", "OKKDS-ABC2340", "OKKDS-ABC0O1", "XXXX-ABC234", "OKKDS-ABC23I"],
)
def test_malformed_codes_are_rejected(bad: str) -> None:
    assert not is_well_formed(normalize_code(bad))


def test_lookup_hash_depends_on_key_and_ignores_formatting() -> None:
    code = "OKKDS-ABC234"
    digest = lookup_hash(code, "k" * 40)
    assert lookup_hash("okkds-abc 234", "k" * 40) == digest
    assert lookup_hash(code, "j" * 40) != digest
    assert len(digest) == 64
    assert code not in digest


def test_password_hash_roundtrip() -> None:
    stored = hash_password("cok-guclu-parola-2026")
    assert verify_password(stored, "cok-guclu-parola-2026")
    assert not verify_password(stored, "yanlis-parola-deneme")
    assert not verify_password("bozuk-hash", "herhangi-bir-parola")


def test_codes_are_encrypted_at_rest_and_recoverable() -> None:
    vault = CodeVault(hmac_key="h" * 40, fernet=make_fernet(None, "s" * 40), ttl_days=90)
    token = vault.seal("OKKDS-ABC234")
    assert "OKKDS-ABC234" not in token
    assert vault.unseal(token) == "OKKDS-ABC234"


def test_prod_refuses_default_or_missing_keys() -> None:
    weak = Settings(_env_file=None, environment="prod")
    with pytest.raises(RuntimeError):
        validate_settings(weak)

    missing_fernet = Settings(
        _env_file=None,
        environment="prod",
        secret_key="a" * 40,
        code_hmac_key="b" * 40,
    )
    with pytest.raises(RuntimeError, match="OKKDS_FERNET_KEY"):
        validate_settings(missing_fernet)

    strong = Settings(
        _env_file=None,
        environment="prod",
        secret_key="a" * 40,
        code_hmac_key="b" * 40,
        fernet_key=Fernet.generate_key().decode("ascii"),
    )
    validate_settings(strong)


def test_display_name_rules() -> None:
    assert clean_display_name("  Hasta   Alfa ") == "Hasta Alfa"
    assert clean_display_name("Hasta 42") == "Hasta 42"
    with pytest.raises(DomainError):
        clean_display_name("A")
    with pytest.raises(DomainError):
        clean_display_name("x" * 61)
    with pytest.raises(DomainError, match="uzun rakam"):
        clean_display_name("TC 12345678901")


def test_rate_limiter_allows_then_blocks_then_recovers() -> None:
    now = [0.0]
    limiter = RateLimiter(max_hits=3, window_seconds=60, clock=lambda: now[0])
    assert [limiter.hit("ip-1") for _ in range(3)] == [True, True, True]
    assert limiter.hit("ip-1") is False
    assert limiter.hit("ip-2") is True
    now[0] = 61.0
    assert limiter.hit("ip-1") is True
