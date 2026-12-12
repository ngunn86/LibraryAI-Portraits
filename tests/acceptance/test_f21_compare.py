"""F-21 acceptance tests, part 2: the "compare with target" mode (PIP-09's last point, PIP-22,
PIP-24; TRI-08's measures are F-29's).

The card's check: the compare mode returns a pass, a score and differences against the target.

Shapes these tests fix (the card names the function; where it's silent, the plainest choice):

`portraits.models.draft_check`:
- `compare_with_target(ctx, draft, target) -> CompareScores`. `draft` (the tool's portrait) and
  `target` (the owner's hand-made portrait) are H x W x 4 uint8 RGBA arrays.
- `CompareScores` (read by attribute): `passed` (bool: the answer's `pass` and a `score` of 4
  or more, ruling 2026-12-12, Neon R2-15), `score` (int),
  `differences` (list of str), `notes` (str) and `model` (str, the model that answered).
- `COMPARE_SCHEMA`: the JSON schema (a dict) of `compare.md`'s answer: an object with required
  `pass` (boolean), `score` (integer 1 to 5), `differences` (array of strings) and `notes`
  (string).

How it works (fixed here):
- One F-17 `ModelRequest` through `ctx.models.call_json`: `step="draft_check"` (the compare
  mode is the draft check's; `models.steps` has no step of its own for it),
  `prompt_name="compare.md"`, `prompt_version="2"` (the prompt's "compare v2", ruling
  2026-12-12),
  `schema=COMPARE_SCHEMA`, no note, and `text` holding the prompt's text below its `---` line
  (the "Send: ..." header is not sent).
- **The images, in this order** (as `compare.md` says): (1) the target, then (2) the draft, each
  laid over the settings' `check_page_rgb`, opaque, at its own size, as 8-bit PNGs at most
  1,600 px and under 5 MB.
- Model errors are not caught.
- The prompt `src/portraits/models/prompts/compare.md` is the package's own, "compare v2"
  (ruling 2026-12-12, Neon R2-15): it says "pass means 4 or 5". `prototype/prompts/compare.md`
  (v1) stays as history; the package prompt no longer follows it.

Fixtures: `tests/fixtures/f21/` (hand-made canned answers; the prototype's `white-500` versions
and the owner's targets, read in place).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import jsonschema
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
PROMPT = ROOT / "src" / "portraits" / "models" / "prompts" / "compare.md"


def _load_helpers():
    path = ROOT / "tests" / "fixtures" / "f21" / "f21_helpers.py"
    spec = importlib.util.spec_from_file_location("f21_helpers", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


H = _load_helpers()


def _stub_ctx(answers):
    from portraits.context import make_test_ctx
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"draft_check": answers})
    return make_test_ctx(models=stub), stub


@pytest.mark.parametrize("name", ["compare_pass", "compare_fail"])
def test_f21_the_compare_mode_returns_a_pass_a_score_and_differences_against_the_target(name):
    from portraits.models.draft_check import compare_with_target

    canned = H.canned(name)
    ctx, stub = _stub_ctx([canned])
    tid = "emilie-cady"
    scores = compare_with_target(ctx, H.draft(tid, 500), H.target(tid))

    assert scores.passed is canned["pass"]
    assert scores.score == canned["score"]
    assert list(scores.differences) == canned["differences"]
    assert scores.notes == canned["notes"]
    assert isinstance(scores.model, str) and scores.model
    assert len(stub.requests) == 1


def test_f21_the_compare_request_sends_the_target_then_the_draft_on_the_page_colour():
    from portraits.models.draft_check import COMPARE_SCHEMA, compare_with_target

    tid = "charles-fillmore"
    draft, target = H.draft(tid, 500), H.target(tid)
    ctx, stub = _stub_ctx([H.canned("compare_pass")])
    compare_with_target(ctx, draft, target)

    (request,) = stub.requests
    assert request.step == "draft_check"
    assert request.prompt_name == "compare.md"
    assert request.prompt_version == "2"
    assert request.schema == COMPARE_SCHEMA
    assert request.note is None
    body = PROMPT.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip()
    assert body in request.text
    assert "Send:" not in request.text

    first, second = request.images  # exactly two
    for png in (first, second):
        width, height, depth, _ = H.ihdr(bytes(png))
        assert depth == 8
        assert max(width, height) <= 1600
        assert len(png) < H.MAX_BYTES
    np.testing.assert_allclose(H.sent_rgb(first), H.on_page(target), atol=2)
    np.testing.assert_allclose(H.sent_rgb(second), H.on_page(draft), atol=2)


def test_f21_the_compare_schema_takes_the_prompts_answer_and_refuses_a_malformed_one():
    from portraits.models.draft_check import COMPARE_SCHEMA

    jsonschema.validate(H.canned("compare_pass"), COMPARE_SCHEMA)
    jsonschema.validate(H.canned("compare_fail"), COMPARE_SCHEMA)
    good = H.canned("compare_pass")
    bad = [
        {k: v for k, v in good.items() if k != "differences"},
        {**good, "score": 9},
        {**good, "differences": "dots finer"},
        {**good, "pass": "yes"},
    ]
    for answer in bad:
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(answer, COMPARE_SCHEMA)


def test_f21_the_compare_prompt_file_is_the_packages_v2_and_says_pass_means_4_or_5():
    """Ruling 2026-12-12 (Neon R2-15): the package's own compare prompt, version 2."""
    text = PROMPT.read_text(encoding="utf-8")
    heading = text.splitlines()[0]
    assert "compare v2" in heading, heading
    body = text.split("\n---\n", 1)[1]
    assert "pass means 4 or 5" in body
