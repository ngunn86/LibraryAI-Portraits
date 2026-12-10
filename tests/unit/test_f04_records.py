"""F-04 builder's unit tests: edge cases of the store, queue, cache and context."""

from __future__ import annotations

import hashlib
import sqlite3
import threading
from datetime import UTC, datetime

import pytest

T0 = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC)


def test_f04_two_connections_migrating_one_file_at_once_apply_each_file_once(tmp_path):
    from portraits.db.store import migrate, migration_files, open_db

    path = tmp_path / "race.db"
    errors: list[BaseException] = []
    start = threading.Barrier(4)

    def run() -> None:
        try:
            conn = open_db(path)
            start.wait(timeout=10)
            migrate(conn)
            conn.close()
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert errors == []
    conn = open_db(path)
    names = [r[0] for r in conn.execute("SELECT name FROM schema_migrations")]
    assert sorted(names) == [f.name for f in migration_files()]
    assert conn.execute("SELECT COUNT(*) FROM app_settings").fetchone()[0] == 1


def test_f04_a_failing_migration_leaves_nothing_behind_and_is_not_recorded(tmp_path, monkeypatch):
    import portraits.db.store as store

    schema = tmp_path / "schema"
    schema.mkdir()
    (schema / "0001_init.sql").write_text("CREATE TABLE a (x INTEGER);\n", encoding="utf-8")
    (schema / "0002_bad.sql").write_text(
        "CREATE TABLE b (y INTEGER);\nINSERT INTO nowhere VALUES (1);\n", encoding="utf-8"
    )
    (schema / "notes.sql").write_text("not a migration", encoding="utf-8")
    monkeypatch.setattr(store, "SCHEMA_DIR", schema)

    conn = store.open_db(tmp_path / "bad.db")
    with pytest.raises(sqlite3.OperationalError):
        store.migrate(conn)
    names = [r[0] for r in conn.execute("SELECT name FROM schema_migrations")]
    assert names == ["0001_init.sql"]
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "a" in tables and "b" not in tables


def test_f04_backup_db_replaces_an_older_copy_and_leaves_no_temporary_file(tmp_path):
    from portraits.db.queue import enqueue
    from portraits.db.store import backup_db, open_test_db

    conn = open_test_db(tmp_path / "live.db")
    dest = tmp_path / "copy.db"
    dest.write_bytes(b"an older copy")
    enqueue(conn, "teacher", {"n": 1})
    backup_db(conn, dest)
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith(".")) == []
    copy = sqlite3.connect(dest)
    assert copy.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert copy.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1
    copy.close()


def test_f04_queue_times_are_stored_as_fixed_width_utc_text():
    from portraits.db.queue import claim, enqueue
    from portraits.db.store import open_test_db, utc_iso

    conn = open_test_db()
    enqueue(conn, "teacher", {}, now=T0)
    claim(conn, "w", now=T0)
    row = conn.execute("SELECT created, heartbeat_at FROM jobs").fetchone()
    assert row["created"] == row["heartbeat_at"] == "2026-12-09T02:00:00.000000Z"
    with pytest.raises(ValueError):
        utc_iso(datetime(2026, 12, 9))


def test_f04_cache_key_takes_upper_case_shas_and_refuses_other_strings():
    from portraits.db.cache import cache_key

    sha = hashlib.sha256(b"img").hexdigest()
    a = cache_key([b"img"], "precheck", "m", "1", None, 0)
    assert cache_key([sha.upper()], "precheck", "m", "1", None, 0) == a
    assert cache_key([b"img"], "precheck", "m", "1", "", 0) == a  # an empty note is no note
    with pytest.raises(ValueError):
        cache_key(["prototype/fixtures/a.jpg"], "precheck", "m", "1", None, 0)


def test_f04_put_cached_replaces_a_value():
    from portraits.db.cache import get_cached, put_cached
    from portraits.db.store import open_test_db

    conn = open_test_db()
    put_cached(conn, "k", {"v": 1})
    put_cached(conn, "k", {"v": 2})
    assert get_cached(conn, "k") == {"v": 2}


def test_f04_fake_clock_drives_time_and_monotonic_too():
    from portraits.context import FakeClock

    clock = FakeClock(T0)
    m0, t0 = clock.monotonic(), clock.time()
    clock.sleep(3)
    clock.sleep(-1)  # a negative sleep doesn't move the clock back
    assert clock.monotonic() - m0 == 3
    assert clock.time() - t0 == 3
    assert t0 == T0.timestamp()
    with pytest.raises(ValueError):
        FakeClock(datetime(2026, 12, 9))
    with pytest.raises(ValueError):
        clock.advance(-1)


def test_f04_make_test_ctx_refuses_an_unknown_part_and_keeps_log_records():
    from portraits.context import PortRefused, make_test_ctx

    with pytest.raises(TypeError):
        make_test_ctx(database=None)
    ctx = make_test_ctx()
    ctx.log.info("teacher %s", "charles-fillmore")
    assert ctx.log.records == [("info", "teacher charles-fillmore")]
    with pytest.raises(PortRefused, match="ctx.http.download"):
        ctx.http.download("https://example.org/")


def test_f04_a_worker_that_lost_its_job_to_reclaim_changes_nothing_and_is_told():
    from datetime import timedelta

    from portraits.db.queue import (
        claim,
        enqueue,
        fail,
        finish,
        heartbeat,
        reclaim_stale,
        set_step,
    )
    from portraits.db.store import open_test_db

    conn = open_test_db()
    job_id = enqueue(conn, "teacher", {"teacher_id": "emma-curtis-hopkins"})
    assert claim(conn, "w1", now=T0).id == job_id
    assert set_step(conn, job_id, "gather", worker="w1") is True
    assert reclaim_stale(conn, T0 + timedelta(seconds=200), 60) == [job_id]
    assert claim(conn, "w2", now=T0 + timedelta(seconds=201)).id == job_id
    assert set_step(conn, job_id, "precheck", worker="w2") is True

    # The slow old worker wakes up: none of its writes land, and each says so.
    assert heartbeat(conn, job_id, now=T0 + timedelta(seconds=202), worker="w1") is False
    assert set_step(conn, job_id, "draft", worker="w1") is False
    assert finish(conn, job_id, worker="w1") is False
    assert fail(conn, job_id, "boom", worker="w1") is False
    row = conn.execute("SELECT status, worker, step, error FROM jobs").fetchone()
    assert tuple(row) == ("running", "w2", "precheck", None)

    # A finished job takes no more writes, with or without a worker named.
    assert finish(conn, job_id, worker="w2") is True
    assert set_step(conn, job_id, "late") is False
    assert fail(conn, job_id, "late") is False
    row = conn.execute("SELECT status, step FROM jobs").fetchone()
    assert tuple(row) == ("done", "precheck")


def test_f04_put_cached_refuses_none():
    from portraits.db.cache import put_cached
    from portraits.db.store import open_test_db

    conn = open_test_db()
    with pytest.raises(ValueError):
        put_cached(conn, "k", None)


def test_f04_a_connection_from_open_db_works_in_another_thread(tmp_path):
    from portraits.db.queue import enqueue
    from portraits.db.store import open_test_db

    conn = open_test_db(tmp_path / "threads.db")
    got: list[int] = []
    errors: list[BaseException] = []

    def work() -> None:
        try:
            got.append(enqueue(conn, "teacher", {"n": 1}))
        except BaseException as exc:
            errors.append(exc)

    t = threading.Thread(target=work)
    t.start()
    t.join(timeout=30)
    assert errors == []
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == len(got) == 1
