from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import auth
from app import main as app_main
from app.main import ACCESS_COOKIE, REFRESH_COOKIE, app

USER = auth.User("user-1", "person@example.com")
SESSION = auth.Session("good-access", "good-refresh")
STRONG_PASSWORD = "correct-horse-battery"


@pytest.fixture
def client():
    return TestClient(app, follow_redirects=False)


def test_account_redirects_to_login_without_a_session(client):
    response = client.get("/account")

    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_account_rejects_an_invalid_session(client, monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: None)
    client.cookies.set(ACCESS_COOKIE, "bad-access")

    assert client.get("/account").headers["location"] == "/login"


def test_account_shows_the_logged_in_user_and_is_not_cached(client, monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: USER if token == "good-access" else None)
    client.cookies.set(ACCESS_COOKIE, "good-access")

    response = client.get("/account")

    assert response.status_code == 200
    assert USER.email in response.text
    assert response.headers["cache-control"] == "no-store"


def test_expired_access_token_is_refreshed(client, monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: USER if token == "good-access" else None)
    monkeypatch.setattr(auth, "refresh", lambda token: SESSION)
    client.cookies.set(ACCESS_COOKIE, "expired")
    client.cookies.set(REFRESH_COOKIE, "old-refresh")

    response = client.get("/account")

    assert response.status_code == 200
    assert "access_token=good-access" in response.headers["set-cookie"]


def test_login_sets_http_only_cookies(client, monkeypatch):
    monkeypatch.setattr(auth, "sign_in", lambda email, password: SESSION)

    response = client.post("/login", data={"email": USER.email, "password": STRONG_PASSWORD})

    assert response.status_code == 303
    assert response.headers["location"] == "/account"
    cookies = response.headers.get_list("set-cookie")
    assert len(cookies) == 2
    assert all("HttpOnly" in cookie and "SameSite=lax" in cookie for cookie in cookies)


def test_failed_login_shows_an_error_and_sets_no_cookies(client, monkeypatch):
    def reject(email, password):
        raise auth.AuthRejected

    monkeypatch.setattr(auth, "sign_in", reject)

    response = client.post("/login", data={"email": USER.email, "password": STRONG_PASSWORD})

    assert response.status_code == 400
    assert "don&#39;t match" in response.text
    assert "set-cookie" not in response.headers


def test_login_reports_when_the_service_is_unavailable(client, monkeypatch):
    def unavailable(email, password):
        raise auth.AuthUnavailable

    monkeypatch.setattr(auth, "sign_in", unavailable)

    response = client.post("/login", data={"email": USER.email, "password": STRONG_PASSWORD})

    assert response.status_code == 400
    assert "try again" in response.text


def test_signup_rejects_a_short_password_without_calling_supabase(client, monkeypatch):
    def fail(email, password):
        raise AssertionError("sign_up should not be called")

    monkeypatch.setattr(auth, "sign_up", fail)

    response = client.post("/signup", data={"email": USER.email, "password": "short"})

    assert response.status_code == 400
    assert "at least 12" in response.text


def test_signup_asks_the_user_to_confirm_their_email(client, monkeypatch):
    monkeypatch.setattr(auth, "sign_up", lambda email, password: None)

    response = client.post("/signup", data={"email": USER.email, "password": STRONG_PASSWORD})

    assert response.status_code == 200
    assert "Check your email" in response.text


def test_every_page_shows_the_legal_notice(client, monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: USER)
    monkeypatch.setattr(auth, "sign_up", lambda email, password: None)
    client.cookies.set(ACCESS_COOKIE, "good-access")

    pages = [client.get(path) for path in ("/login", "/signup", "/account", "/account/delete")]
    pages.append(client.post("/signup", data={"email": USER.email, "password": STRONG_PASSWORD}))

    for page in pages:
        assert page.status_code == 200
        assert "not legal advice" in page.text
        assert "immigration attorney" in page.text


def test_template_list_all_extend_the_base_layout():
    templates = Path(app_main.__file__).parent / "templates"

    for template in templates.glob("*.html"):
        if template.name != "base.html":
            assert '{% extends "base.html" %}' in template.read_text(encoding="utf-8"), template.name


def test_delete_account_requires_login(client):
    response = client.post("/account/delete", data={"password": STRONG_PASSWORD})

    assert response.headers["location"] == "/login"


def test_delete_failure_keeps_the_session_and_says_nothing_was_deleted(client, monkeypatch):
    def unavailable(user_id):
        raise auth.AuthUnavailable

    monkeypatch.setattr(auth, "get_user", lambda token: USER)
    monkeypatch.setattr(auth, "sign_in", lambda email, password: SESSION)
    monkeypatch.setattr(auth, "delete_user", unavailable)
    client.cookies.set(ACCESS_COOKIE, "good-access")

    response = client.post("/account/delete", data={"password": STRONG_PASSWORD})

    assert response.status_code == 400
    assert "Nothing was deleted" in response.text
    assert "set-cookie" not in response.headers


def test_logout_ends_the_session_and_clears_cookies(client, monkeypatch):
    signed_out = []
    monkeypatch.setattr(auth, "sign_out", signed_out.append)
    client.cookies.set(ACCESS_COOKIE, "good-access")

    response = client.post("/logout")

    assert response.headers["location"] == "/login"
    assert signed_out == ["good-access"]
    assert any(ACCESS_COOKIE in cookie and "Max-Age=0" in cookie for cookie in response.headers.get_list("set-cookie"))
