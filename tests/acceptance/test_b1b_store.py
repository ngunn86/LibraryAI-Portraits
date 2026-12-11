"""B1B regression tests, Neon 1.6: thread checks, `migrate`'s first table, and opening at once.

Gemini Neon's milestone audit, finding 1.6 (RUN-02, RUN-07, RUN-12), as triaged in
`brain/reviews/phases-1-4-gemini-triage.md`: `check_same_thread` turned off only in
`open_test_db`; `schema_migrations` created inside the immediate transaction; the busy timeout
set before WAL. The finding names this as the real cause of F-04's flaky two-connection
migration test.

Shapes this file fixes:

- `portraits.db.store.open_db(path, *, check_same_thread=True)`: by default a connection from
  `open_db` keeps Python's same-thread guard (using it from another thread raises
  `sqlite3.ProgrammingError` and changes nothing). The keyword `check_same_thread=False` turns
  the guard off; `open_test_db(path=None)` passes it, so test connections (in memory or on a
  file) still work from another thread, as Phase 4's `run_with_limit` helper needs.
- `open_db` sets the busy timeout with an explicit `PRAGMA busy_timeout = <ms>` statement (at
  least 1000 ms; `BUSY_TIMEOUT_S` * 1000 is the plain choice) before its
  `PRAGMA journal_mode = WAL` statement (observed through the connection's trace callback).
- `open_db` waits for the switch to WAL when another connection holds the file, instead of
  failing at once with "database is locked". SQLite refuses that switch without calling the busy
  handler when another connection holds a write lock (the deadlock rule), so the busy timeout
  alone doesn't make it wait: the switch is retried until it succeeds or `BUSY_TIMEOUT_S` runs
  out. This is what made two connections opening a new file at once fail.
- `migrate(conn)` runs `CREATE TABLE IF NOT EXISTS schema_migrations ...` inside a
  `BEGIN IMMEDIATE` transaction (the last transaction statement traced before it is a
  `BEGIN IMMEDIATE`, not a `COMMIT`/`ROLLBACK`/`END`).
"""

from __future__ import annotations

import re
import sqlite3
import threading


def _in_thread(fn):
    """Run `fn` on another thread; return (result, exception)."""
    out: dict[str, object] = {}

    def run() -> None:
        try:
            out["result"] = fn()
        except BaseException as exc:  # reported to the test
            out["error"] = exc

    t = threading.Thread(target=run)
    t.start()
    t.join(timeout=60)
    assert not t.is_alive(), "the thread never finished"
    return out.get("result"), out.get("error")


def _trace_connections(monkeypatch):
    """Record every SQL statement of every connection opened from here on, in order."""
    import portraits.db.store as store

    seen: list[str] = []
    real_connect = sqlite3.connect

    def connect(*args, **kwargs):
        conn = real_connect(*args, **kwargs)
        conn.set_trace_callback(seen.append)
        return conn

    monkeypatch.setattr(store.sqlite3, "connect", connect)
    return seen


def _plain(statement: str) -> str:
    """A traced statement without its SQL comments and spaces, upper-cased."""
    lines = [line.split("--", 1)[0] for line in statement.splitlines()]
    return " ".join(" ".join(lines).split()).upper()


# --- part 1: the same-thread guard ------------------------------------------------------------


def test_b1b_open_db_keeps_the_same_thread_guard_by_default(tmp_path):
    """Neon 1.6 part 1: a connection from `open_db` used from another thread raises
    sqlite3.ProgrammingError, and nothing is written."""
    from portraits.db.store import migrate, open_db

    path = tmp_path / "guard.db"
    conn = open_db(path)
    migrate(conn)

    def write():
        conn.execute(
            "INSERT INTO jobs (kind, params, priority, status, created) "
            "VALUES ('teacher', '{}', 0, 'queued', '2026-12-09T02:00:00.000000Z')"
        )
        conn.commit()

    _, error = _in_thread(write)
    assert isinstance(error, sqlite3.ProgrammingError)
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
    conn.close()


def test_b1b_only_the_keyword_and_open_test_db_turn_the_guard_off(tmp_path):
    """Neon 1.6 part 1: `open_db(path, check_same_thread=False)` and `open_test_db` (file and
    in memory) give connections usable from another thread."""
    from portraits.db.queue import enqueue
    from portraits.db.store import migrate, open_db, open_test_db

    loose = open_db(tmp_path / "loose.db", check_same_thread=False)
    migrate(loose)
    test_file = open_test_db(tmp_path / "test.db")
    test_memory = open_test_db()

    for conn in (loose, test_file, test_memory):
        job_id, error = _in_thread(lambda c=conn: enqueue(c, "teacher", {"n": 1}))
        assert error is None
        assert (
            conn.execute("SELECT status FROM jobs WHERE job_id = ?", (job_id,)).fetchone()[0]
            == "queued"
        )
        conn.close()


