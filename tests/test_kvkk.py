"""KVKK aydınlatma sayfası: herkese açık, taslak olarak işaretli, her sayfada bağlantısı var."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_kvkk_sayfasi_herkese_aciktir(client: TestClient) -> None:
    response = client.get("/kvkk")
    assert response.status_code == 200
    assert "KVKK aydınlatma metni" in response.text


def test_kvkk_sayfasi_taslak_oldugunu_soyler(client: TestClient) -> None:
    response = client.get("/kvkk")
    assert "Bu metin taslaktır" in response.text
    # Karar bekleyen yerler köşeli parantezle işaretlenir.
    assert "[Hukuki sebep" in response.text


def test_kvkk_sayfasi_gercek_hasta_verisi_uyarisi_icerir(client: TestClient) -> None:
    response = client.get("/kvkk")
    assert "Gerçek hasta verisi girilmez" in response.text


def test_her_sayfanin_altinda_kvkk_baglantisi_var(client: TestClient) -> None:
    for yol in ("/", "/sonuclar"):
        response = client.get(yol)
        assert response.status_code == 200
        assert 'href="/kvkk"' in response.text, yol
