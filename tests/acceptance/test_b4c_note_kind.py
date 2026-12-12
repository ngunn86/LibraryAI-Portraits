"""Batch B4c regression tests: a note's kind carries its run (F-62; RUN-04, RUN-15).

Shapes these tests fix (beyond F-57's locked tests, which still hold):
- `classify_note(ctx, note, *, run_id=None, teacher_id=None)` passes both into its
  `ModelRequest`. On the local route the call's time is booked in `worker_time` against the run;
  on the cloud route it is checked against the caps with its run and teacher and booked in
  `spend` (budget `regular`); a cloud call without a run is refused (`ModelRequestRefused`),
  never sent. An empty note still makes no call.

Fixtures: F-17's helpers (read-only) through `tests/fixtures/b4c/b4c_helpers.py`. No socket is
opened and no model is called.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEACHER = "charles-fillmore"
NOTE = "the line cuts off the left ear"
ANSWER = {"kind": "restoration", "summary": "restore the left ear"}


def _helpers():
    name = "b4c_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "tests" / "fixtures" / "b4c" / "b4c_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


B = _helpers()
H17 = B.f17()


def _client_ctx(tmp_path, monkeypatch, respond, *, cloud=False, overrides=None):
    from portraits.context import make_test_ctx
    from portraits.models.client import make_model_client

    settings, env = H17.settings_and_env(tmp_path, monkeypatch, cloud=cloud, overrides=overrides)
    clock = H17.FakeClock()
    http = H17.RecordingHttp(respond, clock=clock, post_seconds=2.0)
    ctx = make_test_ctx(settings=settings, env=env, http=http, clock=clock)
    ctx.models = make_model_client(ctx)
    H17.add_teacher(ctx.db, TEACHER)
    return ctx, http


def test_b4c_classify_note_passes_run_id_and_teacher_id_into_the_request():
    """F-62: "a note's kind pass[es] the run's id and teacher's id into [its] model requests"."""
    from portraits.context import make_test_ctx
    from portraits.models.note_kind import classify_note
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"note_kind": [ANSWER]})
    ctx = make_test_ctx(models=stub)
    assert classify_note(ctx, NOTE, run_id=5, teacher_id=TEACHER).kind == "restoration"
    assert classify_note(ctx, "   ", run_id=5, teacher_id=TEACHER).kind == "restoration"
    (request,) = stub.requests  # the empty note made no call
    assert request.run_id == 5
    assert request.teacher_id == TEACHER


def test_b4c_a_local_note_kind_books_its_time_against_the_run(tmp_path, monkeypatch):
    """F-62: the local call's time is booked in `worker_time` with the run and teacher."""
    from portraits.models.note_kind import classify_note

    ctx, http = _client_ctx(tmp_path, monkeypatch, lambda u, b, h: H17.llama_answer(ANSWER))
    run_id = H17.add_run(ctx.db)
    classify_note(ctx, NOTE, run_id=run_id, teacher_id=TEACHER)

    assert len(http.posts) == 1
    (row,) = B.rows(ctx.db, "worker_time")
    assert row["run_id"] == run_id
    assert row["teacher_id"] == TEACHER
    assert row["step"] == "note_kind"
    assert row["seconds"] == pytest.approx(2.0)


def test_b4c_a_cloud_note_kind_is_booked_with_its_run_and_teacher(tmp_path, monkeypatch):
    """F-62's main example (RUN-04): routed to the cloud, a note's kind carries the run, so the
    night's and teacher's caps apply, and its cost is booked with both."""
    from portraits.models.note_kind import classify_note

    def respond(url, body, headers):
        assert url.startswith("https://openrouter.ai/"), url
        return H17.openrouter_answer(ANSWER, cost=0.004)

    ctx, http = _client_ctx(
        tmp_path,
        monkeypatch,
        respond,
        cloud=True,
        overrides={"models.steps.note_kind.route": "cloud"},
    )
    run_id = H17.add_run(ctx.db)
    classify_note(ctx, NOTE, run_id=run_id, teacher_id=TEACHER)

    assert len(http.posts) == 1
    (row,) = B.rows(ctx.db, "spend")
    assert row["run_id"] == run_id
    assert row["teacher_id"] == TEACHER
    assert row["budget"] == "regular"
    assert row["step"] == "note_kind"


def test_b4c_a_cloud_note_kind_without_a_run_is_refused_never_sent(tmp_path, monkeypatch):
    """F-62's failure example: such a call without a run is refused, never sent unchecked."""
    from portraits.models.client import ModelRequestRefused
    from portraits.models.note_kind import classify_note

    def respond(url, body, headers):
        raise AssertionError("a cloud call without a run may not be sent")

    ctx, http = _client_ctx(
        tmp_path,
        monkeypatch,
        respond,
        cloud=True,
        overrides={"models.steps.note_kind.route": "cloud"},
    )
    with pytest.raises(ModelRequestRefused):
        classify_note(ctx, NOTE, run_id=None, teacher_id=TEACHER)
    assert http.posts == []
    assert B.count(ctx.db, "spend") == 0
