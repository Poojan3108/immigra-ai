import secrets
import uuid
from datetime import UTC, datetime

import httpx
import psycopg
import pytest

from app.config import settings
from app.db import admin_connection, user_transaction

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)
INSERT_FIELD = (
    "insert into public.profile_fields (user_id, field_key, value_text, confirmed_at) "
    "values (%s, %s, %s, %s)"
)


def _admin_api():
    key = settings.supabase_service_role_key.get_secret_value()
    return (
        settings.supabase_url.rstrip("/") + "/auth/v1/admin/users",
        {"apikey": key, "Authorization": f"Bearer {key}"},
    )


def _create_user() -> str:
    url, headers = _admin_api()
    body = {
        "email": f"test-{secrets.token_hex(6)}@example.com",
        "password": secrets.token_urlsafe(24),
        "email_confirm": True,
    }
    response = httpx.post(url, headers=headers, json=body, timeout=20)
    response.raise_for_status()
    return response.json()["id"]


def _delete_user(user_id: str) -> None:
    url, headers = _admin_api()
    httpx.delete(f"{url}/{user_id}", headers=headers, timeout=20)


@pytest.fixture
def users():
    owner, other = _create_user(), _create_user()
    yield owner, other
    _delete_user(owner)
    _delete_user(other)


@pytest.fixture
def owner_field(users):
    owner, _ = users
    with user_transaction(owner) as connection:
        connection.execute(INSERT_FIELD, (owner, "i94_admit_until", "D/S", NOW))
    return owner


def test_owner_can_read_their_own_field(owner_field):
    with user_transaction(owner_field) as connection:
        rows = connection.execute("select value_text from public.profile_fields").fetchall()

    assert rows == [("D/S",)]


def test_other_user_cannot_read_update_or_delete(users, owner_field):
    _, other = users
    with user_transaction(other) as connection:
        assert connection.execute("select * from public.profile_fields").fetchall() == []
        assert connection.execute("update public.profile_fields set value_text = 'x'").rowcount == 0
        assert connection.execute("delete from public.profile_fields").rowcount == 0

    with user_transaction(owner_field) as connection:
        rows = connection.execute("select value_text from public.profile_fields").fetchall()
    assert rows == [("D/S",)]


def test_user_cannot_write_a_row_for_someone_else(users):
    owner, other = users
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with user_transaction(other) as connection:
            connection.execute(INSERT_FIELD, (owner, "passport_expiry", "x", NOW))


def test_anonymous_role_has_no_access(owner_field):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with admin_connection() as connection:
            connection.execute("set local role anon")
            connection.execute("select * from public.profile_fields")


def test_unconfirmed_field_cannot_be_saved(users):
    owner, _ = users
    with pytest.raises(psycopg.errors.NotNullViolation):
        with user_transaction(owner) as connection:
            connection.execute(
                "insert into public.profile_fields (user_id, field_key, value_text) values (%s, 'a', 'b')",
                (owner,),
            )


def test_users_cannot_change_the_status_list(users):
    owner, _ = users
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with user_transaction(owner) as connection:
            connection.execute("delete from public.status_types")


def test_new_status_needs_only_new_rows(users):
    owner, _ = users
    code = f"TEST-{uuid.uuid4()}"
    with admin_connection() as connection:
        connection.execute(
            "insert into public.status_types (code, name, status_group) values (%s, 'Test', 'Test')",
            (code,),
        )
    try:
        with user_transaction(owner) as connection:
            connection.execute(
                "insert into public.user_statuses (user_id, status_code, confirmed_at) values (%s, %s, %s)",
                (owner, code, NOW),
            )
            connection.execute(INSERT_FIELD, (owner, "new_status_field", "value", NOW))
    finally:
        with admin_connection() as connection:
            connection.execute("delete from public.user_statuses where status_code = %s", (code,))
            connection.execute("delete from public.status_types where code = %s", (code,))


def test_deleting_a_user_removes_their_data():
    user_id = _create_user()
    try:
        with user_transaction(user_id) as connection:
            connection.execute(INSERT_FIELD, (user_id, "passport_expiry", "x", NOW))
            connection.execute(
                "insert into public.user_statuses (user_id, status_code, confirmed_at) values (%s, 'F-1', %s)",
                (user_id, NOW),
            )
    finally:
        _delete_user(user_id)

    with admin_connection() as connection:
        for table in ("profile_fields", "user_statuses"):
            count = connection.execute(f"select count(*) from public.{table} where user_id = %s", (user_id,))
            assert count.fetchone()[0] == 0


def test_all_public_tables_have_row_security_on():
    with admin_connection() as connection:
        rows = connection.execute(
            "select tablename from pg_tables where schemaname = 'public' and not rowsecurity"
        ).fetchall()

    assert rows == []
