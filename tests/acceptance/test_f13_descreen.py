"""F-13's acceptance tests: descreen and edge-preserving blur (PIP-05, on PIP-23's working region).

What they cover, one test per card check, plus the card's failure example:
- the owner's Fillmore and Cady originals are found screened and Holmes isn't, with exactly the
  prototype's peaks (`prototype/parity/results.json`, `detect_screen`);
- `descreen` on each original, at results.json's `cell_px_in_original`, gives its `info`, mean
  change and output mean within the `descreen_full` tolerances;
- a synthetic screen's peaks drop by at least the factor the prototype's own code achieves on it;
- a clean image gets only the mild blur, changing no more than the prototype's output does; a
  one-direction line pattern is not a screen (PIP-05: at least two directions);
- a 4,000 x 5,000 synthetic screened original, cut to its working region (F-12), finishes in under
  60 seconds with peak memory under 1.5 GB, measured in a child process.

Shapes these tests fix (the card names the functions; where it is silent, the plainest choice):

`src/portraits/imaging/descreen.py`
- `detect_screen(grey, settings) -> list[tuple[float, float]]`
  - `grey`: H x W float32, tones 0..1 (the original's grey, or its working region's);
  - returns the screen's peak frequencies `(fy, fx)` in cycles per pixel (fy over the rows, fx over
    the columns), one of each symmetric pair (fy >= 0), or `[]` when no screen is found. The
    tests compare the peaks as a set (sorted), within 1e-5 of results.json's, so their order is
    the builder's (the prototype's is strongest first).
- `descreen(grey, cell_px, settings) -> tuple[ndarray, ScreenInfo]`
  - `cell_px`: one output dot cell in `grey`'s own pixels (results.json's `cell_px_in_original`);
  - the array: H x W float32, 0..1, the descreened and blurred grey; `grey` itself is not
    changed;
  - `ScreenInfo` (defined in `descreen.py`; a dataclass or similar, read by attribute):
    `screen_found` (bool), `screen_peaks` (a sequence of `(fy, fx)` pairs, the peaks notched; the
    prototype rounds them to 4 decimals, either form passes) and `edge_blur_sigma_px` (float, the
    bilateral blur's spatial sigma in pixels: `descreen_blur_cells` or `edge_blur_cells` times
    `cell_px`, at least 0.5; the prototype rounds it to 2 decimals, either form passes).
- `settings`: a Mapping of the recipe's snake_case names (F-51's recipe block), read with
  `settings[...]`: `screen_peak_log`, `screen_min_cyc_px`, `screen_min_peaks`, `notch_sigma_bins`,
  `descreen_blur_cells`, `edge_blur_cells`, `edge_blur_color`. As in F-14's tests, the tests pass a
  plain dict of recipe 0.5.0's values, read from `prototype/recipe.py` in place, and a changed
  value must change the result (no module-level copy of the settings).

The large-original test also uses F-12's `portraits.imaging.crop.working_region(image, transform,
max_working_px) -> Region` (`image`, `offset`, `scale`) as F-12's locked tests fix it, with
`max_working_px` = 2,000 (PIP-23), and the cell size in the region's pixels:
`(size_px / dots_across) / frame_scale * region.scale`.

The prototype and its parity files are read in place, never copied or changed. All other data is
synthetic, made in the tests. No network, no keys, nothing written outside pytest's `tmp_path`.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "f13"
RESULTS = json.loads((ROOT / "prototype" / "parity" / "results.json").read_text())


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f13_helpers", FIXTURES / "f13_helpers.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()
NAMES = list(H.NAMES)
SCREENED = {"charles-fillmore": True, "emilie-cady": True, "ernest-holmes": False}

# The synthetic screen: a two-direction lattice, off the FFT's bins, on a non-square picture.
SYN_H, SYN_W = 360, 280
SYN_FREQ, SYN_ANGLE, SYN_AMP, SYN_CELL = 0.19, 37.0, 0.08, 2.0

LIMIT_SECONDS = 60.0
LIMIT_BYTES = int(1.5 * 1024**3)


def _descreen_module():
    from portraits.imaging import descreen

    return descreen


def _peaks(peaks) -> np.ndarray:
    a = np.asarray([[float(fy), float(fx)] for fy, fx in peaks], dtype=np.float64).reshape(-1, 2)
    return a[np.lexsort((a[:, 1], a[:, 0]))] if len(a) else a


def _synthetic_screen() -> np.ndarray:
    base = H.smooth_base(SYN_H, SYN_W)
    scr = base + SYN_AMP * H.lattice(SYN_H, SYN_W, SYN_FREQ, SYN_ANGLE)
    return np.clip(scr, 0, 1).astype(np.float32)


def _synthetic_clean() -> np.ndarray:
    rng = np.random.default_rng(13)
    noise = rng.normal(0, 0.02, (SYN_H, SYN_W)).astype(np.float32)
    return np.clip(H.smooth_base(SYN_H, SYN_W) + noise, 0, 1).astype(np.float32)


def _check_output(out, grey) -> np.ndarray:
    out = np.asarray(out)
    assert out.shape == grey.shape
    assert out.dtype == np.float32
    assert np.isfinite(out).all()
    assert out.min() >= -1e-6 and out.max() <= 1 + 1e-6
    return out.astype(np.float64)


# --- check 1: Fillmore and Cady screened, Holmes not, with exactly the prototype's peaks -----


@pytest.mark.parametrize("name", NAMES)
def test_f13_fillmore_and_cady_are_screened_holmes_isnt_with_exactly_the_prototypes_peaks(name):
    ds = _descreen_module()
    ref = RESULTS["detect_screen"][name]
    assert ref["screen_found"] is SCREENED[name]  # the reference itself, as the card says

    peaks = ds.detect_screen(H.original_grey(name), H.recipe_settings())

    assert isinstance(peaks, list)
    assert bool(peaks) is SCREENED[name]
    got, want = _peaks(peaks), _peaks(ref["peaks"])
    assert got.shape == want.shape, (got, want)
    np.testing.assert_allclose(got, want, atol=1e-5)
    assert all(fy >= 0 for fy, _ in got)  # one of each symmetric pair


# --- check 2: descreen on each original matches descreen_full -------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_f13_descreen_on_each_original_gives_its_info_mean_change_and_output_mean(name):
    ds = _descreen_module()
    ref = RESULTS["descreen_full"][name]
    tol = ref["tolerance"]
    grey = H.original_grey(name)
    before = grey.copy()

    out, info = ds.descreen(grey, ref["cell_px_in_original"], H.recipe_settings())

    np.testing.assert_array_equal(grey, before)  # the input is not changed
    out = _check_output(out, grey)
    assert bool(info.screen_found) is ref["info"]["screen_found"]
    np.testing.assert_allclose(_peaks(info.screen_peaks), _peaks(ref["info"]["screen_peaks"]),
                               atol=1e-4)
    assert float(info.edge_blur_sigma_px) == pytest.approx(ref["info"]["edge_blur_sigma_px"],
                                                           abs=0.01)
    mean_change = float(np.abs(out - grey).mean())
    assert mean_change == pytest.approx(ref["mean_abs_change"], abs=tol["mean_abs_change"])
    assert float(out.mean()) == pytest.approx(ref["out_mean"], abs=tol["out_mean"])


# --- check 3: a synthetic screen's peaks drop by at least the prototype's factor ------------


def test_f13_a_synthetic_screen_has_its_peaks_reduced_by_at_least_the_prototypes_factor():
    ds = _descreen_module()
    s = H.recipe_settings()
    scr = _synthetic_screen()
    before = H.screen_amplitude(scr, SYN_FREQ, SYN_ANGLE)

    ref_out, ref_info = H.prototype().descreen(scr.copy(), SYN_CELL, dict(s))
    ref_factor = before / H.screen_amplitude(ref_out, SYN_FREQ, SYN_ANGLE)
    assert ref_info["screen_found"] and ref_factor > 20  # the fixture is a real screen

    assert ds.detect_screen(scr, s), "the synthetic screen must be detected"
    out, info = ds.descreen(scr, SYN_CELL, s)
    out = _check_output(out, scr)
    assert bool(info.screen_found) is True
    assert float(info.edge_blur_sigma_px) == pytest.approx(s["descreen_blur_cells"] * SYN_CELL,
                                                           abs=0.01)
    factor = before / H.screen_amplitude(out, SYN_FREQ, SYN_ANGLE)
    assert factor >= 0.9 * ref_factor, (factor, ref_factor)


# --- check 4: a clean image gets only the mild blur -----------------------------------------


def test_f13_a_clean_image_gets_only_the_mild_blur_changing_no_more_than_the_prototypes_output():
    ds = _descreen_module()
    s = H.recipe_settings()
    clean = _synthetic_clean()
    cell = 2.5

    ref_out, ref_info = H.prototype().descreen(clean.copy(), cell, dict(s))
    assert ref_info["screen_found"] is False
    ref_diff = np.abs(ref_out.astype(np.float64) - clean)

    assert ds.detect_screen(clean, s) == []
    out, info = ds.descreen(clean, cell, s)
    out = _check_output(out, clean)
    assert bool(info.screen_found) is False
    assert len(list(info.screen_peaks)) == 0
    assert float(info.edge_blur_sigma_px) == pytest.approx(s["edge_blur_cells"] * cell, abs=0.01)
    diff = np.abs(out - clean)
    assert diff.mean() <= ref_diff.mean() * 1.02 + 1e-5, (diff.mean(), ref_diff.mean())
    assert diff.max() <= ref_diff.max() + 1e-3, (diff.max(), ref_diff.max())


def test_f13_a_one_direction_line_pattern_is_not_a_screen():
    """PIP-05: a screen needs peaks in at least two directions; one set of lines is content."""
    ds = _descreen_module()
    s = H.recipe_settings()
    base = H.smooth_base(SYN_H, SYN_W)
    lines = np.clip(base + SYN_AMP * H.lattice(SYN_H, SYN_W, SYN_FREQ, SYN_ANGLE, directions=1),
                    0, 1).astype(np.float32)

    assert ds.detect_screen(lines, s) == []
    out, info = ds.descreen(lines, SYN_CELL, s)
    _check_output(out, lines)
    assert bool(info.screen_found) is False
    assert float(info.edge_blur_sigma_px) == pytest.approx(s["edge_blur_cells"] * SYN_CELL,
                                                           abs=0.01)


def test_f13_the_settings_passed_are_the_ones_used():
    """Settings are a Mapping read on each call: changing a value changes the result."""
    ds = _descreen_module()
    scr = _synthetic_screen()
    # the synthetic lattice has two directions, so asking for three finds no screen
    assert ds.detect_screen(scr, H.recipe_settings())
    assert ds.detect_screen(scr, H.recipe_settings(screen_min_peaks=3)) == []

    clean = _synthetic_clean()
    _, info = ds.descreen(clean, 4.0, H.recipe_settings(edge_blur_cells=0.5))
    assert float(info.edge_blur_sigma_px) == pytest.approx(2.0, abs=0.01)
    # the blur never goes below half a pixel
    _, tiny = ds.descreen(clean, 0.1, H.recipe_settings())
    assert float(tiny.edge_blur_sigma_px) == pytest.approx(0.5, abs=0.01)


# --- check 5: a 4,000 x 5,000 original, cut to its working region, within time and memory ----


def test_f13_a_4000x5000_screened_original_in_its_working_region_finishes_in_60_s_under_1_5_gb(
    tmp_path,
):
    settings = H.recipe_settings(max_working_px=2000)
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, str(FIXTURES / "large_child.py")],
        input=json.dumps(settings),
        capture_output=True,
        text=True,
        timeout=300,
        cwd=tmp_path,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr[-4000:]
    r = json.loads(proc.stdout.strip().splitlines()[-1])

    assert max(r["region_shape"][:2]) <= 2000  # processed as a working region, not whole
    assert r["out_shape"] == r["region_shape"][:2]
    assert r["out_finite"] is True
    assert r["screen_found"] is True and r["n_peaks"] >= 2
    assert r["edge_blur_sigma_px"] == pytest.approx(
        settings["descreen_blur_cells"] * r["cell_px"], abs=0.01
    )
    assert r["elapsed_s"] < LIMIT_SECONDS, r
    assert r["max_rss_bytes"] < LIMIT_BYTES, r
