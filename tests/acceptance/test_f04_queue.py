"""F-04 acceptance: the job queue survives crashes and resumes at the last finished step (RUN-03).

Shapes this file fixes (F-04 card; where it's silent, the plainest choice, named here):

- `portraits.db.queue`:
  - `enqueue(conn, kind, params, priority=0) -> int`: the new job's id; `params` is a
    JSON-serialisable dict.
  - `claim(conn, worker, now=None) -> Job | None`: under `BEGIN IMMEDIATE`, the queued job with
    the highest priority, then the oldest (enqueued first); marks it `running` for `worker` with
    its heartbeat at `now`. `None` when nothing is queued. `now` is an aware `datetime`
    (`None` means the system clock), added beside the card's signature so tests use a fake clock.
  - `heartbeat(conn, job_id, now=None)`: refreshes the heartbeat to `now`.
  - `set_step(conn, job_id, step)`: records `step` as the job's last finished step.
  - `finish(conn, job_id)`: status `done`; `fail(conn, job_id, error)`: status `failed`, with
    the error text. Neither is claimed again.
  - `reclaim_stale(conn, now, timeout_s) -> list[int]`: every `running` job whose heartbeat is
    more than `timeout_s` seconds before `now` goes back to `queued`, keeping its step; returns
    their ids.
  - `Job`: attributes `id`, `kind`, `params` (the dict, decoded), `priority`, `step` (the last
    finished step, `None` before any) and `worker`.
- The `jobs` table's `status` takes `queued`, `running`, `done`, `failed`; `error` holds a
  failure's text (see test_f04_schema.py).
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

T0 = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC)


def _status(conn, job_id):
    return conn.execute("SELECT status FROM jobs WHERE job_id = ?", (job_id,)).fetchone()[0]


def test_f04_a_queued_job_is_claimed_once_with_its_params():
    from portraits.db.queue import claim, enqueue
    from portraits.db.store import open_test_db

    conn = open_test_db()
    job_id = enqueue(conn, "teacher", {"teacher_id": "charles-fillmore"})
    job = claim(conn, "w1", now=T0)
    assert job is not None
    assert job.id == job_id
    assert job.kind == "teacher"
    assert job.params == {"teacher_id": "charles-fillmore"}
    assert job.step is None
    assert job.worker == "w1"
    assert _status(conn, job_id) == "running"
    assert claim(conn, "w2", now=T0) is None


def test_f04_a_job_queued_with_a_higher_priority_is_claimed_before_older_ones():
    from portraits.db.queue import claim, enqueue
    from portraits.db.store import open_test_db

    conn = open_test_db()
    first = enqueue(conn, "teacher", {"n": 1})
    second = enqueue(conn, "teacher", {"n": 2})
    urgent = enqueue(conn, "request", {"n": 3}, priority=10)

    order = [claim(conn, "w", now=T0).id for _ in range(3)]
    assert order == [urgent, first, second]
    assert claim(conn, "w", now=T0) is None


def test_f04_two_workers_claiming_at_once_on_two_connections_never_get_the_same_job(tmp_path):
    from portraits.db.queue import claim, enqueue
    from portraits.db.store import open_db, open_test_db

    path = tmp_path / "queue.db"
    setup = open_test_db(path)
    ids = {enqueue(setup, "teacher", {"n": i}) for i in range(40)}
    setup.close()

    # Interleaved, deterministic: two connections, one job each.
    a, b = open_db(path), open_db(path)
    ja, jb = claim(a, "a", now=T0), claim(b, "b", now=T0)
    assert ja is not None and jb is not None and ja.id != jb.id
    a.close()
    b.close()

    # At once, on two threads, each with its own connection.
    got: dict[str, list[int]] = {"a": [], "b": []}
    errors: list[BaseException] = []
    start = threading.Barrier(2)

    def worker(name: str) -> None:
        try:
            conn = open_db(path)
            start.wait(timeout=10)
            while (job := claim(conn, name, now=T0)) is not None:
                got[name].append(job.id)
            conn.close()
        except BaseException as exc:  # reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in got]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not any(t.is_alive() for t in threads), "a worker never finished claiming"
    assert errors == []

    claimed = got["a"] + got["b"] + [ja.id, jb.id]
    assert len(claimed) == len(set(claimed)), "a job was claimed twice"
    assert set(claimed) == ids


def test_f04_a_job_whose_worker_stops_heartbeating_is_claimed_again_and_resumes_at_its_step():
    from portraits.db.queue import claim, enqueue, heartbeat, reclaim_stale, set_step
    from portraits.db.store import open_test_db

    conn = open_test_db()
    job_id = enqueue(conn, "teacher", {"teacher_id": "emma-curtis-hopkins"})
    job = claim(conn, "worker-1", now=T0)
    set_step(conn, job.id, "gather")
    set_step(conn, job.id, "precheck")

    # Still within the limit: nothing is reclaimed.
    assert reclaim_stale(conn, T0 + timedelta(seconds=30), 60) == []
    heartbeat(conn, job.id, now=T0 + timedelta(seconds=50))
    assert reclaim_stale(conn, T0 + timedelta(seconds=100), 60) == []
    assert claim(conn, "worker-2", now=T0 + timedelta(seconds=100)) is None

    # The worker stops: no heartbeat past the limit, so the job goes back to the queue.
    assert reclaim_stale(conn, T0 + timedelta(seconds=200), 60) == [job_id]
    assert _status(conn, job_id) == "queued"

    again = claim(conn, "worker-2", now=T0 + timedelta(seconds=201))
    assert again is not None
    assert again.id == job_id
    assert again.worker == "worker-2"
    assert again.step == "precheck"
    assert again.params == {"teacher_id": "emma-curtis-hopkins"}


def test_f04_finished_and_failed_jobs_are_never_claimed_or_reclaimed():
    from portraits.db.queue import claim, enqueue, fail, finish, reclaim_stale
    from portraits.db.store import open_test_db

    conn = open_test_db()
    done_id = enqueue(conn, "teacher", {"n": 1})
    bad_id = enqueue(conn, "teacher", {"n": 2})
    finish(conn, claim(conn, "w", now=T0).id)
    fail(conn, claim(conn, "w", now=T0).id, "source unreachable")

    assert _status(conn, done_id) == "done"
    assert _status(conn, bad_id) == "failed"
    error = conn.execute("SELECT error FROM jobs WHERE job_id = ?", (bad_id,)).fetchone()[0]
    assert "source unreachable" in error

    assert reclaim_stale(conn, T0 + timedelta(days=1), 60) == []
    assert claim(conn, "w", now=T0 + timedelta(days=1)) is None
