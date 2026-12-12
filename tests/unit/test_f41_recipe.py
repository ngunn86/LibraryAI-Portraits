"""F-41 builder's unit tests: the cut-out limits in the result, a large original's working
region, a drifted copy, and check_bw against a master of another size."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import cv2
import numpy as np

from portraits.config import SETTINGS
from portraits.imaging import recipe as recipe_module
from portraits.imaging.checks import check_master
from portraits.imaging.recipe import PortraitInput, render_portrait
from portraits.imaging.versions import check_bw

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f41" / "f41_helpers.py"


def _helpers():
    spec = importlib.util.spec_from_file_location("f41_helpers_unit", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _helpers()


def _input(tid: str, **extra) -> PortraitInput:
    e = H.example(tid)
    return PortraitInput(original=e["original"], face=e["face"], mask=e["mask"], **extra)


def _passes(result) -> None:
    imgs = result.images
    assert check_master(imgs["white-1000"]) == []
    assert check_master(imgs["white-500"], size=500) == []
    assert check_bw(imgs["bw-1000"], imgs["white-1000"]) == []
    assert check_bw(imgs["bw-500"], imgs["white-500"]) == []


def test_f41_unit_result_carries_the_cutout_limits_with_the_face_box():
    result = render_portrait(_input("ernest-holmes"), SETTINGS)
    assert result.limits.ok, result.limits
    assert result.limits.measures["face_box"] is not None
    assert result.limits.measures["face_box"] >= 0.9


def test_f41_unit_a_large_original_goes_through_the_working_region():
    e = H.example("ernest-holmes")
    k = 5.0  # over max_working_px on its long side
    h, w = e["original"].shape[:2]
    assert max(h, w) * k > SETTINGS.value("max_working_px")
    big = cv2.resize(e["original"], (round(w * k), round(h * k)), interpolation=cv2.INTER_CUBIC)
    mask = cv2.resize(e["mask"], (big.shape[1], big.shape[0]), interpolation=cv2.INTER_LINEAR)
    face = e["face"]
    face.box = [v * k for v in face.box]
    face.landmarks = face.landmarks * k

    result = render_portrait(PortraitInput(original=big, face=face, mask=mask), SETTINGS)

    _passes(result)
    plain = render_portrait(_input("ernest-holmes"), SETTINGS)
    ours = H.filled(H.alpha01(result.images["white-1000"]))
    assert H.overlap(ours, H.filled(H.alpha01(plain.images["white-1000"]))) >= 0.95


def test_f41_unit_a_drifted_copy_is_not_blended_and_says_so(monkeypatch):
    from portraits.imaging.align import EnhancedCopy, align_enhanced
    from portraits.imaging.descreen import descreen

    tid = "charles-fillmore"
    s = H.settings()
    c = H.copies().example_copies(tid, s)
    grey, _ = descreen(c["grey"].copy(), c["cell_px"], s)
    copy = EnhancedCopy(rgb=c["keyed"], alignment=align_enhanced(grey, c["keyed"], s))
    assert not copy.alignment.refused
    monkeypatch.setattr(recipe_module, "local_drift", lambda *a, **k: 5.0)

    result = render_portrait(_input(tid, enhanced=copy), SETTINGS)

    assert result.blended is False
    assert "drift" in result.blend_reason
    plain = render_portrait(_input(tid), SETTINGS)
    np.testing.assert_array_equal(result.images["white-1000"], plain.images["white-1000"])


def test_f41_unit_a_copy_aligned_to_another_grey_is_not_blended(monkeypatch):
    """Review fix: a copy aligned to a grey of another shape (another working region) is refused."""
    import dataclasses

    from portraits.imaging import blend
    from portraits.imaging.align import EnhancedCopy, align_enhanced
    from portraits.imaging.descreen import descreen

    tid = "charles-fillmore"
    s = H.settings()
    c = H.copies().example_copies(tid, s)
    grey, _ = descreen(c["grey"].copy(), c["cell_px"], s)
    good = align_enhanced(grey, c["keyed"], s)
    assert not good.refused
    h, w = good.grey_shape
    other = dataclasses.replace(good, grey_shape=(h + 40, w + 30))
    calls = []
    monkeypatch.setattr(blend, "blend_enhanced", lambda *a, **k: calls.append(a))

    result = render_portrait(
        _input(tid, enhanced=EnhancedCopy(rgb=c["keyed"], alignment=other)), SETTINGS
    )

    assert result.blended is False and calls == []
    assert "aligned to a grey of" in result.blend_reason
    _passes(result)


def test_f41_unit_check_bw_names_a_master_of_another_size():
    bw = np.zeros((500, 500, 4), np.uint8)
    master = np.zeros((1000, 1000, 4), np.uint8)
    problems = check_bw(bw, master)
    assert problems and any("size" in p for p in problems)
