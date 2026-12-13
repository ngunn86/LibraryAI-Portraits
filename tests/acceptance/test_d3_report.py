"""Review batch D3, Gemini Neon 5.10 (and 5.5's request part): the run's report and request jobs.

The accepted fix (triage, D3), fixed here:
- the nightly's `deliver` step records the packages it made on the session, so
  `report.packages` (and the stored `runs.report`) lists them (each package name from
  F-58's `DeliverReport.made`; whether answers are listed too isn't fixed here);
- a library request refused during the run's work (not only at the poll) appears in
  `report.requests_refused`: an entry naming the request id and its refusal code (its exact
  keys aren't fixed; the test reads the entry's JSON);
- a `request` job whose request is settled (`done` or `refused`) finishes as `done`, never
  `failed` or requeued, even when the run's model wrapper noted a cap during it (F-45's
  `handle_request` refuses a request at any cap, `cap_reached`); a run-wide cap still stops the
  rest of the run (`stopped_by` kept);
- a request job that's skipped (a model server that doesn't answer, or `ModelAnswerInvalid`,
  Neon 5.5) goes into `report.skipped`, not `errors`, with an entry that names the request id;
  the plain-words report never prints a `None:` line for it.

The request's work runs through F-45's real job kind and `handle_request`; only the request
kind's worker (`portraits.pipeline.requests._KINDS["try_again"]`) is replaced by a stand-in that
does what the real ones do: a model call, a refusal (`requests._Refused`), or a raise. The
nightly's `make_packages` is replaced only where `nightly.py` looks it up (its module's name), by
one that returns F-58's `DeliverReport` with one package made.
"""

from __future__ import annotations

import importlib.util
import json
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
ALICE, BERTRAM, CORA = h.ALICE, h.BERTRAM, h.CORA
RID = "req-d3-0001"


def _request_kind(monkeypatch, fn) -> None:
    from portraits.pipeline import requests as requests_mod

    monkeypatch.setitem(requests_mod._KINDS, "try_again", fn)


def _with_request(world) -> None:
    db = world.ctx.db
    h.add_teachers(db)
    h.add_portraits(db, ALICE, ["waiting"])
    d.add_request(db, RID, ALICE, portrait_id=f"{ALICE}-1")
    d.queue_request(db, RID)


def _names_request(entry: dict, *also: str) -> bool:
    text = json.dumps(entry, default=str)
    return RID in text and all(a in text for a in also)


# --- packages in the nightly report ----------------------------------------------------------


def test_d3_the_nightly_report_lists_the_packages_its_deliver_step_made(
    tmp_path, monkeypatch, capsys
):
    """Neon 5.10: `report.packages` lists the packages the nightly's deliver step made."""
    from portraits.delivery.package import DeliverReport
    from portraits.pipeline import nightly as nightly_mod

    name = f"{ALICE}-1-v1"
    made: list = []

    def make_packages(ctx):
        made.append(True)
        return DeliverReport(made=[name])

    # only nightly.py's name: `deliver` (cli/commands/deliver.py) keeps the real one, whatever
    # order the tests import it in (ruling 2026-12-12)
    monkeypatch.setattr(nightly_mod, "make_packages", make_packages)
    world = h.make_world(tmp_path, monkeypatch)
    h.install_teacher(monkeypatch, d.D3Teacher())

    code, answer = h.run_cli(world, capsys, "--nightly")

    assert code == 0, answer
    assert made == [True]
    report = answer["result"]["report"]
    assert any(name in json.dumps(p) for p in report["packages"]), report["packages"]
    stored = d.last_report(world.ctx.db)
    assert any(name in json.dumps(p) for p in stored["packages"])


# --- requests refused during the run ---------------------------------------------------------


def test_d3_a_request_refused_during_the_runs_work_is_in_requests_refused_and_its_job_is_done(
    tmp_path, monkeypatch, capsys
):
    """Neon 5.10: a request refused while the queue is worked joins `requests_refused`."""
    from portraits.pipeline import requests as requests_mod

    world = h.make_world(tmp_path, monkeypatch)
    _with_request(world)

    def refuse(ctx, row, run_id):
        raise requests_mod._Refused("no_candidates", "no other copy of this teacher was found")

    _request_kind(monkeypatch, refuse)
    h.install_teacher(monkeypatch, d.D3Teacher())

    code, answer = h.run_cli(world, capsys)

    assert code == 0, answer
    report = answer["result"]
    db = world.ctx.db
    assert d.request_status(db, RID) == "refused"
    assert [j["status"] for j in d.request_jobs(db, RID)] == ["done"]
    assert any(_names_request(e, "no_candidates") for e in report["requests_refused"]), \
        report["requests_refused"]
    assert report["skipped"] == [] and report["errors"] == []


