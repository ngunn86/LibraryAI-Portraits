"""Batch B4a, regression tests for Gemini Neon's finding 4.5 (PIP-24, AC-07).

Neon 4.5: `ModelClient.call_json` sends every step's schema to OpenRouter with `"strict": true`,
and the cloud check models are Anthropic's. Anthropic's strict schemas refuse numeric bounds
(`minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `multipleOf`), string-length
bounds (`minLength`, `maxLength`) and array bounds beyond 0-1 (`maxItems`, `minItems` above 1)
with HTTP 400, and PRECHECK_SCHEMA, DRAFTCHECK_SCHEMA and COMPARE_SCHEMA all carry them. The
accepted fix: strip those keywords from a wire copy of the schema, and still validate each answer
locally against the full schema.

Shapes fixed here (the plainest form where the triage is silent):
- A **cloud** `call_json` sends, in `response_format.json_schema.schema`, a copy of
  `request.schema` with none of the keywords above (anywhere: in `properties`, `items`, `anyOf`),
  and everything else kept (`type`, `properties`, `items`, `enum`, `anyOf`, `required`,
  `additionalProperties`). `request.schema` itself is never changed.
- The answer is still validated against the **full** `request.schema`: an answer breaking a
  stripped bound is asked again once, and a second one raises `ModelAnswerInvalid`, as F-17 says.
- Local requests are not covered here (llama-server's grammar accepts the bounds; F-17's and
  F-18's locked tests compare the local wire schema with the full one).

The stand-in for OpenRouter in front of Anthropic is `b4a_helpers.strict_anthropic`.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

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
        "text": "Is this photograph usable? Answer in the schema.",
        "schema": h.SCHEMA,
        "images": [h.png(64, 48, seed=1)],
        "teacher_id": None,
        "run_id": None,
    }
    args.update(changes)
    return ModelRequest(**args)


def _cloud_ctx(tmp_path, monkeypatch, respond, *, overrides=None):
    ov = {"models.steps.precheck.route": "cloud"}
    ov.update(overrides or {})
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=True, overrides=ov)
    clock = h.FakeClock()
    http = h.RecordingHttp(respond, clock=clock, post_seconds=2.0)
    ctx = h.make_ctx(settings, env, http=http, clock=clock)
    h.add_teacher(ctx.db, TEACHER)
    return ctx, http


def _real_schemas():
    from portraits.models.draft_check import COMPARE_SCHEMA, DRAFTCHECK_SCHEMA
    from portraits.models.precheck import PRECHECK_SCHEMA

    return {
        "precheck": PRECHECK_SCHEMA,
        "draft_check": DRAFTCHECK_SCHEMA,
        "compare": COMPARE_SCHEMA,
    }


def test_b4a_a_cloud_check_with_a_bounded_schema_reaches_a_strict_anthropic_model(
    tmp_path, monkeypatch
):
    """Neon 4.5: the test schema's `minItems: 4` / `maxItems: 4` went on the wire, and a strict
    Anthropic model answers 400; the wire copy drops them, the call is answered first time."""
    from portraits.models.client import make_model_client

    ctx, http = _cloud_ctx(
        tmp_path,
        monkeypatch,
        B.strict_anthropic(lambda u, b, hd: h.openrouter_answer(h.GOOD)),
    )
    run_id = h.add_run(ctx.db)
    before = copy.deepcopy(h.SCHEMA)

    answer = make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))

    assert answer.parsed == h.GOOD
    (post,) = http.posts
    wire = B.wire_schema(post["body"])
    assert B.refused_in(wire) == []
    # the rest of the schema is kept
    assert wire["type"] == "object"
    assert wire["required"] == h.SCHEMA["required"]
    assert wire["additionalProperties"] is False
    assert wire["properties"]["verdict"]["enum"] == ["pass", "fail"]
    assert wire["properties"]["face_box"]["type"] == "array"
    assert wire["properties"]["face_box"]["items"] == {"type": "number"}
    assert h.SCHEMA == before  # the request's schema isn't changed


@pytest.mark.parametrize("name", ["precheck", "draft_check", "compare"])
def test_b4a_the_real_check_schemas_go_on_the_cloud_wire_without_refused_keywords(
    tmp_path, monkeypatch, name
):
    """Neon 4.5: PRECHECK_SCHEMA, DRAFTCHECK_SCHEMA and COMPARE_SCHEMA carry `minimum`, `maximum`
    and (pre-check) `minItems`/`maxItems`; their cloud wire copies carry none, and their
    structure (`required`, `enum`, `anyOf`, `additionalProperties`) is kept."""
    from portraits.models.client import ModelAnswerInvalid, make_model_client

    schema = _real_schemas()[name]
    assert B.refused_in(schema), "the real schema should carry bounds (the finding's premise)"
    before = json.loads(json.dumps(schema))

    # "{}" is valid JSON that no check schema accepts: two answers, then ModelAnswerInvalid
    ctx, http = _cloud_ctx(
        tmp_path, monkeypatch, B.strict_anthropic(lambda u, b, hd: h.openrouter_answer("{}"))
    )
    run_id = h.add_run(ctx.db)
    with pytest.raises(ModelAnswerInvalid):
        make_model_client(ctx).call_json(
            _request(schema=schema, teacher_id=TEACHER, run_id=run_id)
        )

    assert len(http.posts) == 2  # both answered (no 400), both invalid against the full schema
    for post in http.posts:
        wire = B.wire_schema(post["body"])
        assert B.refused_in(wire) == []
        assert wire["required"] == before["required"]
        assert set(wire["properties"]) == set(before["properties"])
        assert wire.get("additionalProperties") == before.get("additionalProperties")
    assert json.loads(json.dumps(schema)) == before  # the module's schema isn't changed


def test_b4a_an_answer_breaking_a_stripped_bound_is_still_refused_by_the_full_schema(
    tmp_path, monkeypatch
):
    """Neon 4.5: bounds left off the wire are still checked locally (`jsonschema` against the
    full `request.schema`): a 3-number face box, then a fraction above 1, are both invalid, and a
    second bad answer is `ModelAnswerInvalid` with nothing cached."""
    from portraits.models.client import ModelAnswerInvalid, make_model_client

    answers = iter(
        [
            {"verdict": "pass", "face_box": [0.31, 0.18, 0.42]},  # minItems 4
            {"verdict": "pass", "face_box": [0.31, 0.18, 0.42, 0.55, 0.6]},  # maxItems 4
        ]
    )
    ctx, http = _cloud_ctx(
        tmp_path,
        monkeypatch,
        B.strict_anthropic(lambda u, b, hd: h.openrouter_answer(next(answers))),
    )
    run_id = h.add_run(ctx.db)
    with pytest.raises(ModelAnswerInvalid):
        make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert len(http.posts) == 2
    assert h.count(ctx.db, "step_cache") == 0


def test_b4a_a_bad_answer_then_a_good_one_passes_the_full_schema(tmp_path, monkeypatch):
    """Neon 4.5: with the bounds off the wire, the full schema's check still asks again once;
    the good second answer is returned."""
    from portraits.models.client import make_model_client

    answers = iter([{"verdict": "pass", "face_box": [0.31, 0.18]}, h.GOOD])
    ctx, http = _cloud_ctx(
        tmp_path,
        monkeypatch,
        B.strict_anthropic(lambda u, b, hd: h.openrouter_answer(next(answers))),
    )
    run_id = h.add_run(ctx.db)
    answer = make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))
    assert answer.parsed == h.GOOD
    assert len(http.posts) == 2
