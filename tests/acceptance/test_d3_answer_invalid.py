"""Review batch D3, Gemini Neon 5.5: a malformed model answer (`ModelAnswerInvalid`, F-17's two
bad answers in a row) skips the teacher like `ModelUnavailable`, so the teacher stays due.

Today the run's model wrapper (`_RunModels._call`) and `RunSession._after_job` don't know
`ModelAnswerInvalid` / `stopped_by == "model_answer_invalid"`, so a teacher that catches it (as
F-23's `process_teacher` does) has its job marked `done`, joins `teachers_done`, and isn't
searched again for `schedule.search_interval_days`.

The accepted fix (triage, D3): `ModelAnswerInvalid` skips the teacher "in the run's model
wrapper and after the job". Fixed here:
- the teacher is not in `report.teachers_done`; it is in `report.skipped` (an entry whose
  `teacher_id` is the teacher, with a non-empty `reason`); `report.errors` is empty;
- its teacher job is not `done`, and `teachers_due()` still lists it (now and a day later);
- the run goes on to the next teacher, and `stopped_by` stays None.
Each is tried three ways: the client's exception let out of the teacher (`raised`), caught by
the teacher after the model call (`caught`, F-23's way), and a result saying
`model_answer_invalid` with no model call through the run's wrapper (`returned`, the after-job
check alone).
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import timedelta
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "d3"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


d = _load("d3_helpers", FIXTURES / "d3_helpers.py")
h = d.h
ALICE, BERTRAM = h.ALICE, h.BERTRAM

PLANS = {
    "raised": [("model", "note_kind"), ("bad", "note_kind"), ("publish",)],
    "caught": [("model", "note_kind"), ("bad_caught", "note_kind"), ("publish",)],
    "returned": [("model", "note_kind"), ("invalid_result",)],
}


@pytest.mark.parametrize("how", list(PLANS))
def test_d3_a_malformed_model_answer_skips_the_teacher_and_keeps_it_due(
    tmp_path, monkeypatch, capsys, how
):
    """Neon 5.5: `ModelAnswerInvalid` skips the teacher (not done, not in teachers_done, in
    skipped) and the teacher stays due for the next run."""
    from portraits.pipeline.run import teachers_due

    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    d.bad_answers(world, monkeypatch)
    fake = h.install_teacher(monkeypatch, d.D3Teacher(
        {ALICE: PLANS[how], BERTRAM: [("model", "note_kind"), ("publish",)]}))

    code, answer = h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM}")

    assert code == 0, answer
    report = answer["result"]
    db = world.ctx.db
    assert [c[0] for c in fake.calls] == [ALICE, BERTRAM]  # the run went on
    assert report["stopped_by"] is None
    assert ALICE not in report["teachers_done"]
    assert report["teachers_done"] == [BERTRAM]
    skipped = [s for s in report["skipped"] if s.get("teacher_id") == ALICE]
    assert len(skipped) == 1 and skipped[0]["reason"]
    assert report["errors"] == []
    alice_jobs = [j for j in h.jobs(db, "teacher") if j["params"]["teacher_id"] == ALICE]
    assert alice_jobs and all(j["status"] != "done" for j in alice_jobs)
    assert db.execute("SELECT COUNT(*) FROM portraits WHERE teacher_id = ?",
                      (ALICE,)).fetchone()[0] == 0  # it stopped at the bad answer

    now = world.clock.now()
    due = teachers_due(db, now, world.ctx.settings)
    assert ALICE in due and BERTRAM not in due
    assert ALICE in teachers_due(db, now + timedelta(days=1), world.ctx.settings)


def test_d3_a_teacher_skipped_for_a_malformed_answer_is_searched_again_by_the_next_nightly(
    tmp_path, monkeypatch, capsys
):
    """Neon 5.5: the next nightly queues the teacher again (it isn't treated as searched)."""
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    d.bad_answers(world, monkeypatch)
    fake = h.install_teacher(monkeypatch, d.D3Teacher(
        {ALICE: [("bad_caught", "note_kind")]}))

    code, answer = h.run_cli(world, capsys, "--teachers", ALICE)
    assert code == 0, answer
    assert answer["result"]["teachers_done"] == []

    world.clock.advance(timedelta(days=1).total_seconds())
    fake.plans[ALICE] = [("publish",)]  # the model answers properly tonight
    code, answer = h.run_cli(world, capsys, "--nightly")

    assert code == 0, answer
    assert [c[0] for c in fake.calls].count(ALICE) == 2
    assert ALICE in answer["result"]["report"]["teachers_done"]
