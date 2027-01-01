"""Reads and writes a user's confirmed fields. Row-level security limits every query to that user."""
import uuid
from datetime import UTC, date, datetime

from app.db import user_transaction


def saved_rows(user_id: str) -> list[tuple[str, str, str | None]]:
    """Every current field as (key, value, source document type), across all documents."""
    with user_transaction(user_id) as connection:
        return connection.execute(
            "select field_key, coalesce(value_date::text, value_text), source_document_type "
            "from public.profile_fields where is_current order by field_key, source_document_type"
        ).fetchall()


def current_fields(user_id: str, document_type: str) -> dict[str, str]:
    """What's currently saved from this one type of document."""
    return {key: value for key, value, source in saved_rows(user_id) if source == document_type}


def differing_keys(rows: list[tuple[str, str, str | None]]) -> set[str]:
    """Fields where the user's documents disagree with each other."""
    values: dict[str, set[str]] = {}
    for key, value, _ in rows:
        values.setdefault(key, set()).add(value)
    return {key for key, seen in values.items() if len(seen) > 1}


def _as_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if len(value) == 10 else None
    except ValueError:
        return None


def save_confirmed(user_id: str, document_type: str, values: dict[str, str], cleared: tuple[str, ...] = ()) -> None:
    """Replaces any current value for these fields, and removes cleared ones.

    The review screen has shown the user what changes.
    """
    confirmed_at = datetime.now(UTC)
    group = uuid.uuid4()
    with user_transaction(user_id) as connection:
        connection.execute(
            "delete from public.profile_fields "
            "where is_current and field_key = any(%s) and source_document_type = %s",
            ([*values, *cleared], document_type),
        )
        for key, value in values.items():
            as_date = _as_date(value)
            connection.execute(
                "insert into public.profile_fields (user_id, field_key, value_text, value_date, "
                "source_document_type, source_document_group, confirmed_at) values (%s, %s, %s, %s, %s, %s, %s)",
                (user_id, key, None if as_date else value, as_date, document_type, group, confirmed_at),
            )


def delete_document(user_id: str, document_type: str) -> None:
    """Removes every detail saved from one type of document. Details the person typed in themselves stay."""
    with user_transaction(user_id) as connection:
        connection.execute("delete from public.profile_fields where source_document_type = %s", (document_type,))


def job_periods(user_id: str) -> list[tuple[str, date, date | None]]:
    """The person's job dates as (id, start, end), with end None for a current job."""
    with user_transaction(user_id) as connection:
        return [
            (str(row_id), start, end)
            for row_id, start, end in connection.execute(
                "select id, start_date, end_date from public.job_periods order by start_date, end_date nulls last"
            ).fetchall()
        ]


def add_job_period(user_id: str, start: date, end: date | None) -> None:
    with user_transaction(user_id) as connection:
        connection.execute(
            "insert into public.job_periods (user_id, start_date, end_date) values (%s, %s, %s)", (user_id, start, end)
        )


def delete_job_period(user_id: str, period_id: str) -> None:
    with user_transaction(user_id) as connection:
        connection.execute("delete from public.job_periods where id = %s", (period_id,))


def reminders_enabled(user_id: str) -> bool:
    with user_transaction(user_id) as connection:
        row = connection.execute("select enabled from public.reminder_settings").fetchone()
    return bool(row and row[0])


def set_reminders(user_id: str, enabled: bool, time_zone: str) -> None:
    with user_transaction(user_id) as connection:
        connection.execute(
            "insert into public.reminder_settings (user_id, enabled, time_zone, updated_at) values (%s, %s, %s, now()) "
            "on conflict (user_id) do update set enabled = excluded.enabled, time_zone = excluded.time_zone, "
            "updated_at = excluded.updated_at",
            (user_id, enabled, time_zone),
        )
