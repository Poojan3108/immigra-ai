import html
import secrets
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import ai, auth, document_reader, profile
from app.config import settings
from app.db import admin_connection
from app.main import ACCESS_COOKIE, app

SAMPLE = (Path(__file__).parent / "samples" / "passport_day_first.pdf").read_bytes()
USER = auth.User("user-1", "person@example.com")
CONFIRM = "/documents/confirm"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: USER)
    monkeypatch.setattr(profile, "current_fields", lambda user_id, document_type: {})
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")
    return client


@pytest.fixture
def saved(monkeypatch):
    calls = []
    monkeypatch.setattr(profile, "save_confirmed", lambda *args: calls.append(args))
    return calls


def _upload(client):
    return client.post(
        "/documents/upload",
        data={"document_type": "Passport"},
        files={"document": ("a.pdf", SAMPLE, "application/pdf")},
    )


def test_upload_shows_values_for_review_and_saves_nothing(client, monkeypatch, saved):
    monkeypatch.setattr(document_reader, "extract_fields", lambda d, t: {"passport_expiry": "2031-02-03"})

    response = _upload(client)

    assert response.status_code == 200
    assert 'value="2031-02-03"' in response.text
    assert 'name="field_passport_issue_date"' in response.text
    assert "Confirm and save" in response.text
    assert 'name="field_document_type"' not in response.text
    assert 'name="field_issue_date"' not in response.text
    assert saved == []


def test_profile_labels_name_the_document(client, monkeypatch):
    monkeypatch.setattr(
        profile,
        "saved_rows",
        lambda user_id: [("passport_expiry", "2031-02-03", "Passport"), ("visa_expiry", "2030-06-11", "Visa")],
    )

    page = client.get("/profile").text

    assert "Passport expiry" in page
    assert "Visa expiry" in page
    assert "different values" not in page


def test_documents_that_disagree_are_flagged_with_their_sources(client, monkeypatch):
    monkeypatch.setattr(
        profile,
        "saved_rows",
        lambda user_id: [("status_or_class", "F-1", "I-20"), ("status_or_class", "H-1B", "I-797")],
    )

    page = client.get("/profile").text

    assert "(from I-20)" in page
    assert "(from I-797)" in page
    assert page.count("different values") == 2


def test_read_failure_offers_typing_the_details_in(client, monkeypatch, saved):
    def unavailable(document, document_type):
        raise ai.AIUnavailable

    monkeypatch.setattr(document_reader, "extract_fields", unavailable)

    response = _upload(client)

    assert response.status_code == 200
    assert "type the details in" in html.unescape(response.text)
    assert 'name="field_passport_expiry"' in response.text
    assert saved == []


def test_difference_from_the_profile_is_shown_before_saving(client, monkeypatch):
    monkeypatch.setattr(document_reader, "extract_fields", lambda d, t: {"passport_expiry": "2031-02-03"})
    monkeypatch.setattr(profile, "current_fields", lambda user_id, document_type: {"passport_expiry": "2025-01-01"})

    assert "currently says: 2025-01-01" in _upload(client).text


def test_confirm_requires_login(saved):
    response = TestClient(app, follow_redirects=False).post(
        CONFIRM, data={"document_type": "Passport", "field_passport_expiry": "2031-02-03"}
    )

    assert response.headers["location"] == "/login"
    assert saved == []


def test_edited_values_are_saved_as_confirmed(client, saved):
    response = client.post(
        CONFIRM,
        data={"document_type": "Passport", "field_passport_expiry": "2032-02-03", "field_passport_country": " Sampleland "},
    )

    assert response.headers["location"] == "/profile?saved=1"
    assert saved == [("user-1", "Passport", {"passport_expiry": "2032-02-03", "passport_country": "Sampleland"})]


def test_fields_off_the_approved_list_are_ignored(client, saved):
    client.post(
        CONFIRM,
        data={
            "document_type": "Passport",
            "field_passport_expiry": "2031-02-03",
            "field_passport_number": "X0000002",
            "field_visa_expiry": "2030-01-01",
            "field_name": "SAMPLE",
        },
    )

    assert saved[0][2] == {"passport_expiry": "2031-02-03"}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("field_passport_expiry", "not a date"),
        ("field_passport_expiry", "2031-02-30"),
        ("field_passport_country", "N0012345678"),
        ("field_passport_country", "X0000002"),
    ],
    ids=["text-in-date", "impossible-date", "sevis-id", "passport-number"],
)
def test_bad_values_save_nothing_and_explain(client, saved, field, value):
    data = {"document_type": "Passport", "field_passport_issue_date": "2021-02-04", field: value}

    response = client.post(CONFIRM, data=data)

    assert response.status_code == 400
    assert "Nothing was saved" in response.text
    assert saved == []


def test_empty_form_saves_nothing(client, saved):
    response = client.post(CONFIRM, data={"document_type": "Passport"})

    assert response.status_code == 400
    assert saved == []


def test_made_up_document_type_saves_nothing(client, saved):
    response = client.post(CONFIRM, data={"document_type": "Made up", "field_valid_until": "2031-02-03"})

    assert response.headers["location"] == "/documents/upload"
    assert saved == []


def test_values_are_escaped_on_the_page(client, monkeypatch):
    monkeypatch.setattr(document_reader, "extract_fields", lambda d, t: {"passport_country": '"><script>x</script>'})

    assert "<script>x</script>" not in _upload(client).text


@pytest.fixture
def real_users():
    key = settings.supabase_service_role_key.get_secret_value()
    url = settings.supabase_url.rstrip("/") + "/auth/v1/admin/users"
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    created, clients = [], []
    for _ in range(2):
        email, password = f"test-{secrets.token_hex(6)}@example.com", secrets.token_urlsafe(24)
        response = httpx.post(
            url, headers=headers, json={"email": email, "password": password, "email_confirm": True}, timeout=20
        )
        response.raise_for_status()
        created.append(response.json()["id"])
        client = TestClient(app, follow_redirects=False)
        assert client.post("/login", data={"email": email, "password": password}).status_code == 303
        clients.append(client)
    yield clients, created
    for user_id in created:
        httpx.delete(f"{url}/{user_id}", headers=headers, timeout=20)


def test_edit_page_shows_saved_values_and_requires_login(client, monkeypatch):
    monkeypatch.setattr(profile, "current_fields", lambda user_id, document_type: {"passport_expiry": "2031-02-03"})

    page = client.get("/profile/edit", params={"document_type": "Passport"}).text

    assert "Edit your Passport details" in page
    assert 'value="2031-02-03"' in page
    assert 'name="editing" value="1"' in page
    anonymous = TestClient(app, follow_redirects=False).get("/profile/edit", params={"document_type": "Passport"})
    assert anonymous.headers["location"] == "/login"


def test_edit_page_ignores_made_up_document_types(client):
    response = client.get("/profile/edit", params={"document_type": "Made up"})

    assert response.headers["location"] == "/profile"


def test_clearing_a_box_removes_it_only_when_editing(client, monkeypatch, saved):
    monkeypatch.setattr(
        profile,
        "current_fields",
        lambda user_id, document_type: {"passport_expiry": "2031-02-03", "passport_country": "Sampleland"},
    )
    data = {"document_type": "Passport", "field_passport_expiry": "2032-01-01", "field_passport_country": ""}

    client.post(CONFIRM, data=data)
    client.post(CONFIRM, data={**data, "editing": "1"})

    assert saved[0] == ("user-1", "Passport", {"passport_expiry": "2032-01-01"})
    assert saved[1] == ("user-1", "Passport", {"passport_expiry": "2032-01-01"}, ("passport_country",))


def test_edits_get_the_same_checks_as_uploads(client, saved):
    data = {"document_type": "Passport", "editing": "1", "field_passport_country": "N0012345678"}

    response = client.post(CONFIRM, data=data)

    assert response.status_code == 400
    assert "Edit your Passport details" in response.text
    assert saved == []


@pytest.mark.integration
def test_editing_changes_and_clears_only_that_users_document(real_users):
    (owner, other), (owner_id, other_id) = real_users
    saved_passport = {"document_type": "Passport", "field_passport_expiry": "2031-02-03", "field_passport_country": "Sampleland"}
    owner.post(CONFIRM, data=saved_passport)
    owner.post(CONFIRM, data={"document_type": "Visa", "field_visa_expiry": "2030-06-11"})
    other.post(CONFIRM, data=saved_passport)

    edited = {"document_type": "Passport", "editing": "1", "field_passport_expiry": "2032-01-01", "field_passport_country": ""}
    assert owner.post(CONFIRM, data=edited).status_code == 303

    assert profile.current_fields(owner_id, "Passport") == {"passport_expiry": "2032-01-01"}
    assert profile.current_fields(owner_id, "Visa") == {"visa_expiry": "2030-06-11"}
    assert profile.current_fields(other_id, "Passport") == {"passport_expiry": "2031-02-03", "passport_country": "Sampleland"}
    assert "2032-01-01" not in other.get("/profile/edit", params={"document_type": "Passport"}).text

    clear_all = {"document_type": "Passport", "editing": "1", "field_passport_expiry": "", "field_passport_country": ""}
    assert owner.post(CONFIRM, data=clear_all).status_code == 303
    assert profile.current_fields(owner_id, "Passport") == {}


@pytest.mark.integration
def test_one_document_type_never_overwrites_another(real_users):
    (owner, _), (owner_id, _) = real_users
    owner.post(CONFIRM, data={"document_type": "I-20", "field_status_or_class": "F-1"})
    owner.post(CONFIRM, data={"document_type": "I-797", "field_status_or_class": "H-1B"})

    assert sorted(row[1:] for row in profile.saved_rows(owner_id)) == [("F-1", "I-20"), ("H-1B", "I-797")]
    assert "different values" in owner.get("/profile").text

    owner.post(CONFIRM, data={"document_type": "I-20", "field_status_or_class": "F-1 OPT"})

    assert sorted(row[1:] for row in profile.saved_rows(owner_id)) == [("F-1 OPT", "I-20"), ("H-1B", "I-797")]


@pytest.mark.integration
def test_confirmed_details_save_replace_and_stay_private(real_users):
    (owner, other), (owner_id, _) = real_users
    first = {"document_type": "I-94", "field_i94_admit_until": "D/S", "field_i94_most_recent_entry": "2025-08-10"}
    assert owner.post(CONFIRM, data=first).status_code == 303

    page = owner.get("/profile").text
    assert "D/S" in page
    assert "2025-08-10" in page
    assert "D/S" not in other.get("/profile").text

    assert owner.post(CONFIRM, data={"document_type": "I-94", "field_i94_admit_until": "2029-09-30"}).status_code == 303
    assert profile.current_fields(owner_id, "I-94") == {
        "i94_admit_until": "2029-09-30",
        "i94_most_recent_entry": "2025-08-10",
    }

    with admin_connection() as connection:
        row = connection.execute(
            "select value_date::text, value_text, source_document_type, confirmed_at is not null "
            "from public.profile_fields where user_id = %s and field_key = 'i94_admit_until'",
            (owner_id,),
        ).fetchall()
    assert row == [("2029-09-30", None, "I-94", True)]
