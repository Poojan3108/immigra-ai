import re

import pytest
from fastapi.testclient import TestClient

from app import auth, profile
from app.main import ACCESS_COOKIE, app

USER = auth.User("user-1", "person@example.com")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: USER)
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")
    return client


def test_profile_offers_to_remove_each_document(client, monkeypatch):
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [
        ("passport_expiry", "2031-02-03", "Passport"), ("entered_last_work_day", "2026-12-01", "Entered by you"),
    ])

    response = client.get("/profile")

    assert "/profile/remove?document_type=Passport" in response.text
    assert "document_type=Entered" not in response.text


def test_remove_asks_for_confirmation_first(client, monkeypatch):
    monkeypatch.setattr(profile, "current_fields", lambda user_id, kind: {"passport_expiry": "2031-02-03", "passport_country": "X"})
    deleted = []
    monkeypatch.setattr(profile, "delete_document", lambda user_id, kind: deleted.append(kind))

    response = client.get("/profile/remove?document_type=Passport")

    text = re.sub(r"\s+", " ", response.text)
    assert "Remove your Passport?" in text
    assert "2 details" in text
    assert deleted == []


def test_confirming_removes_that_document_only(client, monkeypatch):
    deleted = []
    monkeypatch.setattr(profile, "delete_document", lambda user_id, kind: deleted.append((user_id, kind)))

    response = client.post("/profile/remove", data={"document_type": "I-20"})

    assert response.status_code == 303
    assert response.headers["location"] == "/profile?removed=I-20"
    assert deleted == [("user-1", "I-20")]


def test_unknown_document_types_are_ignored(client, monkeypatch):
    deleted = []
    monkeypatch.setattr(profile, "delete_document", lambda user_id, kind: deleted.append(kind))

    assert client.post("/profile/remove", data={"document_type": "Entered by you"}).headers["location"] == "/profile"
    assert client.get("/profile/remove?document_type=nonsense").headers["location"] == "/profile"
    assert deleted == []


def test_profile_says_what_was_removed(client, monkeypatch):
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [])

    response = client.get("/profile?removed=I-20")

    assert "Your I-20 details have been removed." in response.text
    assert "have been removed" not in client.get("/profile?removed=<script>").text
