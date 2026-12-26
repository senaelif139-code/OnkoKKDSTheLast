"""Ortak test kurulumu. Her test kendi geçici veritabanı dosyasını kullanır."""

from __future__ import annotations

import itertools
from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from onkokkds.app import create_app
from onkokkds.config import Settings


@pytest.fixture
def make_app(tmp_path) -> Callable[..., FastAPI]:  # type: ignore[no-untyped-def]
    counter = itertools.count()

    def _make(**overrides: object) -> FastAPI:
        index = next(counter)
        values: dict[str, object] = {
            "environment": "test",
            "database_url": f"sqlite:///{tmp_path / f'veri{index}.db'}",
            "secret_key": "s" * 40,
            "code_hmac_key": "h" * 40,
        }
        values.update(overrides)
        return create_app(Settings(_env_file=None, **values))  # type: ignore[arg-type]

    return _make


@pytest.fixture
def app(make_app):  # type: ignore[no-untyped-def]
    return make_app()


@pytest.fixture
def client(app):  # type: ignore[no-untyped-def]
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def new_client(app):  # type: ignore[no-untyped-def]
    """Ayrı çerez deposu olan yeni istemci. Hekim ve hasta oturumlarını ayırmak için kullanılır."""

    def _make() -> TestClient:
        return TestClient(app, follow_redirects=False)

    return _make
