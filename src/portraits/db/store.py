"""The SQLite database: opening it, its migrations, the test database and the nightly copy."""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from portraits.files import FILE_MODE, make_folders

SCHEMA_DIR = Path(__file__).parent / "schema"
_MIGRATION_NAME = re.compile(r"[0-9]{4}_[a-z0-9_]+\.sql")
BUSY_TIMEOUT_S = 30.0


def utc_iso(when: datetime | None = None) -> str:
    """A time as fixed-width ISO 8601 UTC text, so stored times sort and compare as text."""
    when = datetime.now(UTC) if when is None else when
    if when.tzinfo is None:
        raise ValueError("times must be timezone-aware")
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def open_db(path: str | os.PathLike, *, check_same_thread: bool = True) -> sqlite3.Connection:
    """Open the database: WAL (for a file), foreign keys on, a busy timeout, rows by name.

    By default the connection keeps Python's same-thread guard: each worker thread opens its own
    connection with `open_db`. `check_same_thread=False` (only `open_test_db` passes it) lets a
    connection move to another thread; it never makes using one from two threads at once safe.
    """
    name = str(path)
    conn = sqlite3.connect(name, timeout=BUSY_TIMEOUT_S, check_same_thread=check_same_thread)
    try:
        conn.row_factory = sqlite3.Row
        # Set in SQL as well as by `timeout=`, so it's in place before the switch to WAL.
        conn.execute(f"PRAGMA busy_timeout = {int(BUSY_TIMEOUT_S * 1000)}")
        conn.execute("PRAGMA foreign_keys = ON")
        if name != ":memory:":
            _switch_to_wal(conn)
            conn.execute("PRAGMA synchronous = NORMAL")
    except BaseException:
        conn.close()
        raise
    return conn


def open_db_read_only(path: str | os.PathLike) -> sqlite3.Connection:
    """Open an existing database strictly read-only (`status` and `doctor`, RUN-12, RUN-14):
    every write raises `sqlite3.OperationalError`; the journal mode isn't changed, and a missing
    file is an error, never made. (A reader of a WAL database may make SQLite's own `-shm` and
    `-wal` files beside it; they hold none of the tool's data.)"""
    uri = Path(path).absolute().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT_S)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {int(BUSY_TIMEOUT_S * 1000)}")
    except BaseException:
        conn.close()
        raise
    return conn


def _switch_to_wal(conn: sqlite3.Connection) -> None:
    """`PRAGMA journal_mode = WAL`, retried while another connection holds the file.

    SQLite answers "database is locked" at once, without calling the busy handler, when another
    connection holds a write lock (its deadlock rule), so the busy timeout alone doesn't wait.
    """
    deadline = time.monotonic() + BUSY_TIMEOUT_S
    pause = 0.005
    while True:
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.OperationalError as exc:
            text = str(exc).lower()
            if ("locked" not in text and "busy" not in text) or time.monotonic() >= deadline:
                raise
        time.sleep(pause)
        pause = min(pause * 2, 0.1)


@contextmanager
def write_transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """A write transaction for a read-then-write: `BEGIN IMMEDIATE` on entering, so no other
    connection writes between the reads and the writes; commit on a clean exit, rollback and
    re-raise on an error.

    Inside a transaction the caller already holds, it begins nothing and neither commits nor
    rolls back: the block's writes join the caller's transaction, which the caller ends.
    """
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


def migration_files() -> list[Path]:
    """The migration files, in the order they're applied."""
    return sorted(p for p in SCHEMA_DIR.glob("*.sql") if _MIGRATION_NAME.fullmatch(p.name))


def migrate(conn: sqlite3.Connection) -> list[str]:
    """Apply each migration not in `schema_migrations`, in order; return their names."""
    # Under BEGIN IMMEDIATE, so connections creating the table at once queue on the busy
    # timeout instead of failing to upgrade a deferred read lock.
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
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
    conn = open_db(":memory:" if path is None else path, check_same_thread=False)
    migrate(conn)
    return conn


def backup_db(conn: sqlite3.Connection, dest: str | os.PathLike) -> Path:
    """A consistent copy of the database at `dest` (SQLite's backup API), made while others write.

    `dest`'s folder is made when missing (`0750`, like the archive's other folders). The copy
    is written to a temporary file of its own beside `dest` (a unique name, so overlapping
    backups never touch each other's), set to `0640` and renamed into place, so a copy cut
    short never replaces a good one and no `0600` copy ever lands. The copy is a single
    self-contained file (rollback journal, not WAL).
    """
    dest = Path(dest)
    make_folders(dest.parent)
    fd, name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    os.close(fd)
    tmp = Path(name)
    try:
        copy = sqlite3.connect(tmp)
        try:
            conn.backup(copy)
            copy.execute("PRAGMA journal_mode = DELETE")
        finally:
            copy.close()
        # mkstemp makes 0600; the group reads the copy (Neon R2-5)
        os.chmod(tmp, FILE_MODE)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest
