"""The spend and time ledgers, the cloud caps and the worker card's time budget (RUN-04, RUN-15)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from portraits.db.store import utc_iso

BUDGETS = ("regular", "first_pass", "trial", "trial_examples", "side_by_side")
SUB_BUDGETS = ("trial", "trial_examples", "side_by_side")


class CapReached(Exception):
    """A cloud call would cross a cap; `.cap` names it, and so does the message."""

    def __init__(self, cap: str, message: str) -> None:
        super().__init__(message)
        self.cap = cap


class TimeBudgetReached(Exception):
    """The run has used its night's time on the worker card."""


@dataclass(frozen=True)
class CapVerdict:
    ok: bool
    cap: str | None
    spent_usd: float
    limit_usd: float


@dataclass(frozen=True)
class TimeVerdict:
    over: bool
    used_s: float
    limit_s: float


# --- recording ------------------------------------------------------------------------------


def record_spend(
    db: sqlite3.Connection,
    *,
    run_id: int | None,
    teacher_id: str | None,
    step: str,
    model: str | None,
    dollars: float,
    estimated: bool,
    budget: str,
    at: datetime,
    candidate_id: str | None = None,
    portrait_id: str | None = None,
    seconds: float | None = None,
) -> None:
    """Book one cloud call's cost in F-04's `spend` table (local calls book none)."""
    if budget not in BUDGETS:
        raise ValueError(f"unknown budget {budget!r}; expected one of {', '.join(BUDGETS)}")
    db.execute(
        "INSERT INTO spend (run_id, teacher_id, candidate_id, portrait_id, step, model, route,"
        " dollars, worker_seconds, budget, estimated, at)"
        " VALUES (?, ?, ?, ?, ?, ?, 'cloud', ?, ?, ?, ?, ?)",
        (
            run_id,
            teacher_id,
            candidate_id,
            portrait_id,
            step,
            model,
            float(dollars),
            float(seconds or 0.0),
            budget,
            1 if estimated else 0,
            utc_iso(at),
        ),
    )
    db.commit()


def record_time(
    db: sqlite3.Connection,
    *,
    run_id: int | None,
    teacher_id: str | None,
    step: str,
    backend: str,
    model: str | None,
    seconds: float,
    at: datetime,
) -> None:
    """Add one call's seconds to `worker_time` (`backend`: local, cloud, or another card's own)."""
    db.execute(
        "INSERT INTO worker_time (run_id, teacher_id, step, backend, model, seconds, at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (run_id, teacher_id, step, backend, model, float(seconds), utc_iso(at)),
    )
    db.commit()


# --- the caps -------------------------------------------------------------------------------


def _sum(db: sqlite3.Connection, where: str, params: tuple) -> float:
    row = db.execute(f"SELECT COALESCE(SUM(dollars), 0) FROM spend WHERE {where}", params)
    return float(row.fetchone()[0])


