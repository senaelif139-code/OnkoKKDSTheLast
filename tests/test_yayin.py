"""Yayın ayarları testleri: arama motorlarından gizleme ve temel güvenlik başlıkları."""

from __future__ import annotations


def test_pages_are_hidden_from_search_engines(client) -> None:  # type: ignore[no-untyped-def]
    response = client.get("/")
    assert response.status_code == 200
    assert "noindex" in response.headers["x-robots-tag"]


def test_robots_txt_disallows_all(client) -> None:  # type: ignore[no-untyped-def]
    response = client.get("/robots.txt")
    assert response.status_code == 200
    assert "Disallow: /" in response.text


def test_security_headers_are_set(client) -> None:  # type: ignore[no-untyped-def]
    response = client.get("/")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
