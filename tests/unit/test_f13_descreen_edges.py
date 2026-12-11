"""F-13 builder's unit tests: descreen's edge cases, against the prototype read in place."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

from portraits.imaging.descreen import ScreenInfo, descreen, detect_screen

ROOT = Path(__file__).resolve().parents[2]


def _prototype():
    spec = importlib.util.spec_from_file_location(
        "_f13_unit_prototype", ROOT / "prototype" / "recipe.py"
    )
    mod = importlib.util.module_from_spec(spec)
    was = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = was
    return mod


PROTO = _prototype()


def _screened(h: int, w: int, freq: float = 0.21, angle: float = 30.0, seed: int = 0):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    g = 0.4 + 0.2 * xx / max(w, 1) + rng.normal(0, 0.01, (h, w))
    for k in range(2):
        t = np.radians(angle + 90 * k)
        g += 0.08 * np.cos(2 * np.pi * freq * (xx * np.cos(t) + yy * np.sin(t)))
    return np.clip(g, 0, 1).astype(np.float32)


@pytest.mark.parametrize("shape", [(17, 40), (31, 29), (64, 64), (101, 77), (150, 203)])
def test_f13_half_spectrum_median_finds_the_same_peaks_as_the_prototype(shape):
    grey = _screened(*shape, seed=shape[0])
    s = dict(PROTO.SETTINGS)
    assert detect_screen(grey, s) == PROTO.detect_screen(grey.copy(), s)


def test_f13_tiny_and_flat_images_find_no_screen_and_still_blur():
    s = dict(PROTO.SETTINGS)
    for grey in (np.full((8, 8), 0.5, np.float32), np.zeros((3, 5), np.float32)):
        assert detect_screen(grey, s) == []
        out, info = descreen(grey, 2.0, s)
        assert out.shape == grey.shape and out.dtype == np.float32
        assert info == ScreenInfo(screen_found=False, screen_peaks=[], edge_blur_sigma_px=0.6)


def test_f13_descreen_matches_the_prototype_and_takes_float64_without_changing_it():
    s = dict(PROTO.SETTINGS)
    grey = _screened(120, 96).astype(np.float64)
    before = grey.copy()
    out, info = descreen(grey, 3.0, s)
    ref, ref_info = PROTO.descreen(grey.astype(np.float32), 3.0, s)
    np.testing.assert_array_equal(grey, before)
    assert info.screen_found is ref_info["screen_found"] is True
    assert info.screen_peaks == ref_info["screen_peaks"]
    assert info.edge_blur_sigma_px == ref_info["edge_blur_sigma_px"]
    np.testing.assert_allclose(out, np.clip(ref, 0, 1), atol=1e-6)