@pytest.mark.parametrize("cap", ["teacher_run", "night"])
def test_d3_a_request_settled_after_a_cap_finishes_its_job_as_done(
    tmp_path, monkeypatch, capsys, cap
):
    """Neon 5.10: a cap during a request job, which `handle_request` settles as refused
    (`cap_reached`), leaves the job `done` (not failed, not requeued) and no `None` skip; a
    run-wide cap still stops the run."""
    from portraits.models.ledger import record_spend

    overrides = {"budgets.teacher_run": 0.01} if cap == "teacher_run" else {}
    world = h.make_world(tmp_path, monkeypatch, cloud=True, overrides=overrides)
    _with_request(world)
    if cap == "night":  # tonight's spend already at the night cap
        record_spend(world.ctx.db, run_id=None, teacher_id=None, step="precheck",
                     model="anthropic/claude-haiku-5.5", dollars=9.99, estimated=False,
                     budget="regular", at=h.T0 - timedelta(minutes=30))

    def draft(ctx, row, run_id):
        ctx.models.call_json(d.request("precheck", row["teacher_id"], 1))
        raise AssertionError("the cap should have refused the call")

    _request_kind(monkeypatch, draft)
    fake = h.install_teacher(monkeypatch, d.D3Teacher({BERTRAM: [("publish",)]}))

    code, answer = h.run_cli(world, capsys, "--teachers", BERTRAM)

    assert code == 0, answer
    report = answer["result"]
    db = world.ctx.db
    assert world.http.posts == []  # refused before sending
    assert d.request_status(db, RID) == "refused"
    assert [j["status"] for j in d.request_jobs(db, RID)] == ["done"]
    assert any(_names_request(e, "cap_reached") for e in report["requests_refused"]), \
        report["requests_refused"]
    assert report["skipped"] == []  # settled: not a skip (and never a `None:` line)
    assert report["errors"] == []
    if cap == "teacher_run":
        assert report["stopped_by"] is None
        assert [c[0] for c in fake.calls] == [BERTRAM]  # the run went on
        assert BERTRAM in report["teachers_done"]
    else:
        assert report["stopped_by"] == "night"
        assert fake.calls == []  # the run-wide cap stopped the rest of the run


# --- a request job that's skipped ------------------------------------------------------------


@pytest.mark.parametrize("how", ["answer_invalid", "unavailable"])
def test_d3_a_skipped_request_job_is_in_skipped_naming_the_request_and_waits_for_the_next_run(
    tmp_path, monkeypatch, capsys, how
):
    """Neon 5.5 (a request job's `ModelAnswerInvalid` is a skip, not an error) and Neon 5.10
    (a skip names the request, never `teacher_id: None` alone)."""
    from portraits.models.client import ModelUnavailable
    from portraits.pipeline.run import report_text

    world = h.make_world(tmp_path, monkeypatch)
    _with_request(world)
    d.bad_answers(world, monkeypatch)

    def work(ctx, row, run_id):
        if how == "answer_invalid":  # two answers that aren't JSON, through the run's client
            ctx.models.call_json(d.request("note_kind", row["teacher_id"], 1, bad=True))
        raise ModelUnavailable("the local model server didn't answer after 3 tries")

    _request_kind(monkeypatch, work)
    fake = h.install_teacher(monkeypatch, d.D3Teacher({BERTRAM: [("publish",)]}))

    code, answer = h.run_cli(world, capsys, "--teachers", BERTRAM)

    assert code == 0, answer
    report = answer["result"]
    db = world.ctx.db
    assert report["errors"] == []
    skips = [s for s in report["skipped"] if RID in json.dumps(s, default=str)]
    assert len(skips) == 1, report["skipped"]
    assert d.request_status(db, RID) == "queued"  # waits for the next run
    assert all(j["status"] != "done" for j in d.request_jobs(db, RID))
    assert report["requests_refused"] == []
    assert [c[0] for c in fake.calls] == [BERTRAM]  # the run went on
    text = report_text(report)
    assert "None:" not in text
    assert RID in text
