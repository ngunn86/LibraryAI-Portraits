"""F-21 builder's unit tests: the family rule on the cloud route, an empty note, an unknown copy
model, and a grey original sent as RGB."""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from portraits.config import load_settings
from portraits.context import make_test_ctx
from portraits.models.draft_check import (
    CRITERIA,
    DRAFTCHECK_SCHEMA,
    DraftCheckOptions,
    _family_and_model,
    draft_check,
)
from portraits.models.stub import stub_model_client

ANSWER = {
    **{name: {"score": 4, "pass": True, "note": "fine"} for name in CRITERIA},
    "pass": True,
    "notes": "ok",
}


def _draft(size: int = 64) -> np.ndarray:
    a = np.zeros((size, size, 4), np.uint8)
    a[16:48, 16:48] = 255
    return a


def _grey_png() -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.full((40, 30), 120, np.uint8), "L").save(buf, "PNG")
    return buf.getvalue()


def test_f21_unit_cloud_route_keeps_the_step_model_for_a_qwen_copy():
    s = load_settings(overrides={"models.steps.draft_check.route": "cloud"})
    ctx = make_test_ctx(settings=s)
    edit = s.value("restore.edit_fallback.model")
    family, model = _family_and_model(ctx, edit)
    assert family == s.value("models.families")[edit]
    assert model is None  # the cloud check model is of another family


def test_f21_unit_an_empty_note_adds_no_criterion():
    stub = stub_model_client({"draft_check": [ANSWER]})
    ctx = make_test_ctx(models=stub)
    verdict = draft_check(ctx, _draft(), _grey_png(), DraftCheckOptions(note=""))
    (request,) = stub.requests
    assert request.note is None
    assert request.schema == DRAFTCHECK_SCHEMA
    assert set(verdict.criteria) == set(CRITERIA)


def test_f21_unit_an_unknown_copy_model_is_refused_before_any_call():
    stub = stub_model_client({"draft_check": [ANSWER]})
    ctx = make_test_ctx(models=stub)
    with pytest.raises(ValueError, match="unknown copy model"):
        draft_check(ctx, _draft(), _grey_png(), DraftCheckOptions(copy_model="no-such-model"))
    assert stub.requests == []


def test_f21_unit_a_grey_original_goes_out_as_an_rgb_png():
    stub = stub_model_client({"draft_check": [ANSWER]})
    ctx = make_test_ctx(models=stub)
    draft_check(ctx, _draft(), _grey_png(), DraftCheckOptions())
    first = Image.open(io.BytesIO(bytes(stub.requests[0].images[0])))
    assert first.format == "PNG" and first.mode == "RGB" and first.size == (30, 40)
