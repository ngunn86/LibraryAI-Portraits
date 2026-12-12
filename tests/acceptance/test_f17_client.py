"""F-17 acceptance tests, part 1: the model client against the local endpoint (PIP-24, PIP-22,
PIP-09, RUN-06): the request's shape on the wire, the loopback rule, bad answers, a server that
doesn't answer, the image rules, the step cache, the family rule, unknown model ids and the time
budget's refusal.

Shapes the F-17 tests fix (this docstring is the reference for all four files; where the card is
silent, the plainest name was picked and is fixed here):

`portraits.models.client`:
- `ModelRequest`, a dataclass built with keywords: `step` (`precheck`, `same_photo`,
  `draft_check`, `note_kind`, `enhance`), `prompt_name` (`"precheck.md"`), `prompt_version`
  (str), `text` (the prompt's text, sent as is), `schema` (the answer's JSON schema, a dict;
  `None` only for `call_image`), and optional `images` (a sequence of PNG bytes, sent in order;
  default empty), `teacher_id` (default `None`), `run_id` (default `None`), `budget`
  (`regular` (default), `first_pass`, `trial`, `trial_examples`, `side_by_side`), `attempt`
  (default 0), `note` (default `None`), `image_family` (the family, as `models.families` names
  it, of the image model that made the images, or `None`) and `model` (a model id from the
  settings to use instead of the step's own, for example the draft check's alternate; default
  `None`).
- `ModelAnswer`: `parsed` (the answer's JSON), `raw_text` (the model's text), `backend`
  (`"local"` or `"cloud"`; the stub's is `"stub"`), `model` (the id used), `seconds` (float),
  `cost_usd` (float; 0 for local), `cost_estimated` (bool), `cache_hit` (bool).
- `ImageAnswer`: `image` (PNG bytes), `backend`, `model`, `seconds`, `cost_usd`,
  `cost_estimated`.
- `make_model_client(ctx) -> ModelClient`; `ModelClient.call_json(request) -> ModelAnswer` and
  `ModelClient.call_image(request) -> ImageAnswer`.
- Exceptions: `ModelRequestRefused` (every refusal before sending, its message naming what was
  refused: the setting `models.cloud.enabled`, the image's fault, the unknown model id, both
  sides of the family rule), `ModelAnswerInvalid` (with `.raw_text`, the second bad answer's
  text), `ModelUnavailable`. `CapReached` and `TimeBudgetReached` come from `ledger` (part 3)
  and may be re-exported.

How the client works (fixed here):
- **Settings** are read only through F-51's `settings.value(dotted_name)`. A step's route is
  `models.steps.<step>.route`. A local call uses `models.local.model` (or `request.model`) at
  `models.local.endpoint` + `/chat/completions`. A cloud call uses
  `models.steps.<step>.cloud_model` (or `request.model`) at `models.cloud.endpoint` +
  `/chat/completions`; `call_image` always uses `models.cloud.image_model` there. A model id is
  known when `models.families` names it (and, for a cloud call, `models.cloud.prices` too).
- **Start-up:** `make_model_client(ctx)` raises F-51's `ConfigError` naming
  `models.local.endpoint` when that address isn't on loopback (127.0.0.0/8, `::1`,
  `localhost`). It needs no OpenRouter key while the cloud is off.
- **Every request goes out through `ctx.http.post_json(url, body, headers=...)`** (F-06's
  client on the workstation, so its allowlist applies), as an OpenAI-style chat request:
  `model`; `messages` holding the text and each image as an `image_url` part whose URL is
  `data:image/png;base64,<the PNG's bytes>`; `response_format` =
  `{"type": "json_schema", "json_schema": {"name": ..., "schema": <request.schema>, ...}}`; not
  streamed. Local requests also carry `chat_template_kwargs: {"enable_thinking": false}` and no
  key. Cloud requests carry `usage: {"include": true}` and the key as
  `Authorization: Bearer <OPENROUTER_API_KEY>`, read from `ctx.env` and sent only to
  `openrouter.ai`.
- The answer's text is `choices[0].message.content`; it must parse as JSON and validate
  against `request.schema` (`jsonschema`); otherwise the request is sent once more, and a
  second bad answer raises `ModelAnswerInvalid`. Nothing invalid is cached.
- A server that doesn't answer (connection refused or closed without an answer, a timeout, or
  any error from `post_json` other than F-06's `HostNotAllowedError`) is tried
  `models.retries` more times (so `retries + 1` requests in all), then `ModelUnavailable`.
  It never switches to the cloud by itself. Waits go only through `ctx.clock.sleep`.
- **Seconds** are measured with `ctx.clock.now()` before and after each request.
- **Images**, checked before anything is sent: each must be a PNG, 8 bits per channel, at most
  `max_model_image_px` (1,600) px on its long side, and under 5 MB (5 * 1024 * 1024 bytes);
  anything else raises `ModelRequestRefused`.
- **The step cache** (F-04's `cache_key`/`get_cached`/`put_cached`, keyed on the images, the
  step, the model used, the prompt version, the note and the attempt): a hit returns a
  `ModelAnswer` with `cache_hit=True`, sends nothing and writes no ledger row.
- **The family rule (PIP-09):** a request whose `image_family` equals the family of the model it
  would use is refused, the message naming that model id and the image family.
- **Order of checks before sending:** the request's own checks (route and cloud switch, model
  id, family, images), then the cache, then the time budget (local) or the caps (cloud).
- **Ledgers:** every call that gets an answer adds one `worker_time` row (run, teacher, step,
  backend `local` or `cloud`, model, seconds, at). A cloud call also adds one `spend` row
  (part 3). A local call adds no `spend` row. Before a local call with a `run_id`,
  `check_time` is asked and an "over" answer raises `TimeBudgetReached`.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
from datetime import timedelta
from pathlib import Path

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


def _local_ctx(
    tmp_path, monkeypatch, respond=None, *, overrides=None, post_seconds=0.0, cloud=False
):
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=cloud, overrides=overrides)
    clock = h.FakeClock()
    http = h.RecordingHttp(
        respond or (lambda u, b, hd: h.llama_answer(h.GOOD)), clock=clock, post_seconds=post_seconds
    )
    ctx = h.make_ctx(settings, env, http=http, clock=clock)
    return ctx, http


# --- the main example: a request to the local endpoint, on loopback ------------------------


@pytest.mark.loopback
def test_f17_a_request_goes_to_the_local_endpoint_with_response_format_and_no_thinking(
    tmp_path,
):
    from portraits.config import Env, load_settings
    from portraits.models.client import make_model_client
    from portraits.net.client import make_http_client

    with h.StandInLlamaServer([h.llama_answer(h.GOOD)]) as server:
        settings = load_settings(overrides={"models.local.endpoint": server.endpoint})
        env = Env.for_tests()  # no OpenRouter key: none is needed with the cloud off
        clock = h.FakeClock()
        http = make_http_client(settings, env, clock=clock, cache_dir=tmp_path / "http-cache")
        ctx = h.make_ctx(settings, env, http=http, clock=clock)
        h.add_teacher(ctx.db, TEACHER)
        run_id = h.add_run(ctx.db)
        image = h.png(200, 150, seed=3)

        client = make_model_client(ctx)
        answer = h.run_with_limit(
            lambda: client.call_json(_request(images=[image], teacher_id=TEACHER, run_id=run_id))
        )

        seen = server.seen
    # one OpenAI-style chat request, to the endpoint in settings
    assert len(seen) == 1
    assert seen[0]["path"] == "/v1/chat/completions"
    body = json.loads(seen[0]["body"])
    assert body["model"] == settings.value("models.local.model")
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == h.SCHEMA
    assert body["chat_template_kwargs"]["enable_thinking"] is False
    assert body.get("stream") in (None, False)
    assert "Is this photograph usable?" in h.text_of(body)
    urls = h.image_parts(body)
    assert len(urls) == 1
    assert urls[0].startswith("data:image/png;base64,")
    assert base64.b64decode(urls[0].split(",", 1)[1]) == image
    headers = {k.lower(): v for k, v in seen[0]["headers"].items()}
    assert "authorization" not in headers

    # the answer comes back parsed
    assert answer.parsed == h.GOOD
    assert json.loads(answer.raw_text) == h.GOOD
    assert answer.backend == "local"
    assert answer.model == settings.value("models.local.model")
    assert answer.cache_hit is False
    assert answer.cost_usd == 0

    # the time ledger gains one row; the spend ledger gains nothing
    time_rows = h.rows(ctx.db, "worker_time")
    assert len(time_rows) == 1
    row = time_rows[0]
    assert row["run_id"] == run_id
    assert row["teacher_id"] == TEACHER
    assert row["step"] == "precheck"
    assert row["backend"] == "local"
    assert row["model"] == settings.value("models.local.model")
    assert row["seconds"] >= 0
    assert row["at"]
    assert h.count(ctx.db, "spend") == 0


def test_f17_seconds_are_measured_on_the_clock_and_recorded(tmp_path, monkeypatch):
    from portraits.models.client import make_model_client

    ctx, http = _local_ctx(tmp_path, monkeypatch, post_seconds=7.0)
    h.add_teacher(ctx.db, TEACHER)
    run_id = h.add_run(ctx.db)
    answer = make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert answer.seconds == pytest.approx(7.0, abs=0.01)
    (row,) = h.rows(ctx.db, "worker_time")
    assert row["seconds"] == pytest.approx(7.0, abs=0.01)
    assert len(http.posts) == 1


# --- the loopback rule ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "endpoint",
    ["http://10.0.0.5:8080/v1", "http://example.com:8080/v1", "https://openrouter.ai/api/v1"],
)
def test_f17_the_local_endpoint_must_be_on_loopback_refused_at_start_up_naming_the_setting(
    tmp_path, monkeypatch, endpoint
):
    from portraits.config import ConfigError, load_settings
    from portraits.models.client import make_model_client

    # F-51 refuses it when the settings load ...
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"models.local.endpoint": endpoint})
    assert "models.local.endpoint" in str(caught.value)

    # ... and the model client refuses it at start-up, whatever settings object it is given
    settings, env = h.settings_and_env(tmp_path, monkeypatch)
    proxy = h.SettingsProxy(settings, {"models.local.endpoint": endpoint})
    http = h.RecordingHttp(lambda u, b, hd: h.llama_answer(h.GOOD))
    ctx = h.make_ctx(proxy, env, http=http)
    with pytest.raises(ConfigError) as caught:
        client = make_model_client(ctx)
        client.call_json(_request())
    assert "models.local.endpoint" in str(caught.value)
    assert http.calls == []


def test_f17_a_loopback_endpoint_is_accepted(tmp_path, monkeypatch):
    from portraits.models.client import make_model_client

    for endpoint in ("http://127.0.0.1:18080/v1", "http://localhost:18080/v1"):
        ctx, http = _local_ctx(tmp_path, monkeypatch, overrides={"models.local.endpoint": endpoint})
        make_model_client(ctx).call_json(_request())
        assert http.posts[-1]["url"] == endpoint + "/chat/completions"


# --- bad answers ---------------------------------------------------------------------------


def test_f17_an_answer_that_isnt_valid_json_or_doesnt_match_the_schema_is_asked_again_once(
    tmp_path, monkeypatch
):
    from portraits.models.client import make_model_client

    # not JSON, then good: asked once more, and the good answer comes back
    answers = iter([h.llama_answer("I think it passes."), h.llama_answer(h.GOOD)])
    ctx, http = _local_ctx(tmp_path, monkeypatch, lambda u, b, hd: next(answers))
    answer = make_model_client(ctx).call_json(_request())
    assert answer.parsed == h.GOOD
    assert len(http.posts) == 2


def test_f17_a_second_bad_answer_is_model_answer_invalid_with_the_raw_text_kept(
    tmp_path, monkeypatch
):
    from portraits.models.client import ModelAnswerInvalid, make_model_client

    second = json.dumps({"verdict": "maybe", "face_box": [1, 2]})  # parses, fails the schema
    answers = iter([h.llama_answer("{not json"), h.llama_answer(second)])
    ctx, http = _local_ctx(tmp_path, monkeypatch, lambda u, b, hd: next(answers))
    client = make_model_client(ctx)
    with pytest.raises(ModelAnswerInvalid) as caught:
        client.call_json(_request())
    assert caught.value.raw_text == second
    assert len(http.posts) == 2  # asked again once, no more
    assert h.count(ctx.db, "step_cache") == 0  # nothing invalid is cached


# --- a server that doesn't answer ----------------------------------------------------------


@pytest.mark.loopback
def test_f17_with_the_local_server_not_answering_it_raises_model_unavailable_after_retries(
    tmp_path, monkeypatch
):
    from portraits.models.client import ModelUnavailable, make_model_client
    from portraits.net.client import make_http_client

    with h.StandInLlamaServer(["drop"]) as server:
        # the cloud is switched on, with its key, and still never used by itself
        settings, env = h.settings_and_env(
            tmp_path,
            monkeypatch,
            cloud=True,
            overrides={"models.local.endpoint": server.endpoint, "models.retries": 2},
        )
        clock = h.FakeClock()
        real = make_http_client(settings, env, clock=clock, cache_dir=tmp_path / "http-cache")
        http = h.RecordingHttp(delegate=real)
        ctx = h.make_ctx(settings, env, http=http, clock=clock)
        client = make_model_client(ctx)
        with pytest.raises(ModelUnavailable):
            h.run_with_limit(lambda: client.call_json(_request()))
        seen = server.seen

    assert len(seen) == 3  # models.retries (2) more after the first
    assert len(http.calls) == 3
    assert all(c["url"].startswith(server.endpoint) for c in http.calls)
    assert not any("openrouter.ai" in c["url"] for c in http.calls)
    assert h.count(ctx.db, "spend") == 0
    assert h.count(ctx.db, "step_cache") == 0


def test_f17_a_transport_error_on_every_try_is_model_unavailable_and_never_a_cloud_call(
    tmp_path, monkeypatch
):
    import httpx

    from portraits.models.client import ModelUnavailable, make_model_client

    def refuse(url, body, headers):
        raise httpx.ConnectError("connection refused")

    ctx, http = _local_ctx(
        tmp_path, monkeypatch, refuse, cloud=True, overrides={"models.retries": 1}
    )
    with pytest.raises(ModelUnavailable):
        make_model_client(ctx).call_json(_request())
    assert len(http.posts) == 2
    assert all("openrouter.ai" not in c["url"] for c in http.calls)


# --- the images (PIP-22) -------------------------------------------------------------------


def test_f17_an_8_bit_png_within_the_limits_is_sent(tmp_path, monkeypatch):
    from portraits.models.client import make_model_client

    ctx, http = _local_ctx(tmp_path, monkeypatch)
    image = h.png(1600, 900, seed=5)
    make_model_client(ctx).call_json(_request(images=[image, h.png(800, 1600, seed=6)]))
    urls = h.image_parts(http.posts[0]["body"])
    assert len(urls) == 2
    assert all(u.startswith("data:image/png;base64,") for u in urls)
    assert base64.b64decode(urls[0].split(",", 1)[1]) == image


def _oversized_by_bytes() -> bytes:
    data = h.png(1600, 1600, seed=9)  # noise does not compress: about 7.7 MB
    assert len(data) >= 5 * 1024 * 1024
    return data


@pytest.mark.parametrize(
    ("label", "make"),
    [
        ("a TIFF", lambda: h.encoded("TIFF")),
        ("a JPEG", lambda: h.encoded("JPEG")),
        ("a PNG over 1,600 px wide", lambda: h.png(1601, 40)),
        ("a PNG over 1,600 px tall", lambda: h.png(40, 1700)),
        ("a 16-bit PNG", lambda: h.png(64, 48, mode="I;16")),
        ("a PNG of 5 MB or more", _oversized_by_bytes),
        ("bytes that aren't an image", lambda: b"\x89PNG\r\n\x1a\n not really"),
    ],
)
def test_f17_every_image_is_an_8_bit_png_within_limits_anything_else_refused_before_sending(
    tmp_path, monkeypatch, label, make
):
    from portraits.models.client import ModelRequestRefused, make_model_client

    ctx, http = _local_ctx(tmp_path, monkeypatch)
    bad = make()
    with pytest.raises(ModelRequestRefused):
        make_model_client(ctx).call_json(_request(images=[h.png(64, 48), bad]))
    assert http.calls == [], f"{label} was sent"
    assert h.count(ctx.db, "worker_time") == 0
    assert h.count(ctx.db, "step_cache") == 0


# --- the step cache ------------------------------------------------------------------------


def test_f17_a_second_identical_call_is_served_from_the_step_cache_with_no_request(
    tmp_path, monkeypatch
):
    from portraits.models.client import make_model_client

    ctx, http = _local_ctx(tmp_path, monkeypatch)
    h.add_teacher(ctx.db, TEACHER)
    run_id = h.add_run(ctx.db)
    client = make_model_client(ctx)
    first = client.call_json(_request(teacher_id=TEACHER, run_id=run_id))
    second = client.call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert len(http.posts) == 1
    assert first.cache_hit is False
    assert second.cache_hit is True
    assert second.parsed == first.parsed == h.GOOD
    assert h.count(ctx.db, "worker_time") == 1  # a hit is no call: no second time row
    assert h.count(ctx.db, "spend") == 0

    # a new client on the same database (a resumed run) is served from the cache too
    third = make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert third.cache_hit is True
    assert len(http.posts) == 1


def test_f17_changing_image_step_model_prompt_version_note_or_attempt_makes_a_new_call(
    tmp_path, monkeypatch
):
    from portraits.models.client import make_model_client

    ctx, http = _local_ctx(tmp_path, monkeypatch)
    client = make_model_client(ctx)
    client.call_json(_request())
    assert len(http.posts) == 1

    alternate = ctx.settings.value("models.steps.draft_check.alternate")
    variants = {
        "an image": {"images": [h.png(64, 48, seed=2)]},
        "the step": {"step": "note_kind", "prompt_name": "note_kind.md"},
        "the model": {"model": alternate},
        "the prompt version": {"prompt_version": "3"},
        "the note": {"note": "the line cuts off the left ear"},
        "the attempt": {"attempt": 1},
    }
    for i, (label, change) in enumerate(variants.items(), start=2):
        answer = client.call_json(_request(**change))
        assert answer.cache_hit is False, label
        assert len(http.posts) == i, f"changing {label} didn't make a new call"
        # and each variant, asked again, is now a hit
        assert client.call_json(_request(**change)).cache_hit is True, label
        assert len(http.posts) == i


# --- the family rule (PIP-09) --------------------------------------------------------------


def test_f17_a_check_whose_images_came_from_the_check_models_family_is_refused_naming_both(
    tmp_path, monkeypatch
):
    from portraits.models.client import ModelRequestRefused, make_model_client

    ctx, http = _local_ctx(tmp_path, monkeypatch)
    s = ctx.settings
    families = s.value("models.families")
    edit_family = families[s.value("restore.edit_fallback.model")]
    check_model = s.value("models.local.model")
    assert families[check_model] == edit_family  # Qwen checks, Qwen-Image-Edit made the copy

    client = make_model_client(ctx)
    with pytest.raises(ModelRequestRefused) as caught:
        client.call_json(
            _request(step="draft_check", prompt_name="draftcheck.md", image_family=edit_family)
        )
    assert check_model in str(caught.value)
    assert edit_family in str(caught.value)
    assert http.calls == []

    # the alternate check model, of another family, may check it
    alternate = s.value("models.steps.draft_check.alternate")
    answer = client.call_json(
        _request(
            step="draft_check",
            prompt_name="draftcheck.md",
            image_family=edit_family,
            model=alternate,
        )
    )
    assert answer.model == alternate
    assert http.posts[0]["body"]["model"] == alternate


# --- model ids from settings ---------------------------------------------------------------


def test_f17_an_unknown_model_id_is_refused_before_any_call(tmp_path, monkeypatch):
    from portraits.models.client import ModelRequestRefused, make_model_client

    ctx, http = _local_ctx(tmp_path, monkeypatch)
    unknown = "no-such-vendor/no-such-model-f17"
    with pytest.raises(ModelRequestRefused) as caught:
        make_model_client(ctx).call_json(_request(model=unknown))
    assert unknown in str(caught.value)
    assert http.calls == []
    assert h.count(ctx.db, "worker_time") == 0


def test_f17_the_local_model_id_comes_from_settings(tmp_path, monkeypatch):
    from portraits.models.client import make_model_client

    ctx, http = _local_ctx(tmp_path, monkeypatch)
    answer = make_model_client(ctx).call_json(_request())
    assert http.posts[0]["body"]["model"] == ctx.settings.value("models.local.model")
    assert http.posts[0]["url"] == ctx.settings.value("models.local.endpoint").rstrip("/") + (
        "/chat/completions"
    )
    assert answer.model == ctx.settings.value("models.local.model")


# --- the time budget refuses local calls ---------------------------------------------------


def test_f17_past_the_runs_time_budget_local_calls_are_refused_with_time_budget_reached(
    tmp_path, monkeypatch
):
    from portraits.models.client import make_model_client
    from portraits.models.ledger import TimeBudgetReached, record_time

    ctx, http = _local_ctx(tmp_path, monkeypatch)
    h.add_teacher(ctx.db, TEACHER)
    run_id = h.add_run(ctx.db)
    limit_s = ctx.settings.value("worker_card.max_minutes_per_night") * 60
    record_time(
        ctx.db,
        run_id=run_id,
        teacher_id=TEACHER,
        step="enhance",
        backend="onnx",
        model="realesr-general-x4v3",
        seconds=limit_s - 100,
        at=h.T0,
    )
    record_time(
        ctx.db,
        run_id=run_id,
        teacher_id=TEACHER,
        step="precheck",
        backend="local",
        model=ctx.settings.value("models.local.model"),
        seconds=150,
        at=h.T0,
    )
    before = h.count(ctx.db, "worker_time")

    client = make_model_client(ctx)
    with pytest.raises(TimeBudgetReached):
        client.call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert http.calls == []
    assert h.count(ctx.db, "worker_time") == before

    # another run in the same night window shares the budget (ruling 2026-12-10, Neon 4.3)
    same_night = h.add_run(ctx.db)
    with pytest.raises(TimeBudgetReached):
        client.call_json(_request(teacher_id=TEACHER, run_id=same_night))
    assert http.calls == []

    # a run whose start falls in another night window has its own
    other_run = h.add_run(ctx.db, h.T0 + timedelta(days=1))
    client.call_json(_request(teacher_id=TEACHER, run_id=other_run))
    assert len(http.posts) == 1
