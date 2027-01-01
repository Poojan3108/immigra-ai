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


def test_job_periods_are_private_to_their_owner(users):
    from datetime import date

    from app import profile

    owner, other = users
    profile.add_job_period(owner, date(2026, 6, 1), None)
    (period_id, start, end), = profile.job_periods(owner)

    assert (start, end) == (date(2026, 6, 1), None)
    assert profile.job_periods(other) == []
    profile.delete_job_period(other, period_id)
    assert len(profile.job_periods(owner)) == 1
    profile.delete_job_period(owner, period_id)
    assert profile.job_periods(owner) == []


def test_job_periods_go_when_the_user_is_deleted():
    from datetime import date

    from app import profile

    user_id = _create_user()
    profile.add_job_period(user_id, date(2026, 6, 1), date(2026, 7, 1))
    _delete_user(user_id)

    with admin_connection() as connection:
        left = connection.execute("select count(*) from public.job_periods where user_id = %s", (user_id,)).fetchone()
    assert left == (0,)


def test_reminder_run_sends_once_and_settings_are_private(users, monkeypatch):
    from app import email_sender, profile, reminders

    owner, other = users
    sent = []
    monkeypatch.setattr(email_sender, "send", lambda to, subject, text: sent.append(to) or True)
    soon = (datetime.now(UTC).date().toordinal() + 5)
    from datetime import date

    profile.save_confirmed(owner, "Passport", {"passport_expiry": date.fromordinal(soon).isoformat()})
    profile.set_reminders(owner, True, "America/New_York")

    assert profile.reminders_enabled(owner) is True
    assert profile.reminders_enabled(other) is False
    profile.set_reminders(other, False, "America/New_York")
    with user_transaction(other) as connection:
        assert connection.execute("select count(*) from public.reminder_settings").fetchone() == (1,)

    reminders.run()
    reminders.run()

    with admin_connection() as connection:
        email = connection.execute("select email from auth.users where id = %s", (owner,)).fetchone()[0]
        rows = connection.execute("select days_before from public.reminders_sent where user_id = %s", (owner,)).fetchall()
    assert sent.count(email) == 1
    assert rows == [(7,)]
    with user_transaction(other) as connection:
        assert connection.execute("select count(*) from public.reminders_sent").fetchone() == (0,)


def test_alert_settings_are_private_and_keep_when_email_started(users):
    from app import alerts

    owner, other = users
    alerts.save_settings(owner, True, True)
    with user_transaction(other) as connection:
        assert alerts.settings_of(connection) == alerts.AlertSettings()
        assert connection.execute("select * from public.alert_settings").fetchall() == []
    with user_transaction(owner) as connection:
        assert alerts.settings_of(connection) == alerts.AlertSettings(True, True)
        since = connection.execute("select email_since from public.alert_settings").fetchone()[0]
    # Saving again keeps the time email was first turned on, so nothing older is emailed later.
    alerts.save_settings(owner, False, True)
    with user_transaction(owner) as connection:
        assert connection.execute("select email_since from public.alert_settings").fetchone()[0] == since
    alerts.save_settings(owner, False, False)
    with user_transaction(owner) as connection:
        assert connection.execute("select email_since from public.alert_settings").fetchone()[0] is None
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with user_transaction(other) as connection:
            connection.execute("update public.alerts_sent set sent_at = now()")


def test_travel_plans_are_private_to_their_owner(users):
    from datetime import date

    from app import travel

    owner, other = users
    trip = travel.Trip(date(2027, 1, 5), date(2027, 1, 20), "Canada", "Buffalo")
    plan_id = travel.save_plan(owner, trip)

    assert travel.saved_plans(owner) == [(plan_id, trip)]
    assert travel.save_plan(owner, trip) == plan_id, "saving the same trip twice should keep one copy"
    assert travel.saved_plans(other) == []
    other_id = travel.save_plan(other, trip)
    assert other_id != plan_id, "another person's identical trip is their own"
    travel.delete_plan(other, other_id)
    travel.delete_plan(other, plan_id)
    assert len(travel.saved_plans(owner)) == 1
    travel.delete_plan(owner, plan_id)
    assert travel.saved_plans(owner) == []


def test_travel_plans_go_when_the_user_is_deleted():
    from datetime import date

    from app import travel

    user_id = _create_user()
    travel.save_plan(user_id, travel.Trip(date(2027, 1, 5), date(2027, 1, 20)))
    _delete_user(user_id)

    with admin_connection() as connection:
        left = connection.execute("select count(*) from public.travel_plans where user_id = %s", (user_id,)).fetchone()
    assert left == (0,)


def test_removing_a_document_touches_only_the_owners_rows_of_that_type(users):
    from app import profile

    owner, other = users
    profile.save_confirmed(owner, "Passport", {"passport_expiry": "2031-02-03"})
    profile.save_confirmed(owner, "I-20", {"i20_program_end": "2027-05-15"})

    profile.delete_document(other, "Passport")
    assert profile.current_fields(owner, "Passport") == {"passport_expiry": "2031-02-03"}

    profile.delete_document(owner, "Passport")
    assert profile.current_fields(owner, "Passport") == {}
    assert profile.current_fields(owner, "I-20") == {"i20_program_end": "2027-05-15"}
