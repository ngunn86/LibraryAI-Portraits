"""The job queue: one job per teacher or request, surviving crashes and resuming (RUN-03)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from portraits.db.store import utc_iso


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
    conn.execute("BEGIN IMMEDIATE")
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


def _update(conn: sqlite3.Connection, sql: str, args: tuple) -> None:
    conn.execute(sql, args)
    conn.commit()


def heartbeat(conn: sqlite3.Connection, job_id: int, now: datetime | None = None) -> None:
    """The worker is still on the job."""
    _update(conn, "UPDATE jobs SET heartbeat_at = ? WHERE job_id = ?", (utc_iso(now), job_id))


def set_step(conn: sqlite3.Connection, job_id: int, step: str) -> None:
    """Record the job's last finished step, where it resumes after a crash."""
    _update(conn, "UPDATE jobs SET step = ? WHERE job_id = ?", (step, job_id))


def finish(conn: sqlite3.Connection, job_id: int) -> None:
    _update(conn, "UPDATE jobs SET status = 'done' WHERE job_id = ?", (job_id,))


def fail(conn: sqlite3.Connection, job_id: int, error: str) -> None:
    _update(
        conn, "UPDATE jobs SET status = 'failed', error = ? WHERE job_id = ?", (str(error), job_id)
    )


def reclaim_stale(conn: sqlite3.Connection, now: datetime, timeout_s: float) -> list[int]:
    """Requeue every running job not heard from for over `timeout_s`, keeping its step."""
    cutoff = utc_iso(now - timedelta(seconds=timeout_s))
    conn.execute("BEGIN IMMEDIATE")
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
