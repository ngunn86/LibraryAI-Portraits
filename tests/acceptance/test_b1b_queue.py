"""B1B regression tests, Neon 1.3: `claim` and `reclaim_stale` inside a caller's transaction.

Gemini Neon's milestone audit, finding 1.3 (RUN-02, RUN-07), as triaged in
`brain/reviews/phases-1-4-gemini-triage.md`: refuse when `conn.in_transaction`; *claude*:
`worker=` stays optional on `heartbeat`, `set_step`, `finish` and `fail` (F-04's locked tests
call them without it), so making it required is declined and not tested here.

Shapes this file fixes:

- `portraits.db.queue.claim(conn, worker, now=None)` and
  `portraits.db.queue.reclaim_stale(conn, now, timeout_s)` raise `RuntimeError` (or a subclass)
  when `conn.in_transaction` is true on entry, before issuing `BEGIN IMMEDIATE`. The refusal
  changes nothing: the caller's transaction stays open with its uncommitted work, and no job
  changes (a queued job stays queued with no worker; a stale running job stays running with its
  worker).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

T0 = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC)


def _open_caller_transaction(conn):
    """Leave `conn` part-way through a transaction of the caller's own (uncommitted work)."""
    conn.execute(
        "INSERT INTO step_cache (key, value, created) "
        "VALUES ('callers-own', '1', '2026-12-09T02:00:00.000000Z')"
    )
    assert conn.in_transaction


def _job(conn, job_id):
    row = conn.execute("SELECT status, worker FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    return tuple(row)


def test_b1b_claim_refuses_inside_a_callers_transaction_and_keeps_it(tmp_path):
    """Neon 1.3: `claim` refuses with RuntimeError when the caller's connection is already in a
    transaction, leaving that transaction (and the queue) as they were."""
    from portraits.db.queue import claim, enqueue
    from portraits.db.store import open_db, open_test_db

    path = tmp_path / "queue.db"
    conn = open_test_db(path)
    job_id = enqueue(conn, "teacher", {"teacher_id": "charles-fillmore"})
    _open_caller_transaction(conn)

    with pytest.raises(RuntimeError):
        claim(conn, "w1", now=T0)

    # The caller's transaction is still open, with its work in it.
    assert conn.in_transaction
    assert (
        conn.execute("SELECT value FROM step_cache WHERE key = 'callers-own'").fetchone()
        is not None
    )
    # Nothing of the queue changed, seen from another connection too.
    other = open_db(path)
    try:
        assert _job(other, job_id) == ("queued", None)
    finally:
        other.close()
    conn.commit()
    assert _job(conn, job_id) == ("queued", None)
    assert (
        conn.execute("SELECT value FROM step_cache WHERE key = 'callers-own'").fetchone()
        is not None
    )
    conn.close()


def test_b1b_reclaim_stale_refuses_inside_a_callers_transaction_and_keeps_it(tmp_path):
    """Neon 1.3: `reclaim_stale` refuses with RuntimeError when the caller's connection is
    already in a transaction; the stale job stays running and the caller's work stays."""
    from portraits.db.queue import claim, enqueue, reclaim_stale
    from portraits.db.store import open_db, open_test_db

    path = tmp_path / "queue.db"
    conn = open_test_db(path)
    job_id = enqueue(conn, "teacher", {"teacher_id": "emma-curtis-hopkins"})
    assert claim(conn, "w1", now=T0).id == job_id
    _open_caller_transaction(conn)

    with pytest.raises(RuntimeError):
        reclaim_stale(conn, T0 + timedelta(seconds=600), 60)

    assert conn.in_transaction
    assert (
        conn.execute("SELECT value FROM step_cache WHERE key = 'callers-own'").fetchone()
        is not None
    )
    other = open_db(path)
    try:
        assert _job(other, job_id) == ("running", "w1")
    finally:
        other.close()
    conn.commit()
    assert _job(conn, job_id) == ("running", "w1")
    conn.close()


def test_b1b_claim_and_reclaim_still_work_once_the_caller_has_committed(tmp_path):
    """Neon 1.3: the refusal is only for an open transaction: after the caller commits, both
    run as before (and `heartbeat`, `set_step`, `finish` still take no `worker=`)."""
    from portraits.db.queue import claim, enqueue, finish, heartbeat, reclaim_stale, set_step
    from portraits.db.store import open_test_db

    conn = open_test_db(tmp_path / "queue.db")
    job_id = enqueue(conn, "teacher", {"n": 1})
    _open_caller_transaction(conn)
    with pytest.raises(RuntimeError):
        claim(conn, "w1", now=T0)
    conn.commit()

    job = claim(conn, "w1", now=T0)
    assert job is not None and job.id == job_id
    assert reclaim_stale(conn, T0 + timedelta(seconds=600), 60) == [job_id]
    job = claim(conn, "w2", now=T0 + timedelta(seconds=600))
    assert job.id == job_id
    assert heartbeat(conn, job_id, now=T0 + timedelta(seconds=601))
    assert set_step(conn, job_id, "gather")
    assert finish(conn, job_id)
    assert _job(conn, job_id) == ("done", "w2")
    conn.close()
