"""Batch B4a, regression tests for Gemini Neon's finding 4.3, part 1 (RUN-04, RUN-15, D-54):
timeouts and retries.

Neon 4.3 (1): F-06's client gives every request 60 s, too short for the local 27B/31B vision
model with five 1,600 px images or a 2K cloud image; `ModelClient._send` checks the budget once
before its `models.retries + 1` tries, books nothing (no time, no cost) for a try that failed, and
retries every error, 4xx answers included. The accepted fix: longer model timeouts; no retry on a
4xx; the time booked in `finally`; the budget re-checked before a retry; no blind retry of a
timed-out image call.

Shapes fixed here (the plainest form where the triage is silent):
- **Timeouts** (`portraits.net.client`): a POST to a model server (the local endpoint on loopback,
  `models.local.endpoint`, and `openrouter.ai`) is sent with a timeout of at least 180 s (the
  plainest: a constant `MODEL_TIMEOUT_S`, chosen by host inside F-06's client, so `post_json`'s
  signature and F-17's `RecordingHttp` stand-in are unchanged); a source's GET keeps 60 s
  (`TIMEOUT_S`). Read from the request httpx sends (`request.extensions["timeout"]`).
- **4xx**: an `HttpStatusError` (F-06's, with `.status`) from `post_json` with a status from 400
  to 499 other than 408 and 429 is not retried: one request, then `ModelUnavailable` (its message
  may name the status). 408, 429 and 5xx are retried as before.
- **Time booked in `finally`**: a local try that fails (a timeout, any error) still adds its
  seconds, measured on `ctx.clock`, to `worker_time` (backend `local`, the request's run); the
  rows of the call sum to the time spent.
- **Re-checked before a retry**: before every retry, the local time budget (`check_time`) or the
  cloud caps (`check_caps`) are asked again; an over answer raises `TimeBudgetReached` or
  `CapReached` (`.cap` naming the cap) and nothing more is sent.
- **Timed-out image calls**: a `call_image` request that times out (`httpx.TimeoutException`,
  e.g. `ReadTimeout`) is not sent again: one request, then `ModelUnavailable`. A `call_json`
  cloud request that times out is retried when the caps still fit.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import httpx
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

TEACHER = "emma-curtis-hopkins"
OTHER_TEACHER = "seed-teacher"


def _request(**changes):
    from portraits.models.client import ModelRequest

    args = {
        "step": "precheck",
        "prompt_name": "precheck.md",
        "prompt_version": "2",
        "text": "Is this photograph usable? Answer in the schema.",
        "schema": h.SCHEMA,
        "images": [h.png(64, 48, seed=1)],
        "teacher_id": None,
        "run_id": None,
    }
    args.update(changes)
    return ModelRequest(**args)


def _image_request(run_id):
    return _request(
        step="enhance",
        prompt_name="enhance_keyed.md",
        prompt_version="1",
        schema=None,
        images=[h.png(300, 400, seed=12)],
        teacher_id=TEACHER,
        run_id=run_id,
    )


def _ctx(tmp_path, monkeypatch, respond, *, cloud=False, overrides=None, post_seconds=0.0):
    ov = {"models.retries": 2}
    if cloud:
        ov["models.steps.precheck.route"] = "cloud"
    ov.update(overrides or {})
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=cloud, overrides=ov)
    clock = h.FakeClock()
    http = h.RecordingHttp(respond, clock=clock, post_seconds=post_seconds)
    ctx = h.make_ctx(settings, env, http=http, clock=clock)
    h.add_teacher(ctx.db, TEACHER)
    h.add_teacher(ctx.db, OTHER_TEACHER)
    return ctx, http


def _status(code):
    from portraits.net.client import HttpStatusError

    def respond(url, body, headers):
        raise HttpStatusError(url, code)

    return respond


def _timeout(url, body, headers):
    raise httpx.ReadTimeout("timed out")


# --- longer model timeouts ------------------------------------------------------------------


def _read_timeout(request: httpx.Request) -> float:
    return float(request.extensions["timeout"]["read"])


def test_b4a_model_posts_get_a_longer_timeout_than_source_fetches(tmp_path, monkeypatch):
    """Neon 4.3 (1): `TIMEOUT_S = 60.0` applied to every request; a POST to the local model
    server or OpenRouter gets at least 180 s, a source's GET keeps 60 s."""
    from portraits.net.client import make_http_client

    f06 = B.f06()
    settings, env = f06.make_env_and_settings(tmp_path, monkeypatch, cloud=True)
    clock = f06.FakeClock()
    rec = f06.Recorder(lambda r: f06.json_response({"ok": True}), clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )
    local = str(settings.value("models.local.endpoint")).rstrip("/") + "/chat/completions"
    cloud = str(settings.value("models.cloud.endpoint")).rstrip("/") + "/chat/completions"
    try:
        client.post_json(local, {"model": "m"})
        client.post_json(cloud, {"model": "m"}, headers={"Authorization": "Bearer x"})
        client.get("https://www.wikidata.org/wiki/Special:EntityData/Q1.json")
    finally:
        client.close()

    local_req, cloud_req, source_req = rec.requests
    assert _read_timeout(local_req) >= 180
    assert _read_timeout(cloud_req) >= 180
    assert _read_timeout(source_req) == pytest.approx(60.0)


