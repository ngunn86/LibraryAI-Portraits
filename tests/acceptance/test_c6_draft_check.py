"""Batch C6, regression tests for Gemini Neon's round 2 audit, the draft check's parts: R2-9
(draft-check part) and R2-15 (part 1). (PIP-09, PIP-22, TRI-08.)

- **R2-9, draft-check part:** `draft_check` sends the original to the model through
  `model_image(Picture(rgb=pic.rgb), ...)`, dropping its alpha, so whatever sits under a
  transparent PNG's clear pixels reaches the model. Accepted fix: the draft check passes the
  decoded picture WITH its alpha to `model_image` (C3 makes `model_image` composite it onto
  white). Shape fixed here: `portraits.models.draft_check` calls `model_image` by the name it
  imports (`from portraits.imaging.io import model_image`); the test wraps that name and checks
  the `Picture` the original goes in as: its `alpha` is the original's alpha, not None. (What
  `model_image` makes of the alpha is C3's, tested there.)
- **R2-15, part 1:** `compare_with_target` trusts the answer's `pass` alone. Accepted fix:
  `CompareScores.passed` is True only when the answer's `pass` is true AND its `score` is 4 or
  more (`draft_check.PASS_SCORE`), and `compare.md`'s text sent to the model states it ("pass
  means 4 or 5", as `draftcheck.md` does). `score`, `differences` and `notes` are returned as
  the model gave them.

Fixtures: F-21's helpers and canned answers, read-only (`tests/fixtures/f21/`); the original is
made in the test. No socket is opened and no model is called.
"""

from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]


def _helpers():
    name = "f21_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "tests" / "fixtures" / "f21" / "f21_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


H21 = _helpers()


def _stub_ctx(answers):
    from portraits.context import make_test_ctx
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"draft_check": answers})
    return make_test_ctx(models=stub), stub


# --- R2-9 (draft-check part): the original goes to model_image with its alpha ----------------

_W, _H = 70, 90  # a size none of the other pictures sent has


def _transparent_original() -> tuple[bytes, np.ndarray]:
    """An RGBA PNG whose left half is clear and holds bright magenta underneath; its right half
    is an opaque grey figure. Returns the PNG and its alpha."""
    rgba = np.zeros((_H, _W, 4), np.uint8)
    rgba[:, : _W // 2] = (255, 0, 255, 0)
    rgba[:, _W // 2 :] = (120, 120, 120, 255)
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")
    return buf.getvalue(), rgba[..., 3].copy()


def test_c6_the_draft_check_sends_the_original_with_its_alpha_to_model_image(monkeypatch):
    """Neon R2-9 (draft-check part): the original's decoded picture reaches model_image with its
    alpha channel, not as `Picture(rgb=pic.rgb)`."""
    import portraits.models.draft_check as dc
    from portraits.imaging.io import model_image as real_model_image

    seen = []

    def spy(picture, max_px):
        seen.append(picture)
        return real_model_image(picture, max_px)

    monkeypatch.setattr(dc, "model_image", spy)
    original, alpha = _transparent_original()
    ctx, stub = _stub_ctx([H21.canned("draft_pass")])

    dc.draft_check(ctx, H21.draft(), original, dc.DraftCheckOptions())

    assert len(stub.requests) == 1
    mine = [p for p in seen if tuple(np.asarray(p.rgb).shape[:2]) == (_H, _W)]
    assert len(mine) == 1, [np.asarray(p.rgb).shape for p in seen]
    pic = mine[0]
    assert pic.alpha is not None, "the original's alpha was dropped before model_image"
    np.testing.assert_array_equal(np.asarray(pic.alpha), alpha)


# --- R2-15 (part 1): compare_with_target needs a score of 4 or more ---------------------------


def test_c6_compare_with_target_fails_a_pass_with_a_score_under_4():
    """Neon R2-15 (part 1): {"pass": true, "score": 2} is not a pass; the score and the
    differences are kept as the model gave them."""
    from portraits.models.draft_check import compare_with_target

    answer = {"pass": True, "score": 2, "differences": ["wrong face"], "notes": "weak"}
    ctx, stub = _stub_ctx([answer])
    scores = compare_with_target(ctx, H21.draft("charles-fillmore", 500),
                                 H21.target("charles-fillmore"))
    assert len(stub.requests) == 1
    assert scores.passed is False
    assert scores.score == 2
    assert list(scores.differences) == ["wrong face"]
    assert scores.notes == "weak"


def test_c6_compare_with_target_passes_a_pass_with_a_score_of_4():
    """Neon R2-15 (part 1), the boundary: pass and a score of 4 is a pass; a score of 3 isn't."""
    from portraits.models.draft_check import compare_with_target

    four = {"pass": True, "score": 4, "differences": [], "notes": "close"}
    three = {"pass": True, "score": 3, "differences": ["dots finer"], "notes": "nearly"}
    ctx, _ = _stub_ctx([four, three])
    draft, target = H21.draft("charles-fillmore", 500), H21.target("charles-fillmore")
    assert compare_with_target(ctx, draft, target).passed is True
    assert compare_with_target(ctx, draft, target).passed is False


def test_c6_the_compare_prompt_says_pass_means_4_or_5():
    """Neon R2-15 (part 1): compare.md's text, as sent to the model, states the pass rule."""
    from portraits.models.draft_check import compare_with_target

    ctx, stub = _stub_ctx([H21.canned("compare_pass")])
    compare_with_target(ctx, H21.draft("charles-fillmore", 500), H21.target("charles-fillmore"))
    (request,) = stub.requests
    assert "pass means 4 or 5" in request.text
