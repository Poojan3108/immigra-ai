"""Thin client for Supabase Auth. Error details are not passed on, so they can't reach logs."""
from dataclasses import dataclass

import httpx

from app.config import settings


class AuthRejected(Exception):
    """Supabase refused the request, for example because of a wrong password."""


class AuthUnavailable(Exception):
    """Supabase couldn't be reached or is limiting requests."""


@dataclass
class Session:
    access_token: str
    refresh_token: str


@dataclass
class User:
    id: str
    email: str


def _request(method: str, path: str, token: str | None = None, json: dict | None = None) -> httpx.Response:
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise AuthUnavailable
    anon_key = settings.supabase_anon_key.get_secret_value()
    headers = {"apikey": anon_key}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = httpx.request(
            method,
            f"{settings.supabase_url.rstrip('/')}/auth/v1{path}",
            headers=headers,
            json=json,
            timeout=15,
        )
    except httpx.HTTPError:
        raise AuthUnavailable from None
    if response.status_code == 429 or response.status_code >= 500:
        raise AuthUnavailable
    return response


def _session_from(response: httpx.Response) -> Session:
    if response.status_code != 200:
        raise AuthRejected
    body = response.json()
    return Session(body["access_token"], body["refresh_token"])


def sign_up(email: str, password: str) -> Session | None:
    """Returns a session, or None when the user must confirm their email first."""
    response = _request("POST", "/signup", json={"email": email, "password": password})
    if response.status_code != 200:
        raise AuthRejected
    return _session_from(response) if "access_token" in response.json() else None


def sign_in(email: str, password: str) -> Session:
    response = _request("POST", "/token?grant_type=password", json={"email": email, "password": password})
    return _session_from(response)


def refresh(refresh_token: str) -> Session:
    response = _request("POST", "/token?grant_type=refresh_token", json={"refresh_token": refresh_token})
    return _session_from(response)


def get_user(access_token: str) -> User | None:
    response = _request("GET", "/user", token=access_token)
    if response.status_code != 200:
        return None
    body = response.json()
    return User(body["id"], body["email"])


def sign_out(access_token: str) -> None:
    _request("POST", "/logout", token=access_token)


def delete_user(user_id: str) -> None:
    """Deletes the account. The database cascades this to all of the user's rows."""
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise AuthUnavailable
    service_key = settings.supabase_service_role_key.get_secret_value()
    try:
        response = httpx.delete(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/admin/users/{user_id}",
            headers={"apikey": service_key, "Authorization": f"Bearer {service_key}"},
            timeout=15,
        )
    except httpx.HTTPError:
        raise AuthUnavailable from None
    if response.status_code != 200:
        raise AuthUnavailable