# --- no retry on a 4xx ----------------------------------------------------------------------


@pytest.mark.parametrize("code", [400, 401, 403, 404, 422])
def test_b4a_a_4xx_from_the_local_server_is_not_retried(tmp_path, monkeypatch, code):
    """Neon 4.3 (1): `except Exception` retried a 400/401/403/422 `HttpStatusError` blindly;
    a 4xx (other than 408 and 429) is one request, then `ModelUnavailable`."""
    from portraits.models.client import ModelUnavailable, make_model_client

    ctx, http = _ctx(tmp_path, monkeypatch, _status(code))
    with pytest.raises(ModelUnavailable):
        make_model_client(ctx).call_json(_request())
    assert len(http.posts) == 1
    assert h.count(ctx.db, "step_cache") == 0


@pytest.mark.parametrize("code", [400, 402, 403])
def test_b4a_a_4xx_from_openrouter_is_not_retried(tmp_path, monkeypatch, code):
    """Neon 4.3 (1): a cloud 4xx (402: out of credit; 400: a refused request) was sent three
    times; it's one request, then `ModelUnavailable`, with the key in no message."""
    from portraits.models.client import ModelUnavailable, make_model_client

    ctx, http = _ctx(tmp_path, monkeypatch, _status(code), cloud=True)
    run_id = h.add_run(ctx.db)
    with pytest.raises(ModelUnavailable) as caught:
        make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert len(http.posts) == 1
    assert h.fake_openrouter_key() not in str(caught.value)


def test_b4a_a_429_is_still_retried_but_a_400_after_it_is_not(tmp_path, monkeypatch):
    """Neon 4.3 (1): 408 and 429 stay retryable; the 400 that follows ends the call."""
    from portraits.models.client import ModelUnavailable, make_model_client
    from portraits.net.client import HttpStatusError

    codes = iter([429, 400, 200])

    def respond(url, body, headers):
        code = next(codes)
        if code != 200:
            raise HttpStatusError(url, code)
        return h.llama_answer(h.GOOD)

    ctx, http = _ctx(tmp_path, monkeypatch, respond)
    with pytest.raises(ModelUnavailable):
        make_model_client(ctx).call_json(_request())
    assert len(http.posts) == 2


# --- time booked in `finally`, and the budget re-checked before a retry ---------------------


def test_b4a_a_timed_out_local_try_still_books_its_worker_card_time(tmp_path, monkeypatch):
    """Neon 4.3 (1): a local try that timed out after 300 s of GPU time booked 0 s; every try's
    seconds go into `worker_time` (backend `local`, the request's run), even when it fails."""
    from portraits.models.client import ModelUnavailable, make_model_client

    ctx, http = _ctx(
        tmp_path, monkeypatch, _timeout, overrides={"models.retries": 1}, post_seconds=300.0
    )
    run_id = h.add_run(ctx.db)
    with pytest.raises(ModelUnavailable):
        make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))

    assert len(http.posts) == 2
    rows = h.rows(ctx.db, "worker_time")
    assert rows, "no time was booked for the failed tries"
    assert {r["backend"] for r in rows} == {"local"}
    assert {r["run_id"] for r in rows} == {run_id}
    assert sum(r["seconds"] for r in rows) == pytest.approx(600.0, abs=0.5)
    assert h.count(ctx.db, "spend") == 0


