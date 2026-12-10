"""F-18 builder's unit tests: the model's own fail is kept, confirmations, unknown teachers."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _h():
    name = "f18_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, ROOT / "tests/fixtures/f18/f18_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_f18_a_model_fail_stays_a_fail_even_when_code_finds_nothing():
    from portraits.models.precheck import precheck

    h = _h()
    ctx, _ = h.stub_ctx([h.canned("pass", verdict="fail", reasons=["blurred"])])
    v = precheck(ctx, h.candidate(h.clean_preview()))
    assert v.verdict == "fail" and v.reasons == ["blurred"]


def test_f18_a_pass_with_the_face_turned_away_or_two_people_fails_with_code_reasons():
    from portraits.models.precheck import precheck

    h = _h()
    for change in ({"face_fully_visible": False}, {"one_person": False}):
        ctx, _ = h.stub_ctx([h.canned("pass", caption_names=None, **change)])
        v = precheck(ctx, h.candidate(h.clean_preview()))
        assert v.verdict == "fail" and v.reasons, change


def test_f18_a_caption_for_a_teacher_not_in_the_table_fails_and_a_null_one_passes():
    from portraits.models.precheck import precheck

    h = _h()
    ctx, _ = h.stub_ctx([h.canned("pass")])
    v = precheck(ctx, h.candidate(h.clean_preview(), teacher_id="nobody-known"))
    assert v.verdict == "fail" and any("Charles Fillmore" in r for r in v.reasons)

    ctx, _ = h.stub_ctx([h.canned("pass", caption_names=None)])
    v = precheck(ctx, h.candidate(h.clean_preview(), teacher_id="nobody-known"))
    assert v.verdict == "pass"
