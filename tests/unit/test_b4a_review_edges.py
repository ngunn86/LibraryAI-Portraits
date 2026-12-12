"""B4A's own unit tests for the review of 08a6568: which failed tries count as possibly billed,
the night of a run with no start on record, and values the wire schema keeps."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime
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


def _request(**changes):
    from portraits.models.client import ModelRequest

    args = {
        "step": "precheck",
        "prompt_name": "precheck.md",
        "prompt_version": "2",
        "text": "Is this photograph usable?",
        "schema": h.SCHEMA,
        "images": [h.png(64, 48, seed=1)],
        "teacher_id": TEACHER,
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
        run_id=run_id,
    )


def _cloud_ctx(tmp_path, monkeypatch, respond):
    ov = {"models.steps.precheck.route": "cloud", "models.retries": 2}
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=True, overrides=ov)
    clock = h.FakeClock()
    http = h.RecordingHttp(respond, clock=clock, post_seconds=1.0)
    ctx = h.make_ctx(settings, env, http=http, clock=clock)
    h.add_teacher(ctx.db, TEACHER)
    return ctx, http


def _price(ctx, model):
    return float(ctx.settings.value("models.cloud.prices")[model]["max_usd_per_call"])


def _sequence(*items):
    it = iter(items)

    def respond(url, body, headers):
        item = next(it)
        if isinstance(item, Exception):
            raise item
        return item

    return respond


def _dropped():
    return httpx.RemoteProtocolError("server disconnected without sending a response")


@pytest.mark.parametrize(
    "error",
    [
        _dropped(),
        httpx.ReadError("connection reset"),
        json.JSONDecodeError("Expecting value", "<html>busy</html>", 0),
    ],
)
def test_b4a_a_cloud_check_failing_after_sending_is_booked_at_the_estimate(
    tmp_path, monkeypatch, error
):
    from portraits.models.client import make_model_client

    ctx, http = _cloud_ctx(tmp_path, monkeypatch, _sequence(error, h.openrouter_answer(h.GOOD)))
    run_id = h.add_run(ctx.db)
    model = ctx.settings.value("models.steps.precheck.cloud_model")
    answer = make_model_client(ctx).call_json(_request(run_id=run_id))
    assert len(http.posts) == 2  # a check is still asked again while the caps fit
    first, second = h.rows(ctx.db, "spend")
    assert first["dollars"] == pytest.approx(_price(ctx, model)) and first["estimated"]
    assert answer.cost_usd == pytest.approx(first["dollars"] + second["dollars"])
    assert answer.cost_estimated is True


@pytest.mark.parametrize(
    "error", [httpx.ConnectError("refused"), httpx.ConnectTimeout("connect timed out")]
)
def test_b4a_a_cloud_request_that_never_left_books_no_spend(tmp_path, monkeypatch, error):
    from portraits.models.client import make_model_client

    ctx, http = _cloud_ctx(tmp_path, monkeypatch, _sequence(error, h.openrouter_answer(h.GOOD)))
    run_id = h.add_run(ctx.db)
    make_model_client(ctx).call_json(_request(run_id=run_id))
    assert len(http.posts) == 2
    assert len(h.rows(ctx.db, "spend")) == 1  # only the answered try


@pytest.mark.parametrize(
    "error", [_dropped(), json.JSONDecodeError("Expecting value", "<html>busy</html>", 0)]
)
def test_b4a_an_image_call_failing_after_sending_is_not_sent_again(tmp_path, monkeypatch, error):
    from portraits.models.client import ModelUnavailable, make_model_client

    made = h.png(96, 96, seed=11)
    ctx, http = _cloud_ctx(
        tmp_path, monkeypatch, _sequence(error, h.openrouter_image_answer(made))
    )
    run_id = h.add_run(ctx.db)
    with pytest.raises(ModelUnavailable):
        make_model_client(ctx).call_image(_image_request(run_id))
    assert len(http.posts) == 1
    (spend,) = h.rows(ctx.db, "spend")
    assert spend["estimated"]


def test_b4a_an_image_call_whose_connection_was_refused_is_tried_again(tmp_path, monkeypatch):
    from portraits.models.client import make_model_client

    made = h.png(96, 96, seed=11)
    ctx, http = _cloud_ctx(
        tmp_path,
        monkeypatch,
        _sequence(httpx.ConnectError("refused"), h.openrouter_image_answer(made)),
    )
    run_id = h.add_run(ctx.db)
    assert make_model_client(ctx).call_image(_image_request(run_id)).image == made
    assert len(http.posts) == 2


# --- the night of a run with no start on record ---------------------------------------------

EVENING = datetime(2026, 12, 9, 23, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 10, 0, 30, tzinfo=UTC)  # the same night (schedule.hour 1)


def _db_with_evening_spend_and_time():
    from portraits.config import load_settings
    from portraits.db.store import open_test_db
    from portraits.models.ledger import record_spend, record_time

    db, settings = open_test_db(), load_settings(overrides={"schedule.hour": 1})
    h.add_teacher(db, "seed-teacher")
    run_a = h.add_run(db, EVENING)
    record_spend(
        db,
        run_id=run_a,
        teacher_id="seed-teacher",
        step="precheck",
        model="anthropic/claude-haiku-5.5",
        dollars=9.8,
        estimated=False,
        budget="regular",
        at=EVENING,
    )
    record_time(
        db,
        run_id=run_a,
        teacher_id="seed-teacher",
        step="precheck",
        backend="local",
        model="m",
        seconds=240 * 60,
        at=EVENING,
    )
    return db, settings, run_a


def test_b4a_a_run_without_a_start_falls_in_the_night_holding_now():
    from portraits.models.ledger import check_caps, check_time

    db, settings, run_a = _db_with_evening_spend_and_time()
    missing = run_a + 100  # no row in runs
    verdict = check_caps(
        db,
        settings,
        estimate_usd=0.5,
        budget="regular",
        teacher_id=None,
        run_id=missing,
        now=NOW,
    )
    assert verdict.ok is False and verdict.cap == "night"
    assert check_time(db, settings, run_id=missing, now=NOW).over is True
    # the next night has its own
    later = datetime(2026, 12, 10, 1, 0, tzinfo=UTC)
    assert check_time(db, settings, run_id=missing, now=later).over is False


# --- values the wire schema keeps -----------------------------------------------------------


def test_b4a_the_wire_schema_keeps_enum_const_default_and_examples_values():
    from portraits.models.client import _wire_schema

    schema = {
        "type": "object",
        "properties": {
            "maximum": {"type": "number", "maximum": 1},  # a property named like a keyword
            "limits": {
                "type": "object",
                "enum": [{"maximum": 2}],
                "const": {"minLength": 3},
                "default": {"maxItems": 4},
                "examples": [{"minimum": 0}],
            },
        },
    }
    wire = _wire_schema(schema)
    assert wire["properties"]["maximum"] == {"type": "number"}
    assert wire["properties"]["limits"] == schema["properties"]["limits"]
