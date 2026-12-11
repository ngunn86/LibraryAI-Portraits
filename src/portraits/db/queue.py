"""The job queue: one job per teacher or request, surviving crashes and resuming (RUN-03)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from portraits.db.store import utc_iso


def _begin_immediate(conn: sqlite3.Connection, what: str) -> None:
    """Start the write transaction `claim` and `reclaim_stale` need, refusing inside another.

    Inside a caller's open transaction, `BEGIN IMMEDIATE` would fail (or, done by hand, the
    commit would carry the caller's unfinished work with it), so the caller's transaction is left
    as it was and the call is refused.
    """
    if conn.in_transaction:
        raise RuntimeError(f"{what} needs a connection with no open transaction; commit first")
    conn.execute("BEGIN IMMEDIATE")


@dataclass(frozen=True)
class Job:
    id: int
    kind: str
    params: dict[str, Any]
    priority: int
    step: str | None
    worker: str | None


def enqueue(
    conn: sqlite3.Connection,
    kind: str,
    params: dict[str, Any],
    priority: int = 0,
    now: datetime | None = None,
) -> int:
    """Queue a job; return its id."""
    cur = conn.execute(
        "INSERT INTO jobs (kind, params, priority, status, created) VALUES (?, ?, ?, 'queued', ?)",
        (kind, json.dumps(params, sort_keys=True), priority, utc_iso(now)),
    )
    conn.commit()
    return cur.lastrowid


def claim(conn: sqlite3.Connection, worker: str, now: datetime | None = None) -> Job | None:
    """Take the queued job with the highest priority, then the oldest; None when none is queued."""
    _begin_immediate(conn, "claim")
    try:
        row = conn.execute(
            "SELECT job_id, kind, params, priority, step FROM jobs WHERE status = 'queued' "
            "ORDER BY priority DESC, job_id LIMIT 1"
        ).fetchone()
        if row is None:
            conn.commit()
            return None
        conn.execute(
            "UPDATE jobs SET status = 'running', worker = ?, heartbeat_at = ? WHERE job_id = ?",
            (worker, utc_iso(now), row[0]),
        )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return Job(
        id=row[0],
        kind=row[1],
        params=json.loads(row[2]),
        priority=row[3],
        step=row[4],
        worker=worker,
    )


def _update(
    conn: sqlite3.Connection, sets: str, args: tuple, job_id: int, worker: str | None
) -> bool:
    """Update a running job (held by `worker`, when given); False if it isn't held any more.

    After `reclaim_stale` a slow old worker may still be running: its writes then change nothing,
    and the False tells it to stop.
    """
    sql = f"UPDATE jobs SET {sets} WHERE job_id = ? AND status = 'running'"
    params = (*args, job_id)
    if worker is not None:
        sql += " AND worker = ?"
        params = (*params, worker)
    cur = conn.execute(sql, params)
    conn.commit()
    return cur.rowcount > 0


def heartbeat(
    conn: sqlite3.Connection, job_id: int, now: datetime | None = None, *, worker: str | None = None
) -> bool:
    """The worker is still on the job."""
    return _update(conn, "heartbeat_at = ?", (utc_iso(now),), job_id, worker)


def set_step(
    conn: sqlite3.Connection, job_id: int, step: str, *, worker: str | None = None
) -> bool:
    """Record the job's last finished step, where it resumes after a crash."""
    return _update(conn, "step = ?", (step,), job_id, worker)


def finish(conn: sqlite3.Connection, job_id: int, *, worker: str | None = None) -> bool:
    return _update(conn, "status = 'done'", (), job_id, worker)


def fail(
    conn: sqlite3.Connection, job_id: int, error: str, *, worker: str | None = None
) -> bool:
    return _update(conn, "status = 'failed', error = ?", (str(error),), job_id, worker)


def reclaim_stale(conn: sqlite3.Connection, now: datetime, timeout_s: float) -> list[int]:
    """Requeue every running job not heard from for over `timeout_s`, keeping its step."""
    cutoff = utc_iso(now - timedelta(seconds=timeout_s))
    _begin_immediate(conn, "reclaim_stale")
    try:
        ids = [
            r[0]
            for r in conn.execute(
                "SELECT job_id FROM jobs WHERE status = 'running' "
                "AND (heartbeat_at IS NULL OR heartbeat_at < ?) ORDER BY job_id",
                (cutoff,),
            )
        ]
        conn.executemany(
            "UPDATE jobs SET status = 'queued', worker = NULL WHERE job_id = ?",
            [(i,) for i in ids],
        )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return ids
