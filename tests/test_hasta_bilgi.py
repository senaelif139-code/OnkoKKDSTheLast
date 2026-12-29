"""Hasta portalındaki genel yan etki bilgi sayfaları."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient
from test_paylasim import _doktor, _hasta, _hasta_istemcisi

from onkokkds.hasta_bilgi import ACIL_NOT, GENEL_UYARI, KONULAR

SLUGLAR = ("ishal", "kabizlik", "yorgunluk", "doku-dokuntusu")
DOZ_DESENI = re.compile(r"\d\s*(mg|mcg|ml)\b", re.IGNORECASE)


def test_giris_yapmamis_hasta_bilgi_sayfasina_giremez(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    anonim = TestClient(app, follow_redirects=False)
    response = anonim.get("/hasta/bilgi")
    assert response.headers.get("location") == "/hasta/giris"


def test_liste_dort_konuyu_ve_acil_notu_gosterir(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "bilgi1@ornek.com")
    hasta_id = _hasta(doktor)
    hasta = _hasta_istemcisi(app, doktor, hasta_id)

    response = hasta.get("/hasta/bilgi")
    assert response.status_code == 200
    for baslik in ("İshal", "Kabızlık", "Yorgunluk", "Cilt döküntüsü"):
        assert baslik in response.text
    assert "112" in response.text
    assert "tanı koymaz" in response.text


def test_her_konu_sayfasi_uyari_ve_acil_not_icerir(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "bilgi2@ornek.com")
    hasta_id = _hasta(doktor)
    hasta = _hasta_istemcisi(app, doktor, hasta_id)

    for slug in SLUGLAR:
        response = hasta.get(f"/hasta/bilgi/{slug}")
        assert response.status_code == 200, slug
        assert "Hemen hekiminize haber verin" in response.text, slug
        assert "112" in response.text, slug
        assert "tanı koymaz" in response.text, slug


def test_bilinmeyen_konu_404_doner(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "bilgi3@ornek.com")
    hasta_id = _hasta(doktor)
    hasta = _hasta_istemcisi(app, doktor, hasta_id)

    response = hasta.get("/hasta/bilgi/olmayan-konu")
    assert response.status_code == 404


def test_panelde_bilgi_sayfalarina_baglanti_var(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "bilgi4@ornek.com")
    hasta_id = _hasta(doktor)
    hasta = _hasta_istemcisi(app, doktor, hasta_id)

    panel = hasta.get("/hasta/panel")
    assert 'href="/hasta/bilgi"' in panel.text


def test_metinlerde_doz_veya_miktar_yok():
    metinler = [ACIL_NOT, GENEL_UYARI]
    for konu in KONULAR:
        metinler.append(konu.ne_demek)
        metinler.extend(konu.hemen_haber_ver)
        metinler.extend(konu.genel_notlar)
    for metin in metinler:
        assert DOZ_DESENI.search(metin) is None, metin


def test_konu_kodlari_benzersiz():
    kodlar = [konu.slug for konu in KONULAR]
    assert len(kodlar) == len(set(kodlar))
    assert set(SLUGLAR) == set(kodlar)
