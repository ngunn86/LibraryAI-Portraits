"""F-17 acceptance tests, part 3: the ledgers and the budgets (RUN-04, RUN-15's time record),
and the migration `0100_f17_worker_time.sql`.

Shapes these tests fix (all in `src/portraits/models/ledger.py`; where the card is silent, the
plainest choice, fixed here):

- `record_spend(db, *, run_id, teacher_id, step, model, dollars, estimated, budget, at,
  candidate_id=None, portrait_id=None, seconds=None)`: adds one row to F-04's `spend` table with
  `route` `cloud` (only cloud calls cost money; local calls book no spend row), `dollars`,
  `estimated` (0/1), `budget` (`regular`, `first_pass`, `trial`, `trial_examples`,
  `side_by_side`; anything else raises `ValueError`) and `at` (ISO 8601 text of the aware
  `datetime` given). It commits.
- `record_time(db, *, run_id, teacher_id, step, backend, model, seconds, at)`: adds one row to
  `worker_time`. `backend` is `local` (llama-server) or `cloud` (OpenRouter) for the model
  client; other cards record their own (F-19: for example `onnx`, `comfyui`). It commits.
- `check_caps(db, settings, *, estimate_usd, budget, teacher_id, run_id) -> CapVerdict`, with
  `.ok` (bool), `.cap` (`None` when ok; otherwise the name of a cap the call would cross),
  `.spent_usd` and `.limit_usd`. A call fits a cap when the dollars already counted against it
  plus `estimate_usd` are at most its limit. The caps (limits from F-51's `budgets.*`):
    - `first_pass` (`budgets.first_pass`, $100): every `first_pass` dollar ever booked;
    - `night` (`budgets.night`, $10): the `regular` dollars booked in the night window of the
      run `run_id`, whichever run booked them (ruling 2026-12-10, Neon 4.3);
    - `month` (`budgets.month`, $30): the `regular` dollars booked (`at`) in the UTC calendar
      month of the run `run_id`'s `started` time (from F-04's `runs`);
    - `teacher_run` (`budgets.teacher_run`, $2): the `regular` and `first_pass` dollars of
      `teacher_id` in the run `run_id` (skipped when `teacher_id` is `None`);
    - `trial` ($27), `trial_examples` ($3), `side_by_side` ($10): every dollar ever booked to
      that budget.
  Which caps apply depends on `budget`: `regular` → night, month and teacher_run;
  `first_pass` → first_pass and teacher_run (no night cap while the first pass is active, and
  first-pass spend never counts toward a month); `trial`, `trial_examples`, `side_by_side` →
  only their own cap (their spend counts toward no other cap).
- `CapReached(Exception)`: `.cap` (the name above), its message naming the cap.
- `check_time(db, settings, *, run_id) -> TimeVerdict`, with `.over` (bool), `.used_s` and
  `.limit_s`: the run's worker-card seconds are the `worker_time` seconds whose `backend`
  isn't `cloud` (or `cpu`, B4b), booked in the run's night window (ruling 2026-12-10, Neon 4.3:
  the 24 hours from the latest `schedule.hour`:00 UTC at or before the run's start), whichever
  run booked them; `.over` once they reach `worker_card.max_minutes_per_night` * 60.
- `TimeBudgetReached(Exception)`.
- The migration `src/portraits/db/schema/0100_f17_worker_time.sql` adds the table
  `worker_time`: `time_id` (integer primary key), `run_id`, `teacher_id`, `step`, `backend`,
  `model`, `seconds` (REAL), `at` (ISO 8601 text). Applied by F-04's `migrate` after
  `0001_init.sql`; it drops, renames or rewrites nothing.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from datetime import datetime
from pathlib import Path

import pytest


def _helpers():
    name = "f17_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / "fixtures" / "f17" / "f17_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()

REPO = Path(__file__).resolve().parents[2]
MIGRATION = REPO / "src" / "portraits" / "db" / "schema" / "0100_f17_worker_time.sql"
TZ = h.T0.tzinfo
MODEL = "anthropic/claude-haiku-5.5"


def _day(month: int, day: int) -> datetime:
    return datetime(2026, month, day, 2, 0, tzinfo=TZ)


def _db_and_settings():
    from portraits.config import load_settings
    from portraits.db.store import open_test_db

    return open_test_db(), load_settings()


def _book(db, run_id, dollars, budget, at, teacher="seed-teacher"):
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


def _caps(db, settings, *, estimate=0.5, budget="regular", teacher="caller", run_id):
    from portraits.models.ledger import check_caps

    h.add_teacher(db, teacher)
    return check_caps(
        db, settings, estimate_usd=estimate, budget=budget, teacher_id=teacher, run_id=run_id
    )


# --- the migration -------------------------------------------------------------------------


def test_f17_the_migration_adds_worker_time_once_and_drops_nothing():
    from portraits.db.store import migrate, open_test_db

    assert MIGRATION.is_file()
    text = MIGRATION.read_text(encoding="utf-8").upper()
    for word in ("DROP TABLE", "DROP COLUMN", "DROP VIEW", "RENAME"):
        assert word not in text

    db = open_test_db()
    columns = {r[1]: r[2].upper() for r in db.execute("PRAGMA table_info(worker_time)")}
    for name in ("time_id", "run_id", "teacher_id", "step", "backend", "model", "seconds", "at"):
        assert name in columns, name
    assert "REAL" in columns["seconds"]

    migrate(db)  # a second time changes nothing
    names = [r[0] for r in db.execute("SELECT name FROM schema_migrations ORDER BY name")]
    assert names.count("0100_f17_worker_time.sql") == 1
    assert names.index("0001_init.sql") < names.index("0100_f17_worker_time.sql")
    assert all(re.fullmatch(r"[0-9]{4}_[a-z0-9_]+\.sql", n) for n in names)


# --- the time ledger -----------------------------------------------------------------------


def test_f17_record_time_writes_one_row_per_call():
    from portraits.models.ledger import record_time

    db, _ = _db_and_settings()
    h.add_teacher(db, "charles-fillmore")
    run_id = h.add_run(db)
    record_time(
        db,
        run_id=run_id,
        teacher_id="charles-fillmore",
        step="precheck",
        backend="local",
        model="qwen3.8-27b",
        seconds=12.5,
        at=h.T0,
    )
    (row,) = h.rows(db, "worker_time")
    assert row["run_id"] == run_id
    assert row["teacher_id"] == "charles-fillmore"
    assert row["step"] == "precheck"
    assert row["backend"] == "local"
    assert row["model"] == "qwen3.8-27b"
    assert row["seconds"] == pytest.approx(12.5)
    assert datetime.fromisoformat(row["at"].replace("Z", "+00:00")) == h.T0


def test_f17_check_time_answers_over_once_the_runs_local_seconds_pass_the_nights_budget():
    from portraits.models.ledger import check_time, record_time

    db, settings = _db_and_settings()
    limit_s = settings.value("worker_card.max_minutes_per_night") * 60
    assert limit_s == 240 * 60
    h.add_teacher(db, "charles-fillmore")
    run_id = h.add_run(db)
    # a run whose start falls in another night window (ruling 2026-12-10, Neon 4.3)
    other_run = h.add_run(db, _day(12, 10))

    def add(run, backend, seconds, at=h.T0):
        record_time(
            db,
            run_id=run,
            teacher_id="charles-fillmore",
            step="precheck",
            backend=backend,
            model="m",
            seconds=seconds,
            at=at,
        )

    add(run_id, "local", limit_s - 600)
    add(run_id, "onnx", 590)  # the enhance chain's time counts (F-19)
    add(run_id, "cloud", 5000)  # cloud seconds are no worker-card time
    add(other_run, "local", 5000, _day(12, 10))  # another night's time is its own
    verdict = check_time(db, settings, run_id=run_id)
    assert verdict.over is False
    assert verdict.used_s == pytest.approx(limit_s - 10)
    assert verdict.limit_s == pytest.approx(limit_s)

    add(run_id, "local", 20)
    assert check_time(db, settings, run_id=run_id).over is True
    assert check_time(db, settings, run_id=other_run).over is False
    # another run in the same night window shares the night's budget
    same_night = h.add_run(db, h.T0)
    assert check_time(db, settings, run_id=same_night).over is True


# --- the caps ------------------------------------------------------------------------------


def test_f17_record_spend_books_a_cloud_line_with_its_budget_and_refuses_an_unknown_budget():
    from portraits.models.ledger import record_spend

    db, _ = _db_and_settings()
    h.add_teacher(db, "charles-fillmore")
    run_id = h.add_run(db)
    record_spend(
        db,
        run_id=run_id,
        teacher_id="charles-fillmore",
        step="draft_check",
        model=MODEL,
        dollars=0.04,
        estimated=True,
        budget="trial",
        at=h.T0,
    )
    (row,) = h.rows(db, "spend")
    assert row["route"] == "cloud"
    assert row["dollars"] == pytest.approx(0.04)
    assert row["estimated"]
    assert row["budget"] == "trial"
    assert row["model"] == MODEL and row["step"] == "draft_check"

    with pytest.raises(ValueError):
        record_spend(
            db,
            run_id=run_id,
            teacher_id="charles-fillmore",
            step="draft_check",
            model=MODEL,
            dollars=1.0,
            estimated=False,
            budget="misc",
            at=h.T0,
        )
    assert h.count(db, "spend") == 1


def test_f17_the_night_cap_is_10_dollars_of_regular_spend_in_the_run():
    db, settings = _db_and_settings()
    run_id = h.add_run(db, h.T0)
    _book(db, run_id, 9.0, "regular", h.T0)
    _book(db, run_id, 20.0, "trial", h.T0)  # a sub-budget's spend isn't the night's
    assert _caps(db, settings, run_id=run_id).ok
    _book(db, run_id, 0.6, "regular", h.T0, teacher="other-teacher")
    verdict = _caps(db, settings, run_id=run_id)
    assert verdict.ok is False and verdict.cap == "night"
    # the next night is a new run
    assert _caps(db, settings, run_id=h.add_run(db, _day(12, 10))).ok


def test_f17_the_month_cap_is_30_dollars_of_regular_spend_in_the_calendar_month():
    db, settings = _db_and_settings()
    for d in (2, 3, 4):
        _book(db, h.add_run(db, _day(12, d)), 9.6, "regular", _day(12, d))  # $28.80
    _book(db, h.add_run(db, _day(11, 28)), 9.9, "regular", _day(11, 28))  # last month
    _book(db, h.add_run(db, _day(12, 5)), 80.0, "first_pass", _day(12, 5))  # never a month's
    _book(db, h.add_run(db, _day(12, 6)), 9.0, "side_by_side", _day(12, 6))
    run_id = h.add_run(db, h.T0)
    assert _caps(db, settings, run_id=run_id).ok  # 28.80 + 0.50
    _book(db, run_id, 1.0, "regular", h.T0)
    verdict = _caps(db, settings, run_id=run_id)  # 29.80 + 0.50
    assert verdict.ok is False and verdict.cap == "month"
    # a new month starts again
    assert _caps(db, settings, run_id=h.add_run(db, _day(1, 2).replace(year=2027))).ok


def test_f17_the_teacher_cap_is_2_dollars_per_teacher_per_run():
    db, settings = _db_and_settings()
    run_id = h.add_run(db, h.T0)
    _book(db, run_id, 1.6, "regular", h.T0, teacher="charles-fillmore")
    verdict = _caps(db, settings, teacher="charles-fillmore", run_id=run_id)
    assert verdict.ok is False and verdict.cap == "teacher_run"
    assert _caps(db, settings, teacher="emilie-cady", run_id=run_id).ok
    assert _caps(db, settings, teacher="charles-fillmore", run_id=h.add_run(db, _day(12, 10))).ok


def test_f17_the_first_pass_has_100_dollars_in_total_and_no_night_cap():
    db, settings = _db_and_settings()
    run_id = h.add_run(db, h.T0)
    # $12 in tonight's run, spread across teachers: past the regular night cap, still fine
    for i in range(8):
        _book(db, run_id, 1.5, "first_pass", h.T0, teacher=f"teacher-{i}")
    assert _caps(db, settings, budget="first_pass", run_id=run_id).ok
    # earlier nights bring the pass to $99.60
    _book(db, h.add_run(db, _day(11, 20)), 60.0, "first_pass", _day(11, 20))
    _book(db, h.add_run(db, _day(12, 1)), 27.6, "first_pass", _day(12, 1))
    verdict = _caps(db, settings, budget="first_pass", run_id=run_id)
    assert verdict.ok is False and verdict.cap == "first_pass"
    # none of it counts toward the regular caps
    assert _caps(db, settings, budget="regular", run_id=run_id).ok


@pytest.mark.parametrize(
    ("budget", "limit"), [("trial", 27.0), ("trial_examples", 3.0), ("side_by_side", 10.0)]
)
def test_f17_the_sub_budgets_trial_27_trial_examples_3_and_side_by_side_10(budget, limit):
    db, settings = _db_and_settings()
    first = h.add_run(db, _day(12, 5), kind="trial")
    second = h.add_run(db, h.T0, kind="trial")
    # spread over two runs: a sub-budget is a total, across runs
    _book(db, first, (limit - 0.4) / 2, budget, _day(12, 5))
    _book(db, second, (limit - 0.4) / 2, budget, h.T0)
    assert _caps(db, settings, budget=budget, estimate=0.3, run_id=second).ok
    verdict = _caps(db, settings, budget=budget, estimate=0.5, run_id=second)
    assert verdict.ok is False and verdict.cap == budget

    # the regular caps don't stop a sub-budget's call, nor do sub-budgets stop regular calls
    _book(db, second, 10.0, "regular", h.T0)
    assert _caps(db, settings, budget=budget, estimate=0.3, run_id=second).ok
    # another run in the same night window shares the night's $10 (ruling 2026-12-10, Neon 4.3)
    same_night = h.add_run(db, h.T0)
    verdict = _caps(db, settings, budget="regular", estimate=0.3, run_id=same_night)
    assert verdict.ok is False and verdict.cap == "night"
    # a run in another night window has its own
    other = h.add_run(db, _day(12, 10))
    assert _caps(db, settings, budget="regular", estimate=0.3, run_id=other).ok
