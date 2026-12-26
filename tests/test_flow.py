"""Uçtan uca akış testleri: girişler, kod yaşam döngüsü, izinler ve denetim kaydı."""

from __future__ import annotations

import re
from datetime import timedelta

from fastapi.testclient import TestClient
from helpers import csrf, shown_code
from sqlalchemy import select

from onkokkds.models import AccessCode, AuditLog, utcnow
from onkokkds.security import is_well_formed
from onkokkds.services import register_doctor

PAROLA = "cok-guclu-parola-2026"
GENEL_HATA = "Kod geçersiz, süresi dolmuş ya da iptal edilmiş olabilir."


def make_doctor(app, email: str = "dr.a@ornek.com") -> int:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as db:
        return register_doctor(db, email, "Dr. Test", PAROLA).id


def doctor_login(client: TestClient, email: str = "dr.a@ornek.com") -> None:
    page = client.get("/doktor/giris")
    response = client.post(
        "/doktor/giris",
        data={"email": email, "password": PAROLA, "csrf_token": csrf(page.text)},
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/doktor/hastalar"


def create_patient(client: TestClient, name: str = "Hasta Alfa") -> int:
    page = client.get("/doktor/hastalar")
    response = client.post(
        "/doktor/hastalar",
        data={"display_name": name, "csrf_token": csrf(page.text)},
    )
    assert response.status_code == 303, response.text
    match = re.search(r"/doktor/hasta/(\d+)", response.headers["location"])
    assert match
    return int(match.group(1))


def reveal_code(client: TestClient, patient_id: int) -> str:
    page = client.get(f"/doktor/hasta/{patient_id}")
    response = client.post(
        f"/doktor/hasta/{patient_id}/kod-goster",
        data={"csrf_token": csrf(page.text)},
    )
    assert response.status_code == 200
    return shown_code(response.text)


def reissue_code(client: TestClient, patient_id: int) -> str:
    page = client.get(f"/doktor/hasta/{patient_id}")
    response = client.post(
        f"/doktor/hasta/{patient_id}/kod-yenile",
        data={"csrf_token": csrf(page.text)},
    )
    assert response.status_code == 200
    return shown_code(response.text)


def patient_login(client: TestClient, code: str):  # type: ignore[no-untyped-def]
    page = client.get("/hasta/giris")
    return client.post("/hasta/giris", data={"code": code, "csrf_token": csrf(page.text)})


def test_doctor_creates_patient_and_patient_logs_in(app, client, new_client) -> None:  # type: ignore[no-untyped-def]
    make_doctor(app)
    doctor_login(client)
    patient_id = create_patient(client, "Hasta Alfa")
    code = reveal_code(client, patient_id)
    assert is_well_formed(code)

    response = patient_login(new_client(), code)
    assert response.status_code == 303
    assert response.headers["location"] == "/hasta/panel"

    patient = new_client()
    patient_login(patient, code)
    panel = patient.get("/hasta/panel")
    assert panel.status_code == 200
    assert "Hasta Alfa" in panel.text


def test_wrong_or_malformed_code_gets_generic_error(client) -> None:  # type: ignore[no-untyped-def]
    for bad in ("OKKDS-AAAAAA", "abc", ""):
        response = patient_login(client, bad)
        assert response.status_code == 401
        assert GENEL_HATA in response.text


def test_reissue_invalidates_old_code(app, client, new_client) -> None:  # type: ignore[no-untyped-def]
    make_doctor(app)
    doctor_login(client)
    patient_id = create_patient(client)
    old_code = reveal_code(client, patient_id)
    new_code = reissue_code(client, patient_id)
    assert new_code != old_code

    assert patient_login(new_client(), old_code).status_code == 401
    assert patient_login(new_client(), new_code).status_code == 303


def test_reissue_ends_active_patient_session(app, client, new_client) -> None:  # type: ignore[no-untyped-def]
    make_doctor(app)
    doctor_login(client)
    patient_id = create_patient(client)
    old_code = reveal_code(client, patient_id)

    patient = new_client()
    assert patient_login(patient, old_code).status_code == 303
    assert patient.get("/hasta/panel").status_code == 200

    reissue_code(client, patient_id)

    response = patient.get("/hasta/panel")
    assert response.status_code == 303
    assert response.headers["location"] == "/hasta/giris"


def test_expired_code_is_rejected(app, client, new_client) -> None:  # type: ignore[no-untyped-def]
    make_doctor(app)
    doctor_login(client)
    patient_id = create_patient(client)
    code = reveal_code(client, patient_id)

    with app.state.session_factory() as db:
        for row in db.scalars(select(AccessCode)):
            row.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()

    assert patient_login(new_client(), code).status_code == 401


def test_patient_cannot_open_doctor_pages(app, client, new_client) -> None:  # type: ignore[no-untyped-def]
    make_doctor(app)
    doctor_login(client)
    patient_id = create_patient(client)
    code = reveal_code(client, patient_id)

    patient = new_client()
    patient_login(patient, code)
    for path in ("/doktor/hastalar", f"/doktor/hasta/{patient_id}"):
        response = patient.get(path)
        assert response.status_code == 303
        assert response.headers["location"] == "/doktor/giris"


def test_doctor_cannot_open_other_doctors_patient(app, client, new_client) -> None:  # type: ignore[no-untyped-def]
    make_doctor(app, "dr.a@ornek.com")
    make_doctor(app, "dr.b@ornek.com")
    doctor_login(client, "dr.a@ornek.com")
    patient_id = create_patient(client)

    other = new_client()
    doctor_login(other, "dr.b@ornek.com")
    assert other.get(f"/doktor/hasta/{patient_id}").status_code == 404

    page = other.get("/doktor/hastalar")
    response = other.post(
        f"/doktor/hasta/{patient_id}/kod-goster",
        data={"csrf_token": csrf(page.text)},
    )
    assert response.status_code == 404


def test_post_without_valid_csrf_is_forbidden(app, client) -> None:  # type: ignore[no-untyped-def]
    make_doctor(app)
    doctor_login(client)
    response = client.post(
        "/doktor/hastalar",
        data={"display_name": "Hasta X", "csrf_token": "yanlis-belirteç"},
    )
    assert response.status_code == 403


def test_long_digit_name_is_rejected(app, client) -> None:  # type: ignore[no-untyped-def]
    make_doctor(app)
    doctor_login(client)
    page = client.get("/doktor/hastalar")
    response = client.post(
        "/doktor/hastalar",
        data={"display_name": "12345678901", "csrf_token": csrf(page.text)},
    )
    assert response.status_code == 400
    assert "uzun rakam" in response.text


def test_doctor_wrong_password_gets_generic_error(app, client) -> None:  # type: ignore[no-untyped-def]
    make_doctor(app)
    page = client.get("/doktor/giris")
    response = client.post(
        "/doktor/giris",
        data={
            "email": "dr.a@ornek.com",
            "password": "yanlis-parola-xyz",
            "csrf_token": csrf(page.text),
        },
    )
    assert response.status_code == 401
    assert "E-posta veya parola hatalı." in response.text


def test_patient_login_rate_limit_blocks_extra_attempts(make_app) -> None:  # type: ignore[no-untyped-def]
    app = make_app(login_max_attempts=3)
    client = TestClient(app, follow_redirects=False)
    token = csrf(client.get("/hasta/giris").text)
    for _ in range(3):
        response = client.post("/hasta/giris", data={"code": "OKKDS-AAAAAA", "csrf_token": token})
        assert response.status_code == 401
    response = client.post("/hasta/giris", data={"code": "OKKDS-AAAAAA", "csrf_token": token})
    assert response.status_code == 429


def test_key_actions_are_audited(app, client) -> None:  # type: ignore[no-untyped-def]
    make_doctor(app)
    doctor_login(client)
    patient_id = create_patient(client)
    reveal_code(client, patient_id)

    with app.state.session_factory() as db:
        actions = set(db.scalars(select(AuditLog.action)))
    assert {
        "doktor_kayit",
        "doktor_giris",
        "hasta_olustur",
        "kod_uretildi",
        "kod_goster",
    } <= actions
