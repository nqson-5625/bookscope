"""Shared upgrade for databases initialized before the full-detail scope."""

from pathlib import Path

SCOPE_MIGRATION = Path(__file__).resolve().parents[2] / "sql/migrations/001_full_detail.sql"


def migrate_scopes(conn) -> None:
    with conn.transaction():
        conn.execute(SCOPE_MIGRATION.read_text(encoding="utf-8"))
