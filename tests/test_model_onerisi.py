"""EGFR model önerisi: yalnızca eşleşen kamu vakasına verilir, hekim kararıyla kaydedilir.

Kamu veri seti vakalarıdır, hasta verisi değildir. Öneri üretilen tahminler önceden
hesaplanmış bir dosyadan okunur; web uygulaması sklearn yüklemez.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from helpers import csrf, kamu_csv, vaka_satiri
from sqlalchemy import select

from onkokkds import kamu
from onkokkds.analiz.kural_motoru import Oneri
from onkokkds.klinik_veri import KlinikKayit
from onkokkds.models import HekimKarari
from onkokkds.services import register_doctor

PAROLA = "cok-guclu-parola-2026"
MODEL_YOLU = Path(kamu.__file__).parent / "analiz" / "model_onerisi.json"


def _sahte_veri(monkeypatch: pytest.MonkeyPatch, satir: dict[str, object]) -> None:
    veri = {
        "surum": 1,
        "n": 1,
        "pozitif": 1,
        "negatif": 0,
        "auc": 0.7232,
        "esik": 0.5,
        "duyarlilik": 0.558,
        "ozgulluk": 0.743,
        "vakalar": [satir],
    }
    monkeypatch.setattr(kamu, "_model_onerisi_verisi", lambda: veri)


def _kayit(**alanlar: object) -> KlinikKayit:
    temel: dict[str, object] = {
        "hasta_no": "R01-001",
        "merkez": "VA",
        "yas": 60,
        "cinsiyet": "Female",
        "sigara": "Nonsmoker",
        "kilo_lb": None,
        "histoloji": "Adenocarcinoma",
        "egfr": "Mutant",
        "kras": "Wildtype",
        "alk": "Wildtype",
        "t_evre": None,
        "n_evre": None,
        "m_evre": None,
        "nuks": None,
        "durum": "yasiyor",
        "olum_gunu": None,
        "ct_tarihi": None,
    }
    temel.update(alanlar)
    return KlinikKayit(**temel)  # type: ignore[arg-type]


def _eslesen_satir(**degisen: object) -> dict[str, object]:
    satir: dict[str, object] = {
        "hasta_no": "R01-001",
        "yas": 60,
        "cinsiyet": "Female",
        "sigara": "Nonsmoker",
        "egfr_gercek": "pozitif",
        "model_tahmini": "pozitif",
    }
    satir.update(degisen)
    return satir


# --- Veri dosyası ------------------------------------------------------------


def test_model_dosyasi_beklenen_sayilari_tasir() -> None:
    veri = json.loads(MODEL_YOLU.read_text(encoding="utf-8"))
    assert veri["n"] == 152
    assert veri["pozitif"] == 43
    assert veri["negatif"] == 109
    assert len(veri["vakalar"]) == 152
    assert veri["auc"] == pytest.approx(0.7232)
    assert veri["karisiklik"] == {"tp": 24, "fn": 19, "fp": 28, "tn": 81}
    for satir in veri["vakalar"]:
        assert set(satir) == {
            "hasta_no",
            "yas",
            "cinsiyet",
            "sigara",
            "egfr_gercek",
            "model_tahmini",
        }
        assert satir["model_tahmini"] in {"pozitif", "negatif"}


# --- Eşleşme koruması --------------------------------------------------------


def test_bilinmeyen_vaka_icin_oneri_yok() -> None:
    assert kamu.model_onerisi_bul(_kayit(hasta_no="YOK-999")) is None


def test_eslesen_vakaya_arastirma_onerisi_verilir(monkeypatch: pytest.MonkeyPatch) -> None:
    _sahte_veri(monkeypatch, _eslesen_satir())
    oneri = kamu.model_onerisi_bul(_kayit())
    assert isinstance(oneri, Oneri)
    assert oneri.kural_id == "model_egfr"
    assert oneri.dogrulandi is False
    assert oneri.hekim_degerlendirmesi_gerekir is True
    assert "pozitif olarak sınıflandırdı" in oneri.metin
    assert "duyarlılık 0,56" in oneri.metin
    assert "özgüllük 0,74" in oneri.metin
    assert "AUC 0,72" in oneri.metin
    assert "tanı değildir" in oneri.metin


@pytest.mark.parametrize(
    "degisen",
    [{"yas": 61}, {"cinsiyet": "Male"}, {"sigara": "Current"}],
)
def test_klinik_alan_uyusmazsa_oneri_verilmez(
    monkeypatch: pytest.MonkeyPatch, degisen: dict[str, object]
) -> None:
    _sahte_veri(monkeypatch, _eslesen_satir(**degisen))
    assert kamu.model_onerisi_bul(_kayit()) is None


def test_olasilik_yuzdesi_gosterilmez(monkeypatch: pytest.MonkeyPatch) -> None:
    _sahte_veri(monkeypatch, _eslesen_satir())
    oneri = kamu.model_onerisi_bul(_kayit())
    assert oneri is not None
    assert "%" not in oneri.metin


def test_vaka_degerlendir_modeli_ekler_ve_kuralları_korur(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _sahte_veri(monkeypatch, _eslesen_satir())
    oneriler, _ = kamu.vaka_degerlendir(_kayit())
    kimlikler = [o.kural_id for o in oneriler]
    assert "model_egfr" in kimlikler
    assert len(kimlikler) == len(set(kimlikler))


# --- Web: vaka sayfası, karar ve form ----------------------------------------


@pytest.fixture
def web_model(make_app, tmp_path: Path):  # type: ignore[no-untyped-def]
    csv_yolu = tmp_path / "klinik.csv"
    csv_yolu.write_text(
        kamu_csv(
            [
                vaka_satiri(
                    "R01-001", egfr="Mutant", sigara="Nonsmoker", cinsiyet="Female", yas="60"
                ),
            ]
        ),
        encoding="utf-8",
    )
    app = make_app(kamu_klinik_csv=str(csv_yolu), sonuc_dizini=str(tmp_path / "results"))
    return app


def _doktor_giris(app, email: str) -> TestClient:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        register_doctor(db, email, "Dr. Test", PAROLA)
    istemci = TestClient(app, follow_redirects=False)
    sayfa = istemci.get("/doktor/giris")
    yanit = istemci.post(
        "/doktor/giris",
        data={"email": email, "password": PAROLA, "csrf_token": csrf(sayfa.text)},
    )
    assert yanit.status_code == 303
    return istemci


def test_vaka_sayfasinda_model_onerisi_ve_evre_notu_gorunur(
    web_model, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    _sahte_veri(monkeypatch, _eslesen_satir())
    istemci = _doktor_giris(web_model, "dr.a@ornek.com")
    sayfa = istemci.get("/doktor/kamu-vakalari/R01-001")
    assert sayfa.status_code == 200
    assert "Model önerisi: EGFR durumu (araştırma)" in sayfa.text
    assert "Evre için sistem öneri üretmez" in sayfa.text
    assert "Yazdırılabilir hekim formunu aç" in sayfa.text


def test_eslesmeyen_vakada_model_onerisi_gorunmez(
    web_model, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    _sahte_veri(monkeypatch, _eslesen_satir(yas=99))
    istemci = _doktor_giris(web_model, "dr.a@ornek.com")
    sayfa = istemci.get("/doktor/kamu-vakalari/R01-001")
    assert sayfa.status_code == 200
    assert "Model önerisi" not in sayfa.text


def test_model_onerisine_hekim_karari_kaydedilir(
    web_model, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    _sahte_veri(monkeypatch, _eslesen_satir())
    istemci = _doktor_giris(web_model, "dr.a@ornek.com")
    sayfa = istemci.get("/doktor/kamu-vakalari/R01-001")
    yanit = istemci.post(
        "/doktor/kamu-vakalari/R01-001/karar",
        data={
            "csrf_token": csrf(sayfa.text),
            "kural_id": "model_egfr",
            "karar": "reddet",
            "not_metni": "Model sonucu klinikle uyuşmuyor",
        },
    )
    assert yanit.status_code == 303
    with web_model.state.session_factory() as db:
        karar = db.scalars(select(HekimKarari)).one()
        assert karar.kural_id == "model_egfr"
        assert karar.karar == "reddet"


def test_model_onerisi_yoksa_karar_kabul_edilmez(
    web_model, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    _sahte_veri(monkeypatch, _eslesen_satir(yas=99))
    istemci = _doktor_giris(web_model, "dr.a@ornek.com")
    sayfa = istemci.get("/doktor/kamu-vakalari/R01-001")
    yanit = istemci.post(
        "/doktor/kamu-vakalari/R01-001/karar",
        data={"csrf_token": csrf(sayfa.text), "kural_id": "model_egfr", "karar": "kabul"},
    )
    assert yanit.status_code == 400


def test_yazdirilabilir_form_imza_alanlarini_ve_kararı_gosterir(
    web_model, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    _sahte_veri(monkeypatch, _eslesen_satir())
    istemci = _doktor_giris(web_model, "dr.a@ornek.com")
    sayfa = istemci.get("/doktor/kamu-vakalari/R01-001")
    istemci.post(
        "/doktor/kamu-vakalari/R01-001/karar",
        data={"csrf_token": csrf(sayfa.text), "kural_id": "model_egfr", "karar": "kabul"},
    )
    form = istemci.get("/doktor/kamu-vakalari/R01-001/form")
    assert form.status_code == 200
    assert "Hekimin adı soyadı" in form.text
    assert "Tanı belgesi değildir" in form.text
    assert "Bu imza elektronik imza değildir" in form.text
    assert "Hekim kararı: <strong>Kabul ediyorum</strong>" in form.text


def test_yazdirilabilir_form_giris_gerektirir(web_model) -> None:  # type: ignore[no-untyped-def]
    istemci = TestClient(web_model, follow_redirects=False)
    yanit = istemci.get("/doktor/kamu-vakalari/R01-001/form")
    assert yanit.status_code == 303
    assert yanit.headers["location"] == "/doktor/giris"