# --- part 2: the busy timeout, migrate's first table, and opening at once ----------------------


def test_b1b_open_db_sets_the_busy_timeout_before_switching_to_wal(tmp_path, monkeypatch):
    """Neon 1.6 part 2: `open_db` sets `PRAGMA busy_timeout` (at least 1000 ms) before
    `PRAGMA journal_mode = WAL`."""
    from portraits.db.store import open_db

    seen = _trace_connections(monkeypatch)
    conn = open_db(tmp_path / "order.db")
    conn.close()

    plain = [_plain(s) for s in seen]
    wal = [i for i, s in enumerate(plain) if re.match(r"PRAGMA JOURNAL_MODE\s*=\s*'?WAL", s)]
    busy = [
        (i, int(m.group(1)))
        for i, s in enumerate(plain)
        if (m := re.match(r"PRAGMA BUSY_TIMEOUT\s*=\s*(\d+)", s))
    ]
    assert wal, f"no switch to WAL was traced: {plain}"
    assert busy, f"no PRAGMA busy_timeout statement was traced: {plain}"
    assert busy[0][0] < wal[0], f"the busy timeout is set after the switch to WAL: {plain}"
    assert busy[0][1] >= 1000


def test_b1b_migrate_creates_its_table_inside_begin_immediate(tmp_path, monkeypatch):
    """Neon 1.6 part 2: `migrate` creates `schema_migrations` inside `BEGIN IMMEDIATE`, not in
    a deferred transaction of its own."""
    from portraits.db.store import migrate, open_db

    seen = _trace_connections(monkeypatch)
    conn = open_db(tmp_path / "fresh.db")
    migrate(conn)
    conn.close()

    plain = [_plain(s) for s in seen]
    create = [
        i
        for i, s in enumerate(plain)
        if re.match(r"CREATE TABLE (IF NOT EXISTS )?\"?SCHEMA_MIGRATIONS\b", s)
    ]
    assert create, f"schema_migrations was never created: {plain}"
    control = [s for s in plain[: create[0]] if re.match(r"(BEGIN|COMMIT|END|ROLLBACK)\b", s)]
    assert control and re.match(r"BEGIN IMMEDIATE\b", control[-1]), (
        f"schema_migrations is created outside BEGIN IMMEDIATE: {control}"
    )


def test_b1b_open_db_waits_for_the_switch_to_wal_while_another_connection_writes(tmp_path):
    """Neon 1.6 part 2 (the F-04 flake): opening a new file while another connection holds its
    write lock waits for it, then migrates, instead of failing at once with "database is
    locked"."""
    from portraits.db.store import migrate, migration_files, open_db

    path = tmp_path / "busy.db"
    # Another connection, mid-write on the file (as a second `open_db` is part-way through its
    # own switch to WAL); it finishes a moment later, well within the busy timeout.
    other = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    other.execute("CREATE TABLE elsewhere (x INTEGER)")
    other.execute("BEGIN IMMEDIATE")
    other.execute("INSERT INTO elsewhere VALUES (1)")
    release = threading.Timer(0.3, lambda: other.execute("COMMIT"))
    release.start()
    try:

        def open_and_migrate():
            conn = open_db(path)
            try:
                applied = migrate(conn)
                mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            finally:
                conn.close()
            return applied, mode

        result, error = _in_thread(open_and_migrate)
    finally:
        release.join(timeout=30)
        other.close()

    assert error is None, f"open_db didn't wait for the other connection: {error!r}"
    applied, mode = result
    assert mode == "wal"
    assert applied == [f.name for f in migration_files()]


def test_b1b_connections_opening_and_migrating_a_new_file_at_once_all_succeed(tmp_path):
    """Neon 1.6 part 2 (the F-04 flake, as it happens): several threads opening and migrating
    the same new file at once all succeed, and each migration is applied once."""
    from portraits.db.store import migrate, migration_files, open_db

    for trial in range(10):
        path = tmp_path / f"race-{trial}.db"
        errors: list[BaseException] = []
        start = threading.Barrier(4)

        def run(p=path, errs=errors, go=start) -> None:
            try:
                go.wait(timeout=10)
                conn = open_db(p)
                migrate(conn)
                conn.close()
            except BaseException as exc:  # reported below
                errs.append(exc)

        threads = [threading.Thread(target=run) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        assert not any(t.is_alive() for t in threads)
        assert errors == [], f"trial {trial}: {errors!r}"
        conn = open_db(path)
        names = sorted(r[0] for r in conn.execute("SELECT name FROM schema_migrations"))
        assert names == [f.name for f in migration_files()]
        conn.close()
