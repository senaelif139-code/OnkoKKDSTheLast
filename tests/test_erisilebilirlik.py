"""Erişilebilirlik için yapısal kontroller (ekran okuyucu ve klavye).

Bu bir tam denetim değildir. Yalnızca sayfa yapısındaki yaygın hataları yakalar:
dil bilgisi, görsel alt metni, form etiketi, düğme ve bağlantı metni, başlık düzeni, tekil kimlik.
"""

from __future__ import annotations

from html.parser import HTMLParser

from fastapi.testclient import TestClient
from test_paylasim import _doktor, _hasta, _hasta_istemcisi

ATLANAN_GIRDILER = {"hidden", "submit", "button", "reset", "image"}


class Denetci(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sorunlar: list[str] = []
        self.html_lang = ""
        self.h1_sayisi = 0
        self.basliklar: list[int] = []
        self.idler: list[str] = []
        self.label_for: set[str] = set()
        self.label_derinlik = 0
        self.form_girdileri: list[tuple[str, dict[str, str], bool]] = []
        self.dugme_stack: list[tuple[dict[str, str], list[str]]] = []
        self.baglanti_stack: list[tuple[dict[str, str], list[str]]] = []

    def handle_starttag(self, tag, attrs):  # type: ignore[no-untyped-def]
        a = {k: (v or "") for k, v in attrs}
        if tag == "html":
            self.html_lang = a.get("lang", "")
        if "id" in a:
            self.idler.append(a["id"])
        if tag == "img" and "alt" not in a:
            self.sorunlar.append(f"img alt eksik: {a.get('src', '?')}")
        if tag == "label":
            self.label_derinlik += 1
            if "for" in a:
                self.label_for.add(a["for"])
        if tag in ("input", "select", "textarea"):
            tip = a.get("type", "text").lower() if tag == "input" else tag
            if tag == "input" and tip in ATLANAN_GIRDILER:
                if tip == "submit" and not a.get("value") and not a.get("aria-label"):
                    self.sorunlar.append("submit düğmesinin metni yok")
            else:
                etiketli = self.label_derinlik > 0 or "aria-label" in a or "aria-labelledby" in a
                self.form_girdileri.append((tip, a, etiketli))
        if tag == "h1":
            self.h1_sayisi += 1
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.basliklar.append(int(tag[1]))
        if tag == "button":
            self.dugme_stack.append((a, []))
        if tag == "a" and "href" in a:
            self.baglanti_stack.append((a, []))

    def handle_endtag(self, tag):  # type: ignore[no-untyped-def]
        if tag == "label" and self.label_derinlik > 0:
            self.label_derinlik -= 1
        if tag == "button" and self.dugme_stack:
            a, metin = self.dugme_stack.pop()
            if not "".join(metin).strip() and "aria-label" not in a:
                self.sorunlar.append("düğmenin metni yok")
        if tag == "a" and self.baglanti_stack:
            a, metin = self.baglanti_stack.pop()
            if not "".join(metin).strip() and "aria-label" not in a:
                self.sorunlar.append(f"bağlantının metni yok: {a.get('href')}")

    def handle_data(self, data):  # type: ignore[no-untyped-def]
        if self.dugme_stack:
            self.dugme_stack[-1][1].append(data)
        if self.baglanti_stack:
            self.baglanti_stack[-1][1].append(data)

    def sonuc(self) -> list[str]:
        sorunlar = list(self.sorunlar)
        if not self.html_lang:
            sorunlar.append("html lang özniteliği yok")
        if self.h1_sayisi != 1:
            sorunlar.append(f"sayfada {self.h1_sayisi} h1 var, 1 olmalı")
        for onceki, sonraki in zip(self.basliklar, self.basliklar[1:], strict=False):
            if sonraki > onceki + 1:
                sorunlar.append(f"başlık düzeyi atlanıyor: h{onceki} sonra h{sonraki}")
        for tip, a, etiketli in self.form_girdileri:
            if etiketli:
                continue
            if a.get("id") and a["id"] in self.label_for:
                continue
            sorunlar.append(f"form alanının etiketi yok: {tip} {a.get('name', '')}")
        tekrar = {i for i in self.idler if self.idler.count(i) > 1}
        if tekrar:
            sorunlar.append(f"tekrarlanan kimlik: {sorted(tekrar)}")
        return sorunlar


def _denetle(html: str) -> list[str]:
    denetci = Denetci()
    denetci.feed(html)
    denetci.close()
    return denetci.sonuc()


def test_denetci_gercekten_hata_yakalar() -> None:
    kotu = (
        "<html><body><img src='a.png'><input name='x'><button></button>"
        "<h1>a</h1><h3>b</h3></body></html>"
    )
    sorunlar = _denetle(kotu)
    assert any("img alt" in s for s in sorunlar)
    assert any("etiketi yok" in s for s in sorunlar)
    assert any("düğmenin metni yok" in s for s in sorunlar)
    assert any("atlanıyor" in s for s in sorunlar)
    assert any("lang" in s for s in sorunlar)


def test_herkese_acik_sayfalar_erisilebilirlik_kurallarina_uyar(client: TestClient) -> None:
    for yol in ("/", "/sonuclar", "/kvkk", "/doktor/giris", "/hasta/giris"):
        response = client.get(yol)
        assert response.status_code == 200, yol
        assert _denetle(response.text) == [], yol


def test_hekim_sayfalari_erisilebilirlik_kurallarina_uyar(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "erisim1@ornek.com")
    hasta_id = _hasta(doktor, "Erişim Hastası")
    for yol in ("/doktor/hastalar", f"/doktor/hasta/{hasta_id}", "/doktor/veri-yukle"):
        response = doktor.get(yol)
        assert response.status_code == 200, yol
        assert _denetle(response.text) == [], yol


def test_hasta_sayfalari_erisilebilirlik_kurallarina_uyar(make_app):  # type: ignore[no-untyped-def]
    app = make_app()
    doktor = _doktor(app, "erisim2@ornek.com")
    hasta_id = _hasta(doktor, "Erişim Hasta İki")
    hasta = _hasta_istemcisi(app, doktor, hasta_id)
    for yol in ("/hasta/panel", "/hasta/bilgi"):
        response = hasta.get(yol)
        assert response.status_code == 200, yol
        assert _denetle(response.text) == [], yol
