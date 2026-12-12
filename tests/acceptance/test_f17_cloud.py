"""F-17 acceptance tests, part 2: the optional cloud (PIP-24, RUN-04, IN-11): switched off by
default, the OpenRouter request and its usage and cost, the caps stopping a call before it's made,
the key's secrecy, and `call_image`.

The shapes are fixed in tests/acceptance/test_f17_client.py's docstring (the client) and
tests/acceptance/test_f17_ledger.py's (the ledgers). Added here:
- A cloud call is made only when the step's route (`models.steps.<step>.route`) is `cloud` and
  `models.cloud.enabled` is on. With the cloud off, a cloud step raises `ModelRequestRefused`
  naming `models.cloud.enabled`, before any connection, and no key is needed.
- `call_image(request)` always goes to OpenRouter with `models.cloud.image_model` (whatever
  `models.steps.enhance.route` says), only while `models.cloud.enabled` is on; it sends the
  request's images like `call_json` does and returns the first image of
  `choices[0].message.images` (a `data:image/png;base64,...` URL) as PNG bytes.
- The cost is OpenRouter's `usage.cost` (actual); when the answer has none, it is
  `models.cloud.prices[<model>]["max_usd_per_call"]`, marked estimated.
- Before each cloud call, `check_caps` is asked with that same `max_usd_per_call` as
  `estimate_usd`, the request's `budget`, `teacher_id` and `run_id`; a refusal raises
  `CapReached` (with `.cap`, its message naming the cap) and nothing is sent.
- The key (`OPENROUTER_API_KEY`, from `ctx.env`) goes only into the `Authorization` header of
  requests to `openrouter.ai`; it never appears in a log line, a `ModelAnswer`, an exception's
  message or the database.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import pytest


def _helpers():
    name = "f17_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / "fixtures" / "f17" / "f17_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()

TEACHER = "emma-curtis-hopkins"
SEED_TEACHER = "seed-teacher"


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


def _cloud_ctx(tmp_path, monkeypatch, respond=None, *, cloud=True, overrides=None, log=None):
    ov = {"models.steps.precheck.route": "cloud"}
    ov.update(overrides or {})
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=cloud, overrides=ov)
    clock = h.FakeClock()
    http = h.RecordingHttp(
        respond or (lambda u, b, hd: h.openrouter_answer(h.GOOD)), clock=clock, post_seconds=4.0
    )
    ctx = h.make_ctx(settings, env, http=http, clock=clock, log=log)
    return ctx, http


def _price(settings, model: str) -> float:
    return float(settings.value("models.cloud.prices")[model]["max_usd_per_call"])


# --- the cloud switched off ----------------------------------------------------------------


def test_f17_with_the_cloud_off_a_cloud_step_is_refused_naming_the_setting_no_key_needed(
    tmp_path, monkeypatch
):
    from portraits.models.client import ModelRequestRefused, make_model_client

    ctx, http = _cloud_ctx(tmp_path, monkeypatch, cloud=False)
    assert ctx.settings.value("models.cloud.enabled") is False
    assert not ctx.env.has("OPENROUTER_API_KEY")

    client = make_model_client(ctx)  # starts without a key
    with pytest.raises(ModelRequestRefused) as caught:
        client.call_json(_request())
    assert "models.cloud.enabled" in str(caught.value)

    with pytest.raises(ModelRequestRefused) as caught:
        client.call_image(
            _request(
                step="enhance", prompt_name="enhance_keyed.md", prompt_version="1", schema=None
            )
        )
    assert "models.cloud.enabled" in str(caught.value)

    assert http.calls == []
    assert h.count(ctx.db, "spend") == 0
    assert h.count(ctx.db, "worker_time") == 0

    # a local step still works, and goes nowhere near OpenRouter
    h.add_teacher(ctx.db, TEACHER)
    answer = client.call_json(_request(step="note_kind", prompt_name="note_kind.md"))
    assert answer.backend == "local"
    assert all(urlsplit(c["url"]).hostname != "openrouter.ai" for c in http.calls)


# --- a cloud call --------------------------------------------------------------------------


def test_f17_every_cloud_request_asks_for_usage_and_its_cost_is_recorded_with_its_budget(
    tmp_path, monkeypatch
):
    from portraits.models.client import make_model_client

    ctx, http = _cloud_ctx(tmp_path, monkeypatch)
    h.add_teacher(ctx.db, TEACHER)
    run_id = h.add_run(ctx.db)
    image = h.png(120, 90, seed=4)
    cloud_model = ctx.settings.value("models.steps.precheck.cloud_model")

    answer = make_model_client(ctx).call_json(
        _request(images=[image], teacher_id=TEACHER, run_id=run_id)
    )

    (post,) = http.posts
    url = urlsplit(post["url"])
    assert url.scheme == "https" and url.hostname == "openrouter.ai"
    assert url.path.endswith("/chat/completions")
    body = post["body"]
    assert body["model"] == cloud_model
    assert body["usage"] == {"include": True}
    assert body["response_format"]["type"] == "json_schema"
    # the wire copy drops the bounds Anthropic's strict schemas refuse (ruling 2026-12-10,
    # Neon 4.5); the answer is still validated against the full h.SCHEMA
    wire = json.loads(json.dumps(h.SCHEMA))
    del wire["properties"]["face_box"]["minItems"], wire["properties"]["face_box"]["maxItems"]
    assert body["response_format"]["json_schema"]["schema"] == wire
    (image_url,) = h.image_parts(body)
    assert base64.b64decode(image_url.split(",", 1)[1]) == image

    assert answer.parsed == h.GOOD
    assert answer.backend == "cloud"
    assert answer.model == cloud_model
    assert answer.cost_usd == pytest.approx(0.0123)
    assert answer.cost_estimated is False
    assert answer.seconds == pytest.approx(4.0, abs=0.01)

    (spend,) = h.rows(ctx.db, "spend")
    assert spend["run_id"] == run_id
    assert spend["teacher_id"] == TEACHER
    assert spend["step"] == "precheck"
    assert spend["model"] == cloud_model
    assert spend["route"] == "cloud"
    assert spend["dollars"] == pytest.approx(0.0123)
    assert spend["budget"] == "regular"
    assert not spend["estimated"]
    assert spend["at"]

    # the cloud call's seconds go into the time ledger too, as `cloud`
    (time_row,) = h.rows(ctx.db, "worker_time")
    assert time_row["backend"] == "cloud"
    assert time_row["model"] == cloud_model
    assert time_row["seconds"] == pytest.approx(4.0, abs=0.01)


def test_f17_a_cloud_call_with_no_cost_back_is_booked_at_the_settings_price_marked_estimated(
    tmp_path, monkeypatch
):
    from portraits.models.client import make_model_client

    ctx, http = _cloud_ctx(
        tmp_path, monkeypatch, lambda u, b, hd: h.openrouter_answer(h.GOOD, cost=None)
    )
    h.add_teacher(ctx.db, TEACHER)
    run_id = h.add_run(ctx.db)
    cloud_model = ctx.settings.value("models.steps.precheck.cloud_model")

    answer = make_model_client(ctx).call_json(
        _request(teacher_id=TEACHER, run_id=run_id, budget="side_by_side")
    )
    price = _price(ctx.settings, cloud_model)
    assert answer.cost_usd == pytest.approx(price)
    assert answer.cost_estimated is True
    (spend,) = h.rows(ctx.db, "spend")
    assert spend["dollars"] == pytest.approx(price)
    assert spend["estimated"]
    assert spend["budget"] == "side_by_side"


# --- the caps stop the next cloud call before it's made ------------------------------------


def _seed(ctx, scenario: str) -> tuple[int, str]:
    """Spend so far for each cap's scenario, booked through `record_spend` (stubbed costs).
    Each scenario fills one cap exactly and leaves every other cap with room, so any positive
    estimate crosses that one cap only. Returns the current run and the teacher to call for."""
    from portraits.models.ledger import record_spend

    db = ctx.db
    model = ctx.settings.value("models.steps.precheck.cloud_model")
    h.add_teacher(db, SEED_TEACHER)
    h.add_teacher(db, TEACHER)

    def book(run_id, dollars, budget, at, teacher=SEED_TEACHER):
        record_spend(
            db,
            run_id=run_id,
            teacher_id=teacher,
            step="precheck",
            model=model,
            dollars=dollars,
            estimated=False,
            budget=budget,
            at=at,
        )

    if scenario == "first_pass":
        for day, dollars in (
            (datetime(2026, 11, 20, 2, tzinfo=h.T0.tzinfo), 60.0),
            (datetime(2026, 12, 1, 2, tzinfo=h.T0.tzinfo), 40.0),
        ):
            book(h.add_run(db, day), dollars, "first_pass", day)
        return h.add_run(db, h.T0), TEACHER
    if scenario == "night":
        run_id = h.add_run(db, h.T0)
        book(run_id, 10.0, "regular", h.T0)
        return run_id, TEACHER
    if scenario == "month":
        for d in (2, 3, 4):
            day = datetime(2026, 12, d, 2, tzinfo=h.T0.tzinfo)
            book(h.add_run(db, day), 10.0, "regular", day)
        return h.add_run(db, h.T0), TEACHER
    if scenario == "teacher_run":
        run_id = h.add_run(db, h.T0)
        book(run_id, 2.0, "regular", h.T0, teacher=TEACHER)
        return run_id, TEACHER
    limits = {"trial": 27.0, "trial_examples": 3.0, "side_by_side": 10.0}
    day = datetime(2026, 12, 5, 2, tzinfo=h.T0.tzinfo)
    book(h.add_run(db, day, kind="trial"), limits[scenario], scenario, day)
    return h.add_run(db, h.T0, kind="trial"), TEACHER


@pytest.mark.parametrize(
    ("cap", "budget"),
    [
        ("first_pass", "first_pass"),
        ("night", "regular"),
        ("month", "regular"),
        ("teacher_run", "regular"),
        ("trial", "trial"),
        ("trial_examples", "trial_examples"),
        ("side_by_side", "side_by_side"),
    ],
)
def test_f17_each_cloud_cap_crossed_with_stubbed_costs_stops_the_next_cloud_call_before_its_made(
    tmp_path, monkeypatch, cap, budget
):
    from portraits.models.client import make_model_client
    from portraits.models.ledger import CapReached

    ctx, http = _cloud_ctx(tmp_path, monkeypatch)
    run_id, teacher = _seed(ctx, cap)
    spend_before = h.rows(ctx.db, "spend")

    with pytest.raises(CapReached) as caught:
        make_model_client(ctx).call_json(_request(teacher_id=teacher, run_id=run_id, budget=budget))
    assert caught.value.cap == cap
    assert cap in str(caught.value)  # reported, naming the cap
    assert http.calls == []
    assert h.rows(ctx.db, "spend") == spend_before
    assert h.count(ctx.db, "worker_time") == 0


def test_f17_below_the_caps_the_cloud_call_is_made(tmp_path, monkeypatch):
    from portraits.models.client import make_model_client
    from portraits.models.ledger import record_spend

    ctx, http = _cloud_ctx(tmp_path, monkeypatch)
    model = ctx.settings.value("models.steps.precheck.cloud_model")
    h.add_teacher(ctx.db, SEED_TEACHER)
    h.add_teacher(ctx.db, TEACHER)
    run_id = h.add_run(ctx.db, h.T0)
    record_spend(
        ctx.db,
        run_id=run_id,
        teacher_id=SEED_TEACHER,
        step="precheck",
        model=model,
        dollars=5.0,
        estimated=False,
        budget="regular",
        at=h.T0,
    )
    make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert len(http.posts) == 1
    assert h.count(ctx.db, "spend") == 2


# --- the key -------------------------------------------------------------------------------


def test_f17_the_openrouter_key_goes_only_to_openrouter_never_into_logs_answers_or_errors(
    tmp_path, monkeypatch, caplog, capsys
):
    import httpx

    from portraits.models.client import (
        ModelAnswerInvalid,
        ModelUnavailable,
        make_model_client,
    )
    from portraits.models.ledger import CapReached, record_spend

    caplog.set_level(logging.DEBUG)
    key = h.fake_openrouter_key()
    log = h.RecordingLog()
    mode = {"now": "good"}

    def respond(url, body, headers):
        if urlsplit(url).hostname != "openrouter.ai":
            return h.llama_answer(h.GOOD)
        if mode["now"] == "bad":
            return h.openrouter_answer("not json, and no key here")
        if mode["now"] == "down":
            raise httpx.ConnectError("connection refused")
        return h.openrouter_answer(h.GOOD)

    ctx, http = _cloud_ctx(tmp_path, monkeypatch, respond, log=log)
    assert ctx.env.get("OPENROUTER_API_KEY") == key
    h.add_teacher(ctx.db, TEACHER)
    h.add_teacher(ctx.db, SEED_TEACHER)
    run_id = h.add_run(ctx.db)
    client = make_model_client(ctx)
    texts: list[str] = [repr(client), str(client)]

    # a good cloud call
    answer = client.call_json(_request(teacher_id=TEACHER, run_id=run_id))
    texts += [repr(answer), str(answer), answer.raw_text, json.dumps(answer.parsed)]

    # a local call while the cloud is on: no key goes to the local endpoint
    local = client.call_json(
        _request(step="note_kind", prompt_name="note_kind.md", teacher_id=TEACHER, run_id=run_id)
    )
    texts += [repr(local), local.raw_text]

    # two bad answers
    mode["now"] = "bad"
    with pytest.raises(ModelAnswerInvalid) as bad:
        client.call_json(_request(teacher_id=TEACHER, run_id=run_id, attempt=1))
    texts += [str(bad.value), repr(bad.value), bad.value.raw_text]

    # a server that doesn't answer
    mode["now"] = "down"
    with pytest.raises(ModelUnavailable) as down:
        client.call_json(_request(teacher_id=TEACHER, run_id=run_id, attempt=2))
    texts += [str(down.value), repr(down.value)]

    # a cap
    record_spend(
        ctx.db,
        run_id=run_id,
        teacher_id=SEED_TEACHER,
        step="precheck",
        model=ctx.settings.value("models.steps.precheck.cloud_model"),
        dollars=10.0,
        estimated=False,
        budget="regular",
        at=h.T0,
    )
    with pytest.raises(CapReached) as capped:
        client.call_json(_request(teacher_id=TEACHER, run_id=run_id, attempt=3))
    texts += [str(capped.value), repr(capped.value)]

    # the key went out, and only to openrouter.ai, in the Authorization header
    cloud_posts = [c for c in http.posts if urlsplit(c["url"]).hostname == "openrouter.ai"]
    other_posts = [c for c in http.posts if urlsplit(c["url"]).hostname != "openrouter.ai"]
    assert cloud_posts and other_posts
    for c in cloud_posts:
        auth = {k.lower(): v for k, v in c["headers"].items()}.get("authorization")
        assert auth == f"Bearer {key}"
        assert key not in json.dumps(c["body"])
    for c in other_posts:
        assert key not in json.dumps(c["headers"]) + json.dumps(c["body"])

    # and nowhere else
    out = capsys.readouterr()
    texts += [log.text(), caplog.text, out.out, out.err]
    for table in ("spend", "worker_time", "step_cache"):
        texts.append(json.dumps(h.rows(ctx.db, table), default=str))
    for text in texts:
        assert key not in text


# --- call_image ----------------------------------------------------------------------------


def test_f17_call_image_goes_to_the_cloud_image_model_and_its_cost_is_booked(tmp_path, monkeypatch):
    from portraits.models.client import make_model_client

    made = h.png(96, 96, seed=11)
    ctx, http = _cloud_ctx(tmp_path, monkeypatch, lambda u, b, hd: h.openrouter_image_answer(made))
    h.add_teacher(ctx.db, TEACHER)
    run_id = h.add_run(ctx.db)
    image_model = ctx.settings.value("models.cloud.image_model")
    sent = h.png(300, 400, seed=12)

    answer = make_model_client(ctx).call_image(
        _request(
            step="enhance",
            prompt_name="enhance_keyed.md",
            prompt_version="1",
            schema=None,
            images=[sent],
            teacher_id=TEACHER,
            run_id=run_id,
        )
    )
    assert answer.image == made
    assert answer.backend == "cloud"
    assert answer.model == image_model
    assert answer.cost_usd == pytest.approx(0.134)

    (post,) = http.posts
    assert urlsplit(post["url"]).hostname == "openrouter.ai"
    assert post["body"]["model"] == image_model
    assert post["body"]["usage"] == {"include": True}
    (image_url,) = h.image_parts(post["body"])
    assert base64.b64decode(image_url.split(",", 1)[1]) == sent

    (spend,) = h.rows(ctx.db, "spend")
    assert spend["model"] == image_model
    assert spend["step"] == "enhance"
    assert spend["dollars"] == pytest.approx(0.134)
    assert spend["route"] == "cloud"
