"""C4 regression tests for Neon R2-12: check-then-write without a write lock (SRC-12, IN-12).

Gemini Neon's round 2 audit, finding R2-12, as triaged in
`brain/reviews/phases-1-4-round2-triage.md`: "A shared helper in `db/store.py` that opens
`BEGIN IMMEDIATE` unless the caller already holds a transaction; both use it"
(`rights_log.record_original` and `teachers.sync.sync_teachers`).

Shapes this file fixes:

- The helper (the triage names no name; the plainest is fixed here):
  `portraits.db.store.write_transaction(conn)`, a context manager.
  - With no transaction open on `conn`, it runs `BEGIN IMMEDIATE` on entering (so another
    connection can't take the write lock until it ends), commits on a clean exit, and rolls
    back and re-raises on an exception.
  - Inside a caller's open transaction it begins nothing and neither commits nor rolls back:
    the caller's transaction is still open after the block, with the block's writes in it.
- `record_original(conn, entry)` and `sync_teachers(conn, csv_text, ...)` read the rows they
  decide on (`candidates`, `teachers`) inside that write transaction: from their first read of
  the table to their write, another connection can't write (its `BEGIN IMMEDIATE` times out).
  The tests check this deterministically: the first connection's trace callback, at its first
  read of the table or its first write to it, runs the same call on a second connection whose
  busy timeout is 0.2 s; that call must fail with `sqlite3.OperationalError` ("database is
  locked") and write nothing, and the first call then finishes without an error.
- `record_original` inside a caller's open transaction leaves it open and uncommitted.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "b2e"
NOW = datetime(2026, 12, 12, 3, 0, tzinfo=UTC)
FOX = "Emmet Fox,,1886-1951,IE,New Thought,1,active,18,,,,,"


def _helpers():
    name = "b2e_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "b2e_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()


def _second(path: Path) -> sqlite3.Connection:
    """Another connection to the same file, waiting at most 0.2 s for a lock."""
    from portraits.db.store import open_db

    other = open_db(path)
    other.execute("PRAGMA busy_timeout = 200")
    return other


class _Interleave:
    """A trace callback for the first connection: at the first statement `when` picks, run
    `meddle()` (the second connection's call) once, and keep what happened."""

    def __init__(self, when, meddle):
        self.when = when
        self.meddle = meddle
        self.fired = False
        self.outcome: str | None = None  # "blocked", "wrote" or "error: ..."

    def __call__(self, sql: str) -> None:
        if self.fired or not self.when(" ".join(sql.split()).lower()):
            return
        self.fired = True
        try:
            self.meddle()
        except sqlite3.OperationalError as exc:
            text = str(exc).lower()
            self.outcome = "blocked" if ("locked" in text or "busy" in text) else f"error: {exc}"
        except Exception as exc:  # noqa: BLE001 - kept for the assertion message
            self.outcome = f"error: {type(exc).__name__}: {exc}"
        else:
            self.outcome = "wrote"


def _reads(table):
    return lambda s: s.startswith("select") and f"from {table}" in s


def _writes(table):
    return lambda s: s.startswith((f"insert into {table}", f"update {table}"))


# --- the helper ----------------------------------------------------------------------------


def test_c4_write_transaction_holds_the_write_lock_and_commits(tmp_path):
    """Neon R2-12: the shared helper opens BEGIN IMMEDIATE and commits at the end."""
    from portraits.db.store import open_test_db, write_transaction

    path = tmp_path / "c4.db"
    conn = open_test_db(path)
    other = _second(path)
    with write_transaction(conn):
        assert conn.in_transaction
        with pytest.raises(sqlite3.OperationalError):
            other.execute("BEGIN IMMEDIATE")
        conn.execute("INSERT INTO schema_migrations (name, applied_at) VALUES ('c4', 'x')")
    assert not conn.in_transaction
    assert other.execute("SELECT 1 FROM schema_migrations WHERE name = 'c4'").fetchone()


def test_c4_write_transaction_rolls_back_on_an_error(tmp_path):
    """Neon R2-12: the helper leaves nothing behind when the block fails."""
    from portraits.db.store import open_test_db, write_transaction

    conn = open_test_db(tmp_path / "c4.db")
    with pytest.raises(RuntimeError, match="boom"):
        with write_transaction(conn):
            conn.execute("INSERT INTO schema_migrations (name, applied_at) VALUES ('c4', 'x')")
            raise RuntimeError("boom")
    assert not conn.in_transaction
    assert conn.execute("SELECT 1 FROM schema_migrations WHERE name = 'c4'").fetchone() is None


def test_c4_write_transaction_inside_a_callers_transaction_leaves_it_to_the_caller(tmp_path):
    """Neon R2-12: "unless the caller already holds a transaction": no BEGIN, no commit."""
    from portraits.db.store import open_test_db, write_transaction

    conn = open_test_db(tmp_path / "c4.db")
    conn.execute("BEGIN IMMEDIATE")
    with write_transaction(conn):
        conn.execute("INSERT INTO schema_migrations (name, applied_at) VALUES ('c4', 'x')")
    assert conn.in_transaction
    conn.rollback()
    assert conn.execute("SELECT 1 FROM schema_migrations WHERE name = 'c4'").fetchone() is None


# --- record_original -----------------------------------------------------------------------


def _entry():
    from portraits.sources.rights_log import RightsEntry

    return RightsEntry(
        teacher_id="emmet-fox", source="commons", source_id="M2600077", seen_at=NOW,
        item_url="https://commons.wikimedia.org/wiki/File:Shared.jpg",
        file_url="https://upload.wikimedia.org/wikipedia/commons/7/77/Shared.jpg",
        licence="Public domain", licence_kind="pd", licence_tier=1,
        credit="Shared, c. 1930. Photographer unknown. Public domain, via Wikimedia Commons.",
        rights_evidence="Public domain", verdict="tier1",
    )


@pytest.mark.parametrize("at", ["read", "write"])
def test_c4_record_original_is_race_free_across_two_connections(tmp_path, at):
    """Neon R2-12: two connections recording the first sighting of the same original: the
    second waits for the first instead of slipping in between its read and its insert (which
    made the first fail with `UNIQUE constraint failed: candidates.candidate_id`)."""
    from portraits.db.store import open_db, open_test_db
    from portraits.sources.rights_log import record_original

    path = tmp_path / "c4.db"
    setup = open_test_db(path)
    h.insert_teacher(setup, "emmet-fox", "Emmet Fox", born=1886, died=1951)
    setup.close()
    first, other = open_db(path), _second(path)

    hook = _Interleave(_reads("candidates") if at == "read" else _writes("candidates"),
                       lambda: record_original(other, _entry()))
    first.set_trace_callback(hook)
    try:
        row = record_original(first, _entry())
    finally:
        first.set_trace_callback(None)

    assert hook.fired, "record_original never touched candidates as expected"
    assert hook.outcome == "blocked", f"the second connection {hook.outcome} meanwhile"
    assert row.candidate_id == "commons:M2600077"
    assert first.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 1
    # Afterwards the second connection records the same original as a second sighting.
    again = record_original(other, _entry())
    assert again.candidate_id == row.candidate_id
    assert first.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 1


def test_c4_record_original_inside_a_callers_transaction_leaves_it_open(tmp_path):
    """Neon R2-12: the caller's transaction isn't committed by `record_original`."""
    from portraits.db.store import open_test_db
    from portraits.sources.rights_log import record_original

    conn = open_test_db(tmp_path / "c4.db")
    h.insert_teacher(conn, "emmet-fox", "Emmet Fox", born=1886, died=1951)
    conn.execute("BEGIN IMMEDIATE")
    record_original(conn, _entry())
    assert conn.in_transaction
    conn.rollback()
    assert conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 0


# --- sync_teachers -------------------------------------------------------------------------


@pytest.mark.parametrize("at", ["read", "write"])
def test_c4_sync_teachers_is_race_free_across_two_connections(tmp_path, at):
    """Neon R2-12: two `portraits sync` runs at once: the second can't add the same teacher
    between the first one's read of `teachers` and its insert (which failed with `UNIQUE
    constraint failed: teachers.teacher_id`)."""
    from portraits.db.store import open_db, open_test_db
    from portraits.teachers.sync import sync_teachers

    path = tmp_path / "c4.db"
    open_test_db(path).close()
    first, other = open_db(path), _second(path)
    text = h.authors_csv(FOX)
    transport = h.Transport()
    client = h.make_client(tmp_path, transport, name="first")
    other_client = h.make_client(tmp_path, transport, name="other")

    def meddle():
        sync_teachers(other, text, client=other_client, commit="2" * 40, now=NOW)

    hook = _Interleave(_reads("teachers") if at == "read" else _writes("teachers"), meddle)
    first.set_trace_callback(hook)
    try:
        report = sync_teachers(first, text, client=client, commit="1" * 40, now=NOW)
    finally:
        first.set_trace_callback(None)

    assert hook.fired, "sync_teachers never touched teachers as expected"
    assert hook.outcome == "blocked", f"the second connection {hook.outcome} meanwhile"
    assert report.added == ["emmet-fox"]
    assert [r[0] for r in first.execute("SELECT teacher_id FROM teachers")] == ["emmet-fox"]
    # The second sync, run afterwards, finds the teacher already there.
    again = sync_teachers(other, text, client=other_client, commit="2" * 40, now=NOW)
    assert again.added == [] and again.unchanged == ["emmet-fox"]
    assert transport.unexpected == []
