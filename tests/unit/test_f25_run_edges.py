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
    assert h.jobs(world.ctx.db) == []  # nothing synced or queued without a turn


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
