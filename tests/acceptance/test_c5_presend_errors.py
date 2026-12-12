"""Batch C5, regression tests for Gemini Neon's round 2 audit, R2-11 part 1 (the model client):
errors raised before anything was sent were booked as cloud spend and retried (RUN-04).

Neon R2-11 (1): `_maybe_processed()` treated every error but a refused connection, a connect or
pool timeout and an HTTP status as possibly billed, so `NoRecordingError` (replay mode), a
`TypeError` or `ValueError` while the body is encoded, `httpx.InvalidURL` and
`httpx.UnsupportedProtocol` each booked `max_usd_per_call` to `spend` and `call_json` retried them,
up to `models.retries + 1` times. The accepted fix (triage, C5): `NoRecordingError` re-raised at
once; those local errors before sending neither booked nor retried.

Shapes fixed here (the plainest where the triage is silent):
- `NoRecordingError` (`portraits.net.client`) from `ctx.http.post_json` propagates out of
  `call_json` and `call_image` unchanged, after one request, like `HostNotAllowedError`.
- A `TypeError`, a `ValueError` that isn't a `json.JSONDecodeError`, `httpx.InvalidURL` or
  `httpx.UnsupportedProtocol` from `post_json` ends the call after one request, raising either
  that error or `ModelUnavailable` (the builder's choice); no `spend` row, no wait (no
  `ctx.clock.sleep`).
- Unchanged (Neon 4.3, guarded here): a `json.JSONDecodeError` (a 2xx whose body isn't JSON) came
  back from the server, so it may have been billed: booked at the estimate and retried by
  `call_json`.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import httpx
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "c5" / "c5_helpers.py"


def _load():
    name = "c5_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


C = _load()
h = C.h


def _call(kind: str, client, run_id):
    if kind == "json":
        return client.call_json(C.json_request(run_id))
    return client.call_image(C.image_request(run_id))


def _raiser(error):
    def respond(url, body, headers):
        raise error

    return respond


@pytest.mark.parametrize("kind", ["json", "image"])
def test_c5_no_recording_error_is_re_raised_at_once_and_books_nothing(tmp_path, monkeypatch, kind):
    """Neon R2-11 (1): replay mode's `NoRecordingError` was retried three times and booked three
    estimates; it is re-raised after one request, with no spend and no wait."""
    from portraits.models.client import make_model_client
    from portraits.net.client import NoRecordingError

    error = NoRecordingError("replay mode records no POST: https://openrouter.ai/api/v1")
    ctx, http, clock = C.cloud_ctx(tmp_path, monkeypatch, _raiser(error))
    run_id = h.add_run(ctx.db)

    with pytest.raises(NoRecordingError):
        _call(kind, make_model_client(ctx), run_id)

    assert len(http.posts) == 1
    assert h.count(ctx.db, "spend") == 0
    assert clock.sleeps == []


def test_c5_a_replay_mode_http_client_costs_nothing_and_is_asked_once(tmp_path, monkeypatch):
    """Neon R2-11 (1), the concrete case: a cloud `call_json` through F-06's real client in
    replay mode, which raises `NoRecordingError` before sending, books no spend and is not
    retried."""
    from portraits.models.client import make_model_client
    from portraits.net.client import NoRecordingError, make_http_client

    settings, env = h.settings_and_env(
        tmp_path, monkeypatch, cloud=True, overrides={"models.steps.precheck.route": "cloud"}
    )
    clock = h.FakeClock()
    real = make_http_client(
        settings,
        env,
        mode="replay",
        fixture_dir=tmp_path / "fixtures",
        clock=clock,
        cache_dir=tmp_path / "http-cache",
    )
    http = h.RecordingHttp(delegate=real, clock=clock)
    ctx = h.make_ctx(settings, env, http=http, clock=clock)
    h.add_teacher(ctx.db, C.TEACHER)
    run_id = h.add_run(ctx.db)

    with pytest.raises(NoRecordingError):
        make_model_client(ctx).call_json(C.json_request(run_id))

    assert len(http.posts) == 1
    assert h.count(ctx.db, "spend") == 0
    assert clock.sleeps == []


_LOCAL_ERRORS = [
    pytest.param(TypeError("Object of type bytes is not JSON serializable"), id="TypeError"),
    pytest.param(ValueError("Circular reference detected"), id="ValueError"),
    pytest.param(httpx.InvalidURL("Invalid non-printable ASCII character in URL"), id="InvalidURL"),
    pytest.param(
        httpx.UnsupportedProtocol("Request URL has an unsupported protocol 'ftp://'."),
        id="UnsupportedProtocol",
    ),
]


@pytest.mark.parametrize("kind", ["json", "image"])
@pytest.mark.parametrize("error", _LOCAL_ERRORS)
def test_c5_an_error_before_sending_is_neither_booked_as_spend_nor_retried(
    tmp_path, monkeypatch, kind, error
):
    """Neon R2-11 (1): an error raised before any byte left (encoding the body, a bad URL, an
    unsupported scheme) booked `max_usd_per_call` per try and was retried; it books nothing and
    ends the call after one request."""
    from portraits.models.client import ModelUnavailable, make_model_client

    ctx, http, clock = C.cloud_ctx(tmp_path, monkeypatch, _raiser(error))
    run_id = h.add_run(ctx.db)

    with pytest.raises((type(error), ModelUnavailable)):
        _call(kind, make_model_client(ctx), run_id)

    assert len(http.posts) == 1, "an error before sending must not be retried"
    assert h.count(ctx.db, "spend") == 0, "nothing was sent, so nothing may be booked"
    assert clock.sleeps == []


def test_c5_a_2xx_answer_without_json_is_still_booked_and_retried(tmp_path, monkeypatch):
    """Neon R2-11 (1), the guard: excluding `ValueError` from encoding must not exclude a
    `json.JSONDecodeError` from the answer: the server answered, so the try may be billed (Neon
    4.3); it is booked at the estimate and `call_json` asks again."""
    from portraits.models.client import make_model_client

    not_json = json.JSONDecodeError("Expecting value", "<html>busy</html>", 0)
    respond = C.answers(not_json, h.openrouter_answer(h.GOOD, cost=0.02))
    ctx, http, _ = C.cloud_ctx(tmp_path, monkeypatch, respond)
    run_id = h.add_run(ctx.db)

    answer = make_model_client(ctx).call_json(C.json_request(run_id))

    assert answer.parsed == h.GOOD
    assert len(http.posts) == 2
    spend = h.rows(ctx.db, "spend")
    assert len(spend) == 2
    assert sum(1 for r in spend if r["estimated"]) == 1