def test_b4a_the_time_budget_is_asked_again_before_a_local_retry(tmp_path, monkeypatch):
    """Neon 4.3 (1): the budget was checked once before all the tries. With 2 minutes left, a
    try that timed out after 5 minutes uses up the night: the retry is refused with
    `TimeBudgetReached` and never sent."""
    from portraits.models.client import make_model_client
    from portraits.models.ledger import TimeBudgetReached, record_time

    ctx, http = _ctx(tmp_path, monkeypatch, _timeout, post_seconds=300.0)
    run_id = h.add_run(ctx.db)
    limit_s = ctx.settings.value("worker_card.max_minutes_per_night") * 60
    record_time(
        ctx.db,
        run_id=run_id,
        teacher_id=TEACHER,
        step="precheck",
        backend="local",
        model=ctx.settings.value("models.local.model"),
        seconds=limit_s - 120,
        at=h.T0,
    )
    with pytest.raises(TimeBudgetReached):
        make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert len(http.posts) == 1


def test_b4a_the_caps_are_asked_again_before_a_cloud_retry(tmp_path, monkeypatch):
    """Neon 4.3 (1): `_budget_check` ran once before the three tries. A cloud check that timed
    out is retried while the caps still fit; when the night's spend has meanwhile reached the
    cap (here $9.99 booked to the run while the first try was out), the retry is refused with
    `CapReached` (`night`) and never sent."""
    from portraits.models.client import CapReached, make_model_client
    from portraits.models.ledger import record_spend

    # the caps fit: the timed-out try is sent again, and its answer returned
    tries = iter(["timeout", "answer"])

    def flaky(url, body, headers):
        if next(tries) == "timeout":
            raise httpx.ReadTimeout("timed out")
        return h.openrouter_answer(h.GOOD)

    (tmp_path / "fits").mkdir()
    ctx, http = _ctx(tmp_path / "fits", monkeypatch, flaky, cloud=True)
    run_id = h.add_run(ctx.db)
    answer = make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert answer.parsed == h.GOOD
    assert len(http.posts) == 2

    # the night's cap is reached while the first try is out: no second request
    holder: dict = {}

    def spent_meanwhile(url, body, headers):
        record_spend(
            holder["ctx"].db,
            run_id=holder["run_id"],
            teacher_id=OTHER_TEACHER,
            step="precheck",
            model=body["model"],
            dollars=9.99,
            estimated=False,
            budget="regular",
            at=h.T0,
        )
        raise httpx.ReadTimeout("timed out")

    (tmp_path / "full").mkdir()
    ctx, http = _ctx(tmp_path / "full", monkeypatch, spent_meanwhile, cloud=True)
    run_id = h.add_run(ctx.db)
    holder.update(ctx=ctx, run_id=run_id)
    with pytest.raises(CapReached) as caught:
        make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert caught.value.cap == "night"
    assert len(http.posts) == 1


def test_b4a_a_timed_out_cloud_image_call_is_not_sent_again(tmp_path, monkeypatch):
    """Neon 4.3 (1): a 2K image call that timed out may already be billed (about $0.30 each);
    it isn't retried blindly: one request, then `ModelUnavailable`, nothing cached."""
    from portraits.models.client import ModelUnavailable, make_model_client

    made = h.png(96, 96, seed=11)
    tries = iter(["timeout", "answer", "answer"])

    def respond(url, body, headers):
        if next(tries) == "timeout":
            raise httpx.ReadTimeout("timed out")
        return h.openrouter_image_answer(made)

    ctx, http = _ctx(tmp_path, monkeypatch, respond, cloud=True, post_seconds=120.0)
    run_id = h.add_run(ctx.db)
    with pytest.raises(ModelUnavailable):
        make_model_client(ctx).call_image(_image_request(run_id))
    assert len(http.posts) == 1
    assert h.count(ctx.db, "step_cache") == 0
