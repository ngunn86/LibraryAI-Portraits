"""Batch B4a, regression tests for Gemini Neon's finding 4.3, part 4 (RUN-04, RUN-15): the night.

Neon 4.3 (4): RUN-04 caps regular cloud spend at $10 a night and RUN-15 the worker card at 240
minutes a night, but the `night` cap and `check_time` count only the run `run_id`: a second run
started the same night (a manual `portraits run` after the nightly finished or crashed) gets a
fresh $10 and 240 minutes. And `check_time` answers over only once the time *passes* the
budget. The accepted fix: the night is the run's night window, and `check_time` uses `>=`.

Shapes fixed here (Claude's choice where the triage is silent):
- **The night window** of a run is the 24 hours starting at the latest `schedule.hour`:00 (UTC,
  as every time the database stores) at or before the run's `started` (F-04's `runs`). With
  `schedule.hour` 1: a run started at 23:00 on 9 December and one started at 00:30 on 10
  December share the night that began at 01:00 on 9 December; a run started at 01:00 on 10
  December begins a new night (the window's start is inclusive).
- `check_caps(..., budget="regular", run_id=R)`: the `night` cap counts the `regular` dollars
  booked (`at`) in R's night window, whichever run booked them (and R's own). The month,
  teacher, first-pass and sub-budget caps are unchanged (F-17).
- `check_time(db, settings, *, run_id=R)`: counts the worker-card seconds (every backend but
  `cloud` and `cpu`, B4b) booked (`at`) in R's night window, whichever run booked them (and R's
  own); `.over` is `used_s >= limit_s`.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "b4a" / "b4a_helpers.py"


def _load():
    name = "b4a_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


B = _load()
h = B.f17()

MODEL = "anthropic/claude-haiku-5.5"
EVENING = datetime(2026, 12, 9, 23, 0, tzinfo=UTC)  # night of 9 Dec (from 01:00 on 9 Dec)
AFTER_MIDNIGHT = datetime(2026, 12, 10, 0, 30, tzinfo=UTC)  # still the night of 9 Dec
NEXT_NIGHT = datetime(2026, 12, 10, 1, 0, tzinfo=UTC)  # the night of 10 Dec begins


def _db_and_settings():
    from portraits.config import load_settings
    from portraits.db.store import open_test_db

    return open_test_db(), load_settings(overrides={"schedule.hour": 1})


def _book(db, run_id, dollars, at, teacher="seed-teacher", budget="regular"):
    from portraits.models.ledger import record_spend

    h.add_teacher(db, teacher)
    record_spend(
        db,
        run_id=run_id,
        teacher_id=teacher,
        step="precheck",
        model=MODEL,
        dollars=dollars,
        estimated=False,
        budget=budget,
        at=at,
    )


def _caps(db, settings, run_id, *, estimate=0.5, teacher="caller"):
    from portraits.models.ledger import check_caps

    h.add_teacher(db, teacher)
    return check_caps(
        db,
        settings,
        estimate_usd=estimate,
        budget="regular",
        teacher_id=teacher,
        run_id=run_id,
    )


def _time(db, run_id, seconds, at, backend="local"):
    from portraits.models.ledger import record_time

    h.add_teacher(db, "seed-teacher")
    record_time(
        db,
        run_id=run_id,
        teacher_id="seed-teacher",
        step="precheck",
        backend=backend,
        model="qwen3.8-27b",
        seconds=seconds,
        at=at,
    )


def test_b4a_a_second_run_the_same_night_shares_the_nights_10_dollars(tmp_path):
    """Neon 4.3 (4): the night cap counted only the run, so a second run started the same night
    got a fresh $10. Run A (23:00) spent $9.60; run B (00:30, same night) can't spend $0.50."""
    db, settings = _db_and_settings()
    run_a = h.add_run(db, EVENING)
    _book(db, run_a, 9.6, datetime(2026, 12, 9, 23, 30, tzinfo=UTC))
    run_b = h.add_run(db, AFTER_MIDNIGHT)

    verdict = _caps(db, settings, run_b)
    assert verdict.ok is False
    assert verdict.cap == "night"
    assert verdict.spent_usd == pytest.approx(9.6)


def test_b4a_the_next_night_starts_at_the_schedule_hour(tmp_path):
    """Neon 4.3 (4): a run started at `schedule.hour` (01:00) begins a new night, with its own
    $10, while the evening's spend still fills the old night."""
    db, settings = _db_and_settings()
    run_a = h.add_run(db, EVENING)
    _book(db, run_a, 9.6, datetime(2026, 12, 9, 23, 30, tzinfo=UTC))
    run_b = h.add_run(db, AFTER_MIDNIGHT)
    _book(db, run_b, 0.3, datetime(2026, 12, 10, 0, 45, tzinfo=UTC))
    run_c = h.add_run(db, NEXT_NIGHT)

    assert _caps(db, settings, run_c).ok is True
    assert _caps(db, settings, run_b).ok is False  # 9.90 + 0.50 in the night of 9 Dec


def test_b4a_a_second_run_the_same_night_shares_the_worker_cards_240_minutes(tmp_path):
    """Neon 4.3 (4): `check_time` counted only the run. Run A used 200 minutes, run B (same
    night) 50: the night has used 250 of its 240 minutes, so run B is over. A run the next night
    is not."""
    from portraits.models.ledger import check_time

    db, settings = _db_and_settings()
    limit_s = settings.value("worker_card.max_minutes_per_night") * 60
    run_a = h.add_run(db, EVENING)
    _time(db, run_a, 200 * 60, datetime(2026, 12, 9, 23, 30, tzinfo=UTC))
    run_b = h.add_run(db, AFTER_MIDNIGHT)
    _time(db, run_b, 50 * 60, datetime(2026, 12, 10, 0, 45, tzinfo=UTC))
    _time(db, run_b, 9999, datetime(2026, 12, 10, 0, 50, tzinfo=UTC), backend="cloud")

    verdict = check_time(db, settings, run_id=run_b)
    assert verdict.used_s == pytest.approx(250 * 60)
    assert verdict.limit_s == pytest.approx(limit_s)
    assert verdict.over is True

    run_c = h.add_run(db, NEXT_NIGHT)
    later = check_time(db, settings, run_id=run_c)
    assert later.over is False
    assert later.used_s == pytest.approx(0)


def test_b4a_the_time_budget_is_reached_at_exactly_240_minutes(tmp_path):
    """Neon 4.3 (4): `check_time` used `used > limit`; at exactly 240 minutes the budget is
    reached (`>=`)."""
    from portraits.models.ledger import check_time

    db, settings = _db_and_settings()
    limit_s = settings.value("worker_card.max_minutes_per_night") * 60
    run_id = h.add_run(db, h.T0)
    _time(db, run_id, limit_s, h.T0)

    verdict = check_time(db, settings, run_id=run_id)
    assert verdict.used_s == pytest.approx(limit_s)
    assert verdict.over is True
