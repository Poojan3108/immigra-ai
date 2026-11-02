import json
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

from app.config import settings


@contextmanager
def admin_connection() -> Iterator[psycopg.Connection]:
    """Bypasses row-level security. Use for migrations only, never to serve a user's request."""
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not set")
    with psycopg.connect(settings.database_url.get_secret_value()) as connection:
        yield connection


@contextmanager
def user_transaction(user_id: str) -> Iterator[psycopg.Connection]:
    """A transaction limited by row-level security to one user's rows. Use for all user data."""
    with admin_connection() as connection:
        connection.execute("set local role authenticated")
        claims = json.dumps({"sub": user_id, "role": "authenticated"})
        connection.execute("select set_config('request.jwt.claims', %s, true)", (claims,))
        yield connection
