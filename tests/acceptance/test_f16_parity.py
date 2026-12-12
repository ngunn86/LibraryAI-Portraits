"""F-16 acceptance (Phase 3's gate): parity with the prototype (STY-07).

One test per card check (the local chain's is in `test_f16_local_chain.py`; the first check, the
whole suite and `ruff check src tests`, is run by the conductor):
- for each of the three examples, at the automatic crop and at the owner's framing, `white-1000`
  from the package's `render_portrait` matches the prototype's (`prototype/out/<teacher>.<framing>
  .png`) with figure overlap >= 0.98, mean alpha difference <= 0.02 and 110 +/- 1 dots across;
- the same for `bw-1000` and both 500 px copies (`prototype/out/versions/<teacher>/` at the
  automatic crop; `prototype/out/` holds no black-and-white or 500 px copy at the owner's framing,
  so there the reference is the prototype's own `make_master(warp=...)`, `bw_version` and `small`
  on the same inputs and frozen settings, and the test first checks that this code reproduces the
  stored `owner-framing.png`);
- the tests use a frozen copy of recipe 0.5.0's settings (`tests/fixtures/f16/recipe-0.5.0.json`),
  not the live settings;
- the landmarks are the fixtures' own (`tests/fixtures/f16/examples.json`, copied from
  `prototype/fixtures/`), given, not detected: every render runs with the detector blocked.
Plus the card's failure example: a version with 112 dots across fails the card.

How it's measured (`tests/fixtures/f16/f16_helpers.py`):
- figure overlap: IoU of the two figures, each the version's alpha > 0.3, closed 7 x 7, with
  everything reached from the border through transparency removed (`prototype/run_examples.py`'s
  `filled`);
- mean alpha difference: mean |alpha - alpha'| over the whole square, alpha in 0..1. A
  black-and-white version's alpha is its footprint and its dots are in the grey, so for it the
  mean difference of grey x alpha is held to the same 0.02 as well;
- dots across: the side times the screen's frequency (cycles per pixel), from the strongest FFT
  peak of the version's dot layer (alpha of a white version, grey x alpha of a black-and-white
  one) over the central region, refined to a fraction of a bin.

Shapes used (as F-41's locked tests fix them): `portraits.imaging.recipe.PortraitInput(original=,
face=, mask=, framing=)`, `render_portrait(inp, settings) -> PortraitImages` with `.images` keyed
`white-1000`, `white-500`, `bw-1000`, `bw-500` and `.crop`; F-12's `crop_transform(face,
settings)`; F-51's `Settings` and `recipe_hash`. Nothing is written; no network.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f16" / "f16_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f16_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


h = _load_helpers()

CASES = [(tid, framing) for tid in h.EXAMPLES for framing in h.FRAMINGS]


def _assert_parity(tid: str, framing: str, version: str) -> dict:
    ours = h.render(tid, framing).images[version]
    ref = h.reference(tid, framing, version)
    assert ours.shape == ref.shape, (tid, framing, version, ours.shape, ref.shape)
    m = h.measures(ours, ref, version)
    problems = h.parity_problems(m, version)
    assert not problems, f"{tid} {framing} {version}: {problems}; measures {json.dumps(m)}"
    return m


@pytest.mark.parametrize(("tid", "framing"), CASES)
def test_f16_white_1000_matches_the_prototypes_by_overlap_alpha_difference_and_dots_across(
    tid, framing
):
    _assert_parity(tid, framing, "white-1000")


@pytest.mark.parametrize(("tid", "framing"), CASES)
def test_f16_the_same_for_bw_1000_and_both_500_px_copies(tid, framing):
    if framing == "owner-framing":
        # the prototype's code, run here, is the reference only once it reproduces its own output
        stored = h.reference(tid, framing, "white-1000")
        made = h.prototype_owner_white(tid)
        assert h.mean_alpha_difference(made, stored) <= 1 / 255, tid
    for version in ("bw-1000", "white-500", "bw-500"):
        _assert_parity(tid, framing, version)


def test_f16_the_test_uses_a_frozen_copy_of_the_recipe_0_5_0_settings(monkeypatch):
    import portraits.config as config

    f = h.frozen()
    assert f["recipe_version"] == "0.5.0"
    # recipe 0.5.0's hash, written out here, so neither a new live recipe nor a new hash table
    # line changes what this gate compares against
    assert config.recipe_hash(f["recipe"]) == h.RECIPE_0_5_0_HASH
    assert dict(h.gate_settings().recipe) == f["recipe"]
    assert h.gate_settings().value("max_working_px") == f["max_working_px"]

    # a later recipe in the live settings doesn't reach the gate's settings
    later = config.SETTINGS.as_dict()
    later["recipe"] = {**later["recipe"], "dots_across": 127, "gamma": 2.2, "size_px": 1200}
    monkeypatch.setattr(config, "SETTINGS", config.Settings(later))
    gate = h.gate_settings()
    assert dict(gate.recipe) == f["recipe"]
    assert gate.recipe["dots_across"] == 110 and gate.recipe["size_px"] == 1000


@pytest.mark.parametrize(("tid", "framing"), CASES)
def test_f16_the_landmarks_are_the_fixtures_own_given_not_detected(tid, framing):
    from portraits.imaging.crop import crop_transform

    proto = json.loads((h.PROTOTYPE / "fixtures" / f"{tid}.json").read_text())
    g = h.given()[tid]
    np.testing.assert_allclose(g["box"], proto["face"]["box"])
    np.testing.assert_allclose(g["landmarks"], proto["face"]["kps"])
    np.testing.assert_allclose(g["target_warp_500"], proto["target_warp_500"])

    result = h.render(tid, framing)  # rendered inside no_detector()
    assert h.DETECTOR_CALLS == []
    e = h.example(tid)
    if framing == "auto-crop":
        expected = crop_transform(e["face"], h.gate_settings())
    else:
        expected = e["framing"]
    np.testing.assert_allclose(np.asarray(result.crop, np.float64), expected, atol=1e-4)

    # and the detector really is out of reach inside the block
    with h.no_detector(), pytest.raises(AssertionError):
        import portraits.imaging.face as face

        face.find_face(e["original"])
    assert h.DETECTOR_CALLS == ["find_face"]
    h.DETECTOR_CALLS.clear()


def test_f16_failure_example_a_version_with_112_dots_across_fails_the_card():
    from portraits.imaging.recipe import render_portrait

    tid = "ernest-holmes"
    with h.no_detector():
        inp = h.portrait_input(tid, "auto-crop")
        result = render_portrait(inp, h.gate_settings(dots_across=112))
    ours = result.images["white-1000"]
    m = h.measures(ours, h.reference(tid, "auto-crop", "white-1000"), "white-1000")
    assert abs(m["dots_across"] - 112) <= 0.5, m
    problems = h.parity_problems(m, "white-1000")
    assert any("dots across" in p for p in problems), (m, problems)
