"""F-25's checks, part 3: a run stops cleanly at a cap, `--max-usd`, the night's time budget or
`--until`; finished portraits stay published, and the report says which stopped it (RUN-04,
RUN-15; the ruling of 2026-12-12 on `CapReached`).

The shapes are fixed in `test_f25_queue.py`'s docstring. Here: the cloud world routes `precheck`
to the cloud (each answer reports $0.0123; `models.cloud.prices` gives Haiku's estimate, $0.02)
and `note_kind` stays local (each answer takes 60 s of the fake clock). Earlier spend and time
are booked with F-17's `record_spend` and `record_time`, as other runs would have. Each stopping
case is tried with a teacher that lets the model client's exception out and one that catches it
and returns (as F-23's `process_teacher` does).
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f25"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _load("f25_helpers", FIXTURES / "f25_helpers.py")
ALICE, BERTRAM, CORA = h.ALICE, h.BERTRAM, h.CORA
ALL = f"{ALICE},{BERTRAM},{CORA}"
HAIKU_ESTIMATE = 0.02


def _status(db, portrait_id):
    row = db.execute("SELECT status FROM portraits WHERE portrait_id = ?",
                     (portrait_id,)).fetchone()
    return None if row is None else row[0]


def _run_spend(db, run_id) -> float:
    return float(db.execute("SELECT COALESCE(SUM(dollars), 0) FROM spend WHERE run_id = ?",
                            (run_id,)).fetchone()[0])


def _check_stopped(world, answer, fake, reason):
    report = answer["result"]
    assert answer["ok"] is True
    assert report["stopped_by"] == reason
    row = h.runs(world.ctx.db)[-1]
    assert row["run_id"] == report["run_id"]
    assert row["stopped_by"] == reason and row["ended"]
    assert _status(world.ctx.db, f"{ALICE}-1") == "waiting"  # finished portraits stay
    assert CORA not in [c[0] for c in fake.calls]
    assert [j["status"] for j in h.jobs(world.ctx.db, "teacher")
            if j["params"]["teacher_id"] == CORA] != ["done"]
    assert not (world.busy / "portraits").exists()


@pytest.mark.parametrize("swallow", [False, True], ids=["raised", "caught"])
@pytest.mark.parametrize(
    "cap, at, dollars",
    [
        ("night", h.T0 - timedelta(minutes=30), 9.99),  # tonight's window began at 01:00
        ("month", datetime(2026, 12, 3, 4, 0, tzinfo=UTC), 29.99),  # this month, not tonight
    ],
)
def test_f25_reaching_a_cap_stops_the_run_cleanly_and_the_report_says_which(
    tmp_path, monkeypatch, capsys, cap, at, dollars, swallow
):
    from portraits.models.ledger import record_spend

    world = h.make_world(tmp_path, monkeypatch, cloud=True)
    h.add_teachers(world.ctx.db)
    record_spend(world.ctx.db, run_id=None, teacher_id=None, step="precheck",
                 model="anthropic/claude-haiku-5.5", dollars=dollars, estimated=False,
                 budget="regular", at=at)
    fake = h.install_teacher(monkeypatch, h.FakeTeacher({
        ALICE: [("publish",)],
        BERTRAM: [("model", "precheck"), ("publish",)],
        CORA: [("model", "precheck"), ("publish",)],
    }, swallow=swallow))

    code, answer = h.run_cli(world, capsys, "--teachers", ALL)

    assert code == 0, answer
    _check_stopped(world, answer, fake, cap)
    assert world.http.posts == []  # refused before sending
    assert len(h.spend_rows(world.ctx.db)) == 1
    assert _status(world.ctx.db, f"{BERTRAM}-1") is None


@pytest.mark.parametrize("swallow", [False, True], ids=["raised", "caught"])
def test_f25_the_per_teacher_cap_skips_only_that_teacher_and_the_run_goes_on(
    tmp_path, monkeypatch, capsys, swallow
):
    # $0.03 a teacher: the first call fits (0 + 0.02), the second doesn't (0.0123 + 0.02)
    world = h.make_world(tmp_path, monkeypatch, cloud=True,
                         overrides={"budgets.teacher_run": 0.03})
    h.add_teachers(world.ctx.db)
    fake = h.install_teacher(monkeypatch, h.FakeTeacher({
        ALICE: [("model", "precheck"), ("model", "precheck"), ("publish",)],
        BERTRAM: [("model", "precheck"), ("publish",)],
    }, swallow=swallow))

    code, answer = h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM}")

    assert code == 0, answer
    report = answer["result"]
    assert report["stopped_by"] is None
    assert [c[0] for c in fake.calls] == [ALICE, BERTRAM]
    assert len(world.http.posts) == 2
    assert _status(world.ctx.db, f"{ALICE}-1") is None
    assert _status(world.ctx.db, f"{BERTRAM}-1") == "waiting"
    skipped = {s["teacher_id"]: s["reason"] for s in report["skipped"]}
    assert ALICE in skipped and "teacher_run" in skipped[ALICE]
    assert BERTRAM not in skipped
    # every spend line carries the run and its teacher (the run's run_id reached the client)
    assert {(r["run_id"], r["teacher_id"]) for r in h.spend_rows(world.ctx.db)} == {
        (report["run_id"], ALICE), (report["run_id"], BERTRAM)}


def test_f25_max_usd_stops_the_run_before_its_cloud_spend_passes_it(
    tmp_path, monkeypatch, capsys
):
    world = h.make_world(tmp_path, monkeypatch, cloud=True)
    h.add_teachers(world.ctx.db)
    two_calls = [("model", "precheck"), ("model", "precheck"), ("publish",)]
    fake = h.install_teacher(monkeypatch, h.FakeTeacher(
        {ALICE: two_calls, BERTRAM: two_calls, CORA: two_calls}))

    code, answer = h.run_cli(world, capsys, "--teachers", ALL, "--max-usd", "0.05")

    assert code == 0, answer
    _check_stopped(world, answer, fake, "max_usd")
    run_id = answer["result"]["run_id"]
    # checked before each cloud call with its estimated maximum, like a cap
    assert _run_spend(world.ctx.db, run_id) <= 0.05 + 1e-9
    assert _run_spend(world.ctx.db, run_id) + HAIKU_ESTIMATE > 0.05
    assert answer["result"]["spend_usd"]["total"] == pytest.approx(
        _run_spend(world.ctx.db, run_id))


@pytest.mark.parametrize("swallow", [False, True], ids=["raised", "caught"])
def test_f25_the_nights_time_budget_stops_the_run_cleanly(tmp_path, monkeypatch, capsys,
                                                          swallow):
    from portraits.models.ledger import record_time

    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    limit = world.ctx.settings.value("worker_card.max_minutes_per_night") * 60
    # another job's card time tonight: 50 s short of the budget
    record_time(world.ctx.db, run_id=None, teacher_id=None, step="note_kind", backend="local",
                model="qwen3.8-27b", seconds=limit - 50, at=h.T0 - timedelta(minutes=30))
    steps = [("model", "note_kind"), ("publish",)]
    fake = h.install_teacher(monkeypatch, h.FakeTeacher(
        {ALICE: steps, BERTRAM: steps, CORA: steps}, swallow=swallow))

    code, answer = h.run_cli(world, capsys, "--teachers", ALL)

    assert code == 0, answer
    _check_stopped(world, answer, fake, "time_budget")
    assert len(world.http.posts) == 1  # Alice's step; then the budget was used
    assert _status(world.ctx.db, f"{BERTRAM}-1") is None


def test_f25_until_stops_the_run_cleanly_at_that_time(tmp_path, monkeypatch, capsys):
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    forty = ("advance", 40 * 60)
    fake = h.install_teacher(monkeypatch, h.FakeTeacher({
        ALICE: [forty, ("publish",)],  # 02:00 to 02:40
        BERTRAM: [forty, ("publish",)],  # 02:40 to 03:20
        CORA: [("publish",)],
    }))

    code, answer = h.run_cli(world, capsys, "--teachers", ALL, "--until", "03:00")

    assert code == 0, answer
    _check_stopped(world, answer, fake, "until")
    assert all(c[1] < h.T0 + timedelta(hours=1) for c in fake.calls)
