"""The SQLite database: opening it, its migrations, the test database and the nightly copy."""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_DIR = Path(__file__).parent / "schema"
_MIGRATION_NAME = re.compile(r"[0-9]{4}_[a-z0-9_]+\.sql")
BUSY_TIMEOUT_S = 30.0


def utc_iso(when: datetime | None = None) -> str:
    """A time as fixed-width ISO 8601 UTC text, so stored times sort and compare as text."""
    when = datetime.now(UTC) if when is None else when
    if when.tzinfo is None:
        raise ValueError("times must be timezone-aware")
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def open_db(path: str | os.PathLike) -> sqlite3.Connection:
    """Open the database: WAL (for a file), foreign keys on, a busy timeout, rows by name.

    The connection may be used from a thread other than the one that opened it, but never by two
    threads at once: each worker thread opens its own connection with `open_db`, or the caller
    holds a lock around a shared one (such as `ctx.db`). `claim` and `reclaim_stale` run under
    `BEGIN IMMEDIATE` and must not interleave on one connection.
    """
    name = str(path)
    # check_same_thread=False (conductor ruling for F-17) only lets a connection move to another
    # thread; it doesn't make sharing one between threads at the same time safe (see above).
    conn = sqlite3.connect(name, timeout=BUSY_TIMEOUT_S, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if name != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def migration_files() -> list[Path]:
    """The migration files, in the order they're applied."""
    return sorted(p for p in SCHEMA_DIR.glob("*.sql") if _MIGRATION_NAME.fullmatch(p.name))


def migrate(conn: sqlite3.Connection) -> list[str]:
    """Apply each migration not in `schema_migrations`, in order; return their names."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations "
        "(name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    conn.commit()
    applied = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
    done: list[str] = []
    for file in migration_files():
        if file.name in applied:
            continue
        sql = file.read_text(encoding="utf-8")
        # The name is recorded first, in the migration's own transaction: if another connection
        # applied it meanwhile, the insert fails and nothing of the file runs twice.
        script = (
            "BEGIN IMMEDIATE;\n"
            f"INSERT INTO schema_migrations (name, applied_at) VALUES ('{file.name}', "
            f"'{utc_iso()}');\n{sql}\n;COMMIT;"
        )
        try:
            conn.executescript(script)
        except sqlite3.Error:
            conn.rollback()
            if conn.execute(
                "SELECT 1 FROM schema_migrations WHERE name = ?", (file.name,)
            ).fetchone():
                continue
            raise
        done.append(file.name)
    return done


def open_test_db(path: str | os.PathLike | None = None) -> sqlite3.Connection:
    """A migrated database for tests: in memory, or on the file `path` (for two connections)."""
    conn = open_db(":memory:" if path is None else path)
    migrate(conn)
    return conn


def backup_db(conn: sqlite3.Connection, dest: str | os.PathLike) -> Path:
    """A consistent copy of the database at `dest` (SQLite's backup API), made while others write.

    Written beside `dest` first and renamed into place, so a copy cut short never replaces a good
    one. The copy is a single self-contained file (rollback journal, not WAL).
    """
    dest = Path(dest)
    tmp = dest.with_name(f".{dest.name}.tmp")
    tmp.unlink(missing_ok=True)
    try:
        copy = sqlite3.connect(tmp)
        try:
            conn.backup(copy)
            copy.execute("PRAGMA journal_mode = DELETE")
        finally:
            copy.close()
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest
