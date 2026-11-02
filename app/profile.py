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
