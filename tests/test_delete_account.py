import secrets
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.db import admin_connection, user_transaction
from app.main import app

pytestmark = pytest.mark.integration


def _admin_api():
    key = settings.supabase_service_role_key.get_secret_value()
    return (
        settings.supabase_url.rstrip("/") + "/auth/v1/admin/users",
        {"apikey": key, "Authorization": f"Bearer {key}"},
    )


@pytest.fixture
def account():
    url, headers = _admin_api()
    email = f"test-{secrets.token_hex(6)}@example.com"
    password = secrets.token_urlsafe(24)
    created = httpx.post(
        url, headers=headers, json={"email": email, "password": password, "email_confirm": True}, timeout=20
    )
    created.raise_for_status()
    user_id = created.json()["id"]
    now = datetime.now(UTC)
    with user_transaction(user_id) as connection:
        connection.execute(
            "insert into public.profile_fields (user_id, field_key, value_text, confirmed_at) "
            "values (%s, 'i94_admit_until', 'D/S', %s)",
            (user_id, now),
        )
        connection.execute(
            "insert into public.user_statuses (user_id, status_code, confirmed_at) values (%s, 'F-1', %s)",
            (user_id, now),
        )
    client = TestClient(app, follow_redirects=False)
    assert client.post("/login", data={"email": email, "password": password}).status_code == 303
    yield client, user_id, password
    httpx.delete(f"{url}/{user_id}", headers=headers, timeout=20)


def _row_count(user_id: str) -> int:
    with admin_connection() as connection:
        fields = connection.execute("select count(*) from public.profile_fields where user_id = %s", (user_id,))
        statuses = connection.execute("select count(*) from public.user_statuses where user_id = %s", (user_id,))
        return fields.fetchone()[0] + statuses.fetchone()[0]


def test_wrong_password_deletes_nothing(account):
    client, user_id, _ = account

    response = client.post("/account/delete", data={"password": "not-the-right-password"})

    assert response.status_code == 400
    assert _row_count(user_id) == 2
    assert client.get("/account").status_code == 200


def test_correct_password_deletes_the_account_and_all_data(account):
    client, user_id, password = account
    access_token = client.cookies.get("access_token")
    refresh_token = client.cookies.get("refresh_token")

    response = client.post("/account/delete", data={"password": password})

    assert response.status_code == 200
    assert "has been deleted" in response.text
    assert _row_count(user_id) == 0

    url, headers = _admin_api()
    assert httpx.get(f"{url}/{user_id}", headers=headers, timeout=20).status_code == 404

    # The old session must be useless, even if its cookies were kept.
    stale = TestClient(app, follow_redirects=False)
    stale.cookies.set("access_token", access_token)
    stale.cookies.set("refresh_token", refresh_token)
    assert stale.get("/account").headers["location"] == "/login"


def test_every_user_data_table_is_removed_with_the_user():
    """Fails if a future table holds user_id without cascading on account deletion."""
    with admin_connection() as connection:
        tables = connection.execute(
            """
            select c.table_name
            from information_schema.columns c
            join information_schema.tables t using (table_schema, table_name)
            where c.table_schema = 'public' and c.column_name = 'user_id' and t.table_type = 'BASE TABLE'
              and not exists (
                  select 1 from pg_constraint fk
                  join pg_attribute a on a.attrelid = fk.conrelid and a.attnum = any (fk.conkey)
                  where fk.conrelid = format('public.%I', c.table_name)::regclass
                    and fk.confrelid = 'auth.users'::regclass
                    and fk.confdeltype = 'c'
                    and a.attname = 'user_id'
              )
            """
        ).fetchall()

    assert tables == []
