"""Batch B4c regression tests: the same-photo tie-break's cache key and its run (Neon 4.8; F-62).

Shapes these tests fix (beyond F-43's locked tests, which still hold):
- **The pair cache key (Neon 4.8, RUN-03):** besides the two sorted preview SHA-256s, the key
  holds the step's active route (`models.steps.same_photo.route`) and the model that route uses
  (`models.local.model` on `local`, `models.steps.same_photo.cloud_model` on `cloud`). A pair
  answered under one route or model is asked again under another; a model the active route
  doesn't use (the cloud model while the step is local) changes nothing.
- **The run (F-62, RUN-04, RUN-15):** `same_photo_check(ctx, a, b, *, run_id=None,
  teacher_id=None)` and `unclear_resolver(ctx, *, run_id=None, teacher_id=None)` pass both into
  every `ModelRequest` they make (the resolver into each `same_photo_check`). So on the local
  route the call's time is booked in `worker_time` against the run and the run's time budget is
  checked first (`TimeBudgetReached`, nothing sent); on the cloud route the call is checked
  against the caps with its run and teacher and booked in `spend` (budget `regular`), and a
  cloud call without a run is refused (`ModelRequestRefused`), never sent.

Fixtures: F-17's helpers and F-43's canned answers (read-only), through
`tests/fixtures/b4c/b4c_helpers.py`; small synthetic previews. No socket is opened and no model
is called.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEACHER = "charles-fillmore"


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


def _pair():
    return B.item("a", 1), B.item("b", 2)


def _stub_ctx(settings, db=None):
    from portraits.context import make_test_ctx
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"same_photo": [B.same_photo_canned()["same"]]})
    parts = {"models": stub, "settings": settings}
    if db is not None:
        parts["db"] = db
    return make_test_ctx(**parts), stub


def _client_ctx(tmp_path, monkeypatch, respond, *, cloud=False, overrides=None):
    from portraits.context import make_test_ctx
    from portraits.models.client import make_model_client

    settings, env = H17.settings_and_env(tmp_path, monkeypatch, cloud=cloud, overrides=overrides)
    clock = H17.FakeClock()
    http = H17.RecordingHttp(respond, clock=clock, post_seconds=3.0)
    ctx = make_test_ctx(settings=settings, env=env, http=http, clock=clock)
    ctx.models = make_model_client(ctx)
    H17.add_teacher(ctx.db, TEACHER)
    return ctx, http


# --- Neon 4.8: the pair cache key holds the active route and model ---------------------------


def test_b4c_a_new_local_model_asks_a_cached_pair_again(tmp_path, monkeypatch):
    """Neon 4.8: after `models.local.model` changes, the old model's verdict isn't served."""
    from portraits.config import load_settings
    from portraits.models.same_photo_check import same_photo_check

    a, b = _pair()
    first = load_settings()
    ctx, stub = _stub_ctx(first)
    same_photo_check(ctx, a, b)
    same_photo_check(ctx, b, a)
    assert len(stub.requests) == 1  # F-43's cache, unchanged under the same settings

    families = dict(first.value("models.families"))
    newer = "qwen-next-vision-test"
    families[newer] = families[first.value("models.local.model")]
    second = load_settings(overrides={"models.local.model": newer, "models.families": families})
    ctx2, stub2 = _stub_ctx(second, db=ctx.db)
    same_photo_check(ctx2, a, b)
    assert len(stub2.requests) == 1, "the old local model's cached verdict was served"


def test_b4c_switching_same_photo_to_the_cloud_asks_a_cached_pair_again(tmp_path, monkeypatch):
    """Neon 4.8: after `models.steps.same_photo.route` moves to `cloud`, the local verdict
    isn't served; changing the cloud model while the step is local changes nothing."""
    from portraits.config import load_settings
    from portraits.models.same_photo_check import same_photo_check

    a, b = _pair()
    local, _ = H17.settings_and_env(tmp_path, monkeypatch, cloud=True)
    ctx, stub = _stub_ctx(local)
    same_photo_check(ctx, a, b)
    assert len(stub.requests) == 1

    # the step's cloud model isn't in use on the local route: still cached
    haiku = local.value("models.steps")["precheck"]["cloud_model"]
    other_cloud = load_settings(
        overrides={"models.cloud.enabled": True, "models.steps.same_photo.cloud_model": haiku}
    )
    ctx2, stub2 = _stub_ctx(other_cloud, db=ctx.db)
    same_photo_check(ctx2, a, b)
    assert stub2.requests == []

    cloud = load_settings(
        overrides={"models.cloud.enabled": True, "models.steps.same_photo.route": "cloud"}
    )
    ctx3, stub3 = _stub_ctx(cloud, db=ctx.db)
    same_photo_check(ctx3, a, b)
    assert len(stub3.requests) == 1, "the local route's cached verdict was served on the cloud"


# --- F-62: run_id and teacher_id reach the model requests ------------------------------------


def test_b4c_same_photo_check_and_the_resolver_pass_run_id_and_teacher_id_into_the_request():
    """F-62: "a same-photo check ... pass[es] the run's id and teacher's id into [its] model
    requests"."""
    from portraits.config import load_settings
    from portraits.models.same_photo_check import same_photo_check, unclear_resolver

    a, b = _pair()
    ctx, stub = _stub_ctx(load_settings())
    same_photo_check(ctx, a, b, run_id=11, teacher_id=TEACHER)
    c = B.item("c", 3)
    resolve = unclear_resolver(ctx, run_id=12, teacher_id="ernest-holmes")
    assert resolve(a, c) is True

    first, second = stub.requests
    assert (first.run_id, first.teacher_id) == (11, TEACHER)
    assert (second.run_id, second.teacher_id) == (12, "ernest-holmes")


def test_b4c_a_local_same_photo_check_books_its_time_against_the_run(tmp_path, monkeypatch):
    """F-62: the local call's time is booked in `worker_time` with the run and teacher."""
    from portraits.models.same_photo_check import same_photo_check

    def respond(url, body, headers):
        return H17.llama_answer(B.same_photo_canned()["different"])

    ctx, http = _client_ctx(tmp_path, monkeypatch, respond)
    run_id = H17.add_run(ctx.db)
    a, b = _pair()
    verdict = same_photo_check(ctx, a, b, run_id=run_id, teacher_id=TEACHER)

    assert verdict.same is False
    assert len(http.posts) == 1
    (row,) = B.rows(ctx.db, "worker_time")
    assert row["run_id"] == run_id
    assert row["teacher_id"] == TEACHER
    assert row["step"] == "same_photo"
    assert row["backend"] == "local"
    assert row["seconds"] == pytest.approx(3.0)


def test_b4c_a_local_same_photo_check_stops_at_the_runs_time_budget(tmp_path, monkeypatch):
    """F-62 (RUN-15): with the run's worker-card time used up, the check is not sent."""
    from portraits.models.ledger import TimeBudgetReached, record_time
    from portraits.models.same_photo_check import same_photo_check

    def respond(url, body, headers):
        raise AssertionError("nothing may be sent past the time budget")

    ctx, http = _client_ctx(tmp_path, monkeypatch, respond)
    run_id = H17.add_run(ctx.db)
    limit = float(ctx.settings.value("worker_card.max_minutes_per_night")) * 60.0
    record_time(
        ctx.db,
        run_id=run_id,
        teacher_id=TEACHER,
        step="local_chain",
        backend="local",
        model=None,
        seconds=limit + 60.0,
        at=ctx.clock.now(),
    )
    a, b = _pair()
    with pytest.raises(TimeBudgetReached):
        same_photo_check(ctx, a, b, run_id=run_id, teacher_id=TEACHER)
    assert http.posts == []
    assert B.count(ctx.db, "step_cache") == 0


def test_b4c_a_cloud_same_photo_check_is_booked_with_its_run_and_teacher(tmp_path, monkeypatch):
    """F-62 (RUN-04): routed to the cloud, the check carries the run, so the night's and the
    teacher's caps apply, and its cost is booked with both."""
    from portraits.models.same_photo_check import same_photo_check

    def respond(url, body, headers):
        assert url.startswith("https://openrouter.ai/"), url
        return H17.openrouter_answer(B.same_photo_canned()["same"], cost=0.02)

    ctx, http = _client_ctx(
        tmp_path,
        monkeypatch,
        respond,
        cloud=True,
        overrides={"models.steps.same_photo.route": "cloud"},
    )
    run_id = H17.add_run(ctx.db)
    a, b = _pair()
    same_photo_check(ctx, a, b, run_id=run_id, teacher_id=TEACHER)

    assert len(http.posts) == 1
    (row,) = B.rows(ctx.db, "spend")
    assert row["run_id"] == run_id
    assert row["teacher_id"] == TEACHER
    assert row["budget"] == "regular"
    assert row["step"] == "same_photo"


def test_b4c_a_cloud_same_photo_check_without_a_run_is_refused_never_sent(tmp_path, monkeypatch):
    """F-62's failure example: such a call without a run is refused, never sent unchecked."""
    from portraits.models.client import ModelRequestRefused
    from portraits.models.same_photo_check import same_photo_check

    def respond(url, body, headers):
        raise AssertionError("a cloud call without a run may not be sent")

    ctx, http = _client_ctx(
        tmp_path,
        monkeypatch,
        respond,
        cloud=True,
        overrides={"models.steps.same_photo.route": "cloud"},
    )
    a, b = _pair()
    with pytest.raises(ModelRequestRefused):
        same_photo_check(ctx, a, b, run_id=None, teacher_id=TEACHER)
    assert http.posts == []
    assert B.count(ctx.db, "spend") == 0
    assert B.count(ctx.db, "step_cache") == 0
