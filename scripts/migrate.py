"""Applies new files from db/migrations in name order. Run: python -m scripts.migrate"""
from pathlib import Path

from app.db import admin_connection

MIGRATIONS = Path(__file__).parent.parent / "db" / "migrations"


def main() -> None:
    with admin_connection() as connection:
        connection.execute(
            "create table if not exists public.schema_migrations "
            "(name text primary key, applied_at timestamptz not null default now())"
        )
        connection.execute("alter table public.schema_migrations enable row level security")
        connection.execute("revoke all on public.schema_migrations from anon, authenticated")
        applied = {row[0] for row in connection.execute("select name from public.schema_migrations")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name in applied:
                continue
            connection.execute(path.read_text(encoding="utf-8"))
            connection.execute("insert into public.schema_migrations (name) values (%s)", (path.name,))
            print(f"applied {path.name}")


if __name__ == "__main__":
    main()