def _run_started(db: sqlite3.Connection, run_id: int | None) -> datetime:
    """The run's start, for the month cap when no `now` is given; never the wall clock."""
    row = None
    if run_id is not None:
        row = db.execute("SELECT started FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None or not row[0]:
        raise ValueError(f"the month cap needs `now` or a started run, not run_id {run_id!r}")
    started = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    return started.astimezone(UTC)


def _night_window(
    db: sqlite3.Connection, settings: Any, run_id: int | None, now: datetime | None = None
) -> tuple[str, str] | None:
    """The run's night (RUN-04, RUN-15): the 24 h from the latest `schedule.hour`:00 UTC at or
    before the run's start (claude, Neon 4.3); for a run with no start on record, the night
    holding `now`. None when neither is known."""
    try:
        when = _run_started(db, run_id)
    except ValueError:
        if now is None:
            return None
        when = now.astimezone(UTC)
    start = when.replace(
        hour=int(settings.value("schedule.hour")), minute=0, second=0, microsecond=0
    )
    if start > when:
        start -= timedelta(days=1)
    return utc_iso(start), utc_iso(start + timedelta(days=1))


def _month_bounds(when: datetime) -> tuple[str, str]:
    start = datetime(when.year, when.month, 1, tzinfo=UTC)
    end = datetime(when.year + (when.month == 12), when.month % 12 + 1, 1, tzinfo=UTC)
    return utc_iso(start), utc_iso(end)


def _spent(
    db: sqlite3.Connection,
    settings: Any,
    cap: str,
    *,
    teacher_id: str | None,
    run_id: int | None,
    now: datetime | None,
):
    """The dollars already counted against `cap`, or None when it doesn't apply to this call."""
    if cap in ("first_pass", *SUB_BUDGETS):
        return _sum(db, "budget = ?", (cap,))
    if cap == "night":
        if run_id is None:
            return None
        # every run's spend in the night window, and the run's own after it (a long run)
        window = _night_window(db, settings, run_id, now)
        if window is None:
            return _sum(db, "budget = 'regular' AND run_id = ?", (run_id,))
        return _sum(
            db,
            "budget = 'regular' AND ((at >= ? AND at < ?) OR run_id = ?)",
            (*window, run_id),
        )
    if cap == "month":
        start, end = _month_bounds(now if now is not None else _run_started(db, run_id))
        return _sum(db, "budget = 'regular' AND at >= ? AND at < ?", (start, end))
    if cap == "teacher_run":
        if teacher_id is None or run_id is None:
            return None
        return _sum(
            db,
            "budget IN ('regular', 'first_pass') AND teacher_id = ? AND run_id = ?",
            (teacher_id, run_id),
        )
    raise ValueError(cap)


def _caps_for(budget: str) -> tuple[str, ...]:
    if budget == "regular":
        return ("night", "month", "teacher_run")
    if budget == "first_pass":
        return ("first_pass", "teacher_run")  # no night cap, and never a month's spend
    if budget in SUB_BUDGETS:
        return (budget,)
    raise ValueError(f"unknown budget {budget!r}; expected one of {', '.join(BUDGETS)}")


def check_caps(
    db: sqlite3.Connection,
    settings: Any,
    *,
    estimate_usd: float,
    budget: str,
    teacher_id: str | None,
    run_id: int | None,
    now: datetime | None = None,
) -> CapVerdict:
    """Whether a cloud call costing up to `estimate_usd` fits under every cap that applies.

    The month cap counts the calendar month (UTC) of `now`, the call's time from `ctx.clock`;
    without it, the month of the run's start."""
    last = CapVerdict(True, None, 0.0, 0.0)
    for cap in _caps_for(budget):
        spent = _spent(db, settings, cap, teacher_id=teacher_id, run_id=run_id, now=now)
        if spent is None:
            continue
        limit = float(settings.value(f"budgets.{cap}"))
        # a small tolerance, so sums of float dollars don't refuse a call that fits exactly
        if spent + float(estimate_usd) > limit + 1e-9:
            return CapVerdict(False, cap, spent, limit)
        last = CapVerdict(True, None, spent, limit)
    return last


def check_time(
    db: sqlite3.Connection, settings: Any, *, run_id: int | None, now: datetime | None = None
) -> TimeVerdict:
    """The night's worker-card seconds (every backend but `cloud` and `cpu`: CPU-only steps don't
    use the card, RUN-15) against its budget. The night is the run's night window, whichever run
    booked the time, plus the run's own time after it (Neon 4.3); the budget is reached at the
    limit. `now` (the caller's clock) places a run with no start on record."""
    limit = float(settings.value("worker_card.max_minutes_per_night")) * 60.0
    card = "backend NOT IN ('cloud', 'cpu')"
    window = _night_window(db, settings, run_id, now) if run_id is not None else None
    if window is None:
        where, params = f"run_id IS ? AND {card}", (run_id,)
    else:
        where, params = f"((at >= ? AND at < ?) OR run_id = ?) AND {card}", (*window, run_id)
    row = db.execute(
        f"SELECT COALESCE(SUM(seconds), 0) FROM worker_time WHERE {where}", params
    ).fetchone()
    used = float(row[0])
    return TimeVerdict(used >= limit, used, limit)
