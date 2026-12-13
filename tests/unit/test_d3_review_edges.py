"""D3 builder's unit tests for the review's fixes: a bad answer a teacher handles itself is no
skip, `--until` passing during a wait stops the run, and a request already refused before a
crash isn't reported refused again."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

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
RID = "req-d3-edge-1"


def test_d3_a_bad_answer_the_teacher_handles_and_then_finishes_is_done_not_skipped(
    tmp_path, monkeypatch, capsys
):
    """As restore/route.py's cloud edit does: catch ModelAnswerInvalid, try the next route,
    finish. The run's model wrapper doesn't skip the teacher for it."""
    from portraits.models.client import ModelAnswerInvalid

    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    d.bad_answers(world, monkeypatch)

    def handled(ctx, teacher_id):
        try:
            ctx.models.call_json(d.request("note_kind", teacher_id, 9, bad=True))
        except ModelAnswerInvalid:
            pass  # the next route

    h.install_teacher(monkeypatch, d.D3Teacher(
        {ALICE: [handled, ("model", "note_kind"), ("publish",)]}))

    code, answer = h.run_cli(world, capsys, "--teachers", ALICE)

    assert code == 0, answer
    report = answer["result"]
    assert report["teachers_done"] == [ALICE]
    assert report["skipped"] == [] and report["errors"] == []
    assert [j["status"] for j in h.jobs(world.ctx.db, "teacher")] == ["done"]


def test_d3_until_passing_while_a_higher_job_holds_the_card_stops_the_run_without_taking_it_again(  # noqa: E501
    tmp_path, monkeypatch, capsys
):
    """wait_for_turn doesn't watch --until: the run checks it again once the wait ends."""
    import os

    from portraits.pipeline import run as run_mod

    retaken: list = []
    monkeypatch.setattr(run_mod, "take_turn", lambda ctx: retaken.append(True))
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    steps = [("model", "note_kind"), ("model", "note_kind"), ("publish",)]
    fake = h.install_teacher(monkeypatch, d.D3Teacher({ALICE: steps, BERTRAM: steps}))
    enlarge = world.busy / "enlarge"
    started: list = []

    def enlarge_starts(http, url, body):
        if not started:
            h.write_marker(enlarge, os.getpid())
            started.append(True)

    world.http.on_post.append(enlarge_starts)

    def hook(clock):  # the higher job ends after --until has passed
        if enlarge.exists() and clock.now() >= h.T0.replace(minute=30):
            enlarge.unlink()

    world.clock.hooks.append(hook)

    h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM}", "--until", "02:20")

    report = d.last_report(world.ctx.db)
    assert report["stopped_by"] == "until"
    assert len(world.http.posts) == 1  # nothing sent after the wait
    assert [c[0] for c in fake.calls] == [ALICE]
    assert retaken == []  # the card isn't taken again for a run that stops
    assert not (world.busy / "portraits").exists()


def test_d3_a_request_refused_before_a_crash_is_not_reported_refused_again(
    tmp_path, monkeypatch, capsys
):
    """Its job left `running` by a crash runs again: F-45 answers the settled request as it
    is; the job is done and the run's `requests_refused` doesn't list it a second time."""
    world = h.make_world(tmp_path, monkeypatch)
    db = world.ctx.db
    h.add_teachers(db)
    d.add_request(db, RID, ALICE)
    db.execute("UPDATE requests SET status = 'refused' WHERE request_id = ?", (RID,))
    db.commit()
    d.queue_request(db, RID)
    h.install_teacher(monkeypatch, d.D3Teacher())

    code, answer = h.run_cli(world, capsys)

    assert code == 0, answer
    assert answer["result"]["requests_refused"] == []
    assert answer["result"]["errors"] == []
    assert [j["status"] for j in d.request_jobs(db, RID)] == ["done"]
