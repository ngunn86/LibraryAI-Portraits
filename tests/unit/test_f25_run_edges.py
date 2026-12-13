"""F-25 builder's own tests: edges of the run the acceptance tests don't reach."""

from __future__ import annotations

import importlib.util
import os
import sys
from datetime import timedelta
from pathlib import Path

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
ALICE, BERTRAM = h.ALICE, h.BERTRAM


def test_f25_until_is_the_first_such_utc_time_after_the_start():
    from portraits.pipeline.run import _until_at

    assert _until_at("03:00", h.T0) == h.T0 + timedelta(hours=1)
    assert _until_at("01:30", h.T0) == h.T0 + timedelta(hours=23, minutes=30)
    assert _until_at("02:00", h.T0) == h.T0 + timedelta(days=1)
    assert _until_at(None, h.T0) is None


def test_f25_a_bad_until_or_an_unknown_teacher_is_a_usage_error_and_writes_nothing(
    tmp_path, monkeypatch, capsys
):
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    h.install_teacher(monkeypatch, h.FakeTeacher())
    code, answer = h.run_cli(world, capsys, "--until", "25:00")
    assert code == 2 and answer["ok"] is False
    code, answer = h.run_cli(world, capsys, "--teachers", "nobody-at-all")
    assert code == 2 and "nobody-at-all" in answer["error"]["message"]
    assert h.runs(world.ctx.db) == [] and h.jobs(world.ctx.db) == []


def test_f25_a_job_left_running_by_a_killed_run_is_resumed(tmp_path, monkeypatch, capsys):
    from portraits.db.queue import claim, enqueue

    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    fake = h.install_teacher(monkeypatch, h.FakeTeacher())
    enqueue(world.ctx.db, "teacher", {"teacher_id": ALICE})
    claim(world.ctx.db, "run-0-gone", h.T0)  # a run killed outright left it running

    code, answer = h.run_cli(world, capsys)

    assert code == 0, answer
    assert [c[0] for c in fake.calls] == [ALICE]
    assert [j["status"] for j in h.jobs(world.ctx.db)] == ["done"]


def test_f25_a_teacher_that_fails_is_reported_and_the_run_goes_on(tmp_path, monkeypatch, capsys):
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    h.install_teacher(monkeypatch, h.FakeTeacher({ALICE: [("raise", RuntimeError("a bug"))]}))

    code, answer = h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM}")

    assert code == 0, answer
    report = answer["result"]
    assert report["teachers_done"] == [BERTRAM]
    assert report["errors"] and report["errors"][0]["teacher_id"] == ALICE
    assert "a bug" in report["errors"][0]["error"]
    status = {j["params"]["teacher_id"]: j["status"] for j in h.jobs(world.ctx.db)}
    assert status == {ALICE: "failed", BERTRAM: "done"}


def test_f25_no_turn_keeps_a_run_row_that_says_so(tmp_path, monkeypatch, capsys):
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    h.write_marker(world.busy / "music", os.getpid())
    h.install_teacher(monkeypatch, h.FakeTeacher())

    code, answer = h.run_cli(world, capsys, "--nightly")

    assert code == 75 and "no turn tonight" in answer["error"]["message"]
    row = h.runs(world.ctx.db)[-1]
    assert row["stopped_by"] == "no_turn" and row["ended"]
    assert {j["status"] for j in h.jobs(world.ctx.db)} <= {"queued"}  # queued, none begun


def test_f25_a_marker_without_a_process_id_stands(tmp_path):
    from portraits.pipeline.turns import marker_live

    marker = tmp_path / "sermon"
    assert not marker_live(marker)
    marker.write_text("", encoding="utf-8")
    assert marker_live(marker)
    h.write_marker(marker, h.dead_pid())
    assert not marker_live(marker)


def test_f25_the_plain_words_report_names_what_stopped_the_run():
    from portraits.pipeline.run import RunReport, report_text

    report = RunReport(run_id=7, started="s", ended="e", stopped_by="time_budget",
                       skipped=[{"teacher_id": ALICE, "reason": "did not answer"}])
    text = report_text(report.to_dict())
    assert "worker card was used up" in text
    assert ALICE in text and "did not answer" in text


def _swallowed_budget(ctx, teacher_id):
    """The chain's own time-budget check (not a model call), caught as F-23 catches it."""
    from portraits.models.ledger import TimeBudgetReached, record_time

    limit = ctx.settings.value("worker_card.max_minutes_per_night") * 60
    record_time(ctx.db, run_id=ctx.run_id, teacher_id=teacher_id, step="chain.upscale",
                backend="local", model="realesrgan", seconds=limit + 1, at=ctx.clock.now())
    try:
        raise TimeBudgetReached("the worker card's time is used; the chain was not run")
    except TimeBudgetReached:
        return


def test_f25_a_time_budget_swallowed_outside_a_model_call_requeues_the_teacher(
    tmp_path, monkeypatch, capsys
):
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    fake = h.install_teacher(monkeypatch, h.FakeTeacher({ALICE: [_swallowed_budget]}))

    code, answer = h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM}")

    assert code == 0, answer
    assert answer["result"]["stopped_by"] == "time_budget"
    assert answer["result"]["teachers_done"] == []
    assert [c[0] for c in fake.calls] == [ALICE]
    status = {j["params"]["teacher_id"]: j["status"] for j in h.jobs(world.ctx.db)}
    assert status == {ALICE: "queued", BERTRAM: "queued"}


def test_f25_a_teacher_that_says_it_finished_is_done_even_when_the_budget_is_then_used(
    tmp_path, monkeypatch, capsys
):
    from types import SimpleNamespace

    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)

    def finished(ctx, teacher_id, **kw):
        _swallowed_budget(ctx, teacher_id)
        return SimpleNamespace(teacher_id=teacher_id, stopped_by=None, stop_detail=None)

    monkeypatch.setattr(sys.modules["portraits.pipeline.jobs.teacher"], "process_teacher",
                        finished)
    code, answer = h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM}")

    assert code == 0, answer
    assert answer["result"]["stopped_by"] == "time_budget"
    assert answer["result"]["teachers_done"] == [ALICE]
    status = {j["params"]["teacher_id"]: j["status"] for j in h.jobs(world.ctx.db)}
    assert status == {ALICE: "done", BERTRAM: "queued"}


def test_f25_a_pause_for_a_call_is_in_the_report(tmp_path, monkeypatch, capsys):
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    world.call_on.write_text("", encoding="utf-8")

    def call_ends(clock):
        if clock.slept >= 120:
            world.call_on.unlink(missing_ok=True)

    world.clock.hooks.append(call_ends)
    h.install_teacher(monkeypatch, h.FakeTeacher())

    code, answer = h.run_cli(world, capsys, "--teachers", ALICE)

    assert code == 0, answer
    paused = answer["result"]["paused"]
    assert len(paused) == 1 and paused[0]["seconds"] >= 120 and "call" in paused[0]["reason"]


def test_f25_the_chains_card_check_runs_the_runs_checkpoint_first():
    from types import SimpleNamespace

    import pytest

    from portraits.pipeline.run import RunStopped
    from portraits.restore.route import _Run

    class Models:
        def checkpoint(self):
            raise RunStopped("stop", "the run stops: stop")

    fake_run = SimpleNamespace(ctx=SimpleNamespace(models=Models()),
                               original=SimpleNamespace(run_id=None))
    with pytest.raises(RunStopped):
        _Run.need_card(fake_run, "the local chain")
    fake_run.ctx.models = SimpleNamespace()  # no checkpoint: nothing to do without a run
    _Run.need_card(fake_run, "the local chain")
