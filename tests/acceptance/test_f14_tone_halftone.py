"""F-14's acceptance tests: tone and halftone (STY-01, PIP-06).

What they cover: the cropped tones become white-dot coverage (levels from the face's own tones, a
gamma, a light unsharp mask), and the coverage is screened as round white dots on a 45 degree grid,
supersampled, straight onto transparency. One test per card check, plus parity with the prototype's
own code on the same synthetic inputs.

Shapes these tests fix (the card names the functions; where it is silent, the plainest choice):

- ``portraits.imaging.tone.tone_to_coverage(grey, mask, face_box, pitch, settings)``
  ``-> numpy.ndarray``
  - ``grey``: float32, H x W, tones 0..1 (the cropped frame);
  - ``mask``: float32, H x W, the figure (``> 0.5`` is the figure);
  - ``face_box``: ``[x0, y0, x1, y1]`` in the frame's pixels (floats allowed);
  - ``pitch``: the dot-cell pitch in frame pixels (``size_px / dots_across``);
  - returns the coverage only (not the prototype's ``(coverage, levels)`` tuple), float, H x W,
    in 0..1, equal to the prototype's ``tone_to_coverage(...)[0]`` within 1e-4.
- ``portraits.imaging.halftone.threshold_map(n, supersample, pitch, angle_deg)``
  ``-> numpy.ndarray``
  - float32, ``(n * supersample, n * supersample)``, values 0..1, as the prototype's
    ``_threshold_map``;
  - memoised on its four arguments ("built once per recipe and kept"): each map actually computed
    adds 1 to ``halftone_stats()["threshold_map_builds"]``; a repeat call with the same arguments
    adds nothing.
- ``portraits.imaging.halftone.halftone(coverage, settings) -> numpy.ndarray``
  - ``coverage``: float32, N x N, 0..1; returns the dots' alpha, float, N x N, 0..1 (not yet
    clipped to the figure);
  - uses ``settings["dots_across"]``, ``settings["supersample"]`` and
    ``settings["grid_angle_deg"]``, with ``pitch = N / dots_across`` (the tests keep
    ``settings["size_px"] == N``, so ``size_px / dots_across`` gives the same pitch);
  - gets its map through ``threshold_map(N, supersample, pitch, grid_angle_deg)``, then screens as
    the prototype's ``make_master`` does: coverage resized to ``N * ss`` (linear), ``> map``, then
    reduced to N by area averaging.
- ``portraits.imaging.halftone.halftone_stats() -> dict`` with the int ``threshold_map_builds``.
- ``settings``: a Mapping of the recipe's snake_case names (F-51's recipe block). The tests pass a
  plain ``dict`` of recipe 0.5.0's values, read from ``prototype/recipe.py`` in place.

The prototype is read in place (``prototype/recipe.py`` loaded by file path under a private name,
``prototype/parity/synthetic/threshold_map.*``), never copied or changed. All data is synthetic,
made in the tests; nothing touches the network or the disk outside pytest's ``tmp_path``.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
PROTOTYPE = ROOT / "prototype" / "recipe.py"
PARITY = ROOT / "prototype" / "parity" / "synthetic"


# --- helpers ------------------------------------------------------------------------------


def _prototype():
    """The prototype's recipe module, loaded from its file without touching sys.path."""
    spec = importlib.util.spec_from_file_location("_f14_prototype_recipe", PROTOTYPE)
    mod = importlib.util.module_from_spec(spec)
    was = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # leave prototype/ exactly as it is: no __pycache__
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = was
    return mod


def _settings(**changes) -> dict:
    s = dict(_prototype().SETTINGS)
    s.update(changes)
    return s


def _tone():
    from portraits.imaging import tone

    return tone


def _halftone():
    from portraits.imaging import halftone

    return halftone


def _reference_dots(coverage: np.ndarray, s: dict) -> np.ndarray:
    """The prototype's screening step (make_master), on the given coverage."""
    p = _prototype()
    n, ss = coverage.shape[0], s["supersample"]
    thr = p._threshold_map(n, ss, n / s["dots_across"], s["grid_angle_deg"])
    cov = coverage.astype(np.float32)
    cov_ss = cv2.resize(cov, (n * ss, n * ss), interpolation=cv2.INTER_LINEAR)
    return cv2.resize((cov_ss > thr).astype(np.float32), (n, n), interpolation=cv2.INTER_AREA)


def _assert_dots_match(dots: np.ndarray, ref: np.ndarray, ss: int) -> None:
    assert dots.shape == ref.shape
    diff = np.abs(np.asarray(dots, np.float64) - ref)
    # the same calls give the same dots; allow a rare sub-pixel flip for other library versions
    assert (diff > 1e-6).mean() <= 0.001
    assert diff.max() <= 2.0 / (ss * ss) + 1e-6


def _face_frame(n: int = 1000):
    """A synthetic cropped frame: a figure, a face box with a ramp of tones, a dark patch."""
    grey = np.full((n, n), 0.5, np.float32)
    mask = np.zeros((n, n), np.float32)
    mask[200:, 250:750] = 1.0  # head and shoulders, running off the bottom
    box = [350.0, 300.0, 650.0, 700.0]
    ramp = np.linspace(0.25, 0.75, 400, dtype=np.float32)
    grey[300:700, 350:650] = ramp[:, None]  # brightest face tone at the bottom of the box
    grey[780:880, 280:380] = 0.05  # a deep shadow on the shoulder, inside the figure
    return grey, mask, box


# --- check 1: pitch, angle and dot area on a synthetic gradient ---------------------------


def test_f14_on_a_synthetic_gradient_frequency_analysis_finds_the_pitch_along_a_45_degree_grid():
    tone, ht = _tone(), _halftone()
    n = 1000
    s = _settings(size_px=n)
    pitch = n / s["dots_across"]
    grey = np.tile(np.linspace(0.0, 1.0, n, dtype=np.float32), (n, 1))
    mask = np.ones((n, n), np.float32)
    cov = tone.tone_to_coverage(grey, mask, [0.0, 0.0, float(n), float(n)], pitch, s)
    dots = np.asarray(ht.halftone(np.asarray(cov, np.float32), s), np.float64)
    assert dots.shape == (n, n)
    assert dots.min() >= 0.0 and dots.max() <= 1.0

    win = np.outer(np.hanning(n), np.hanning(n))
    spec = np.abs(np.fft.fftshift(np.fft.fft2((dots - dots.mean()) * win)))
    f = np.fft.fftshift(np.fft.fftfreq(n))
    fy, fx = np.meshgrid(f, f, indexing="ij")
    r = np.hypot(fx, fy)
    ang = np.degrees(np.arctan2(fy, fx)) % 180.0
    spec[r < 0.05] = 0.0  # the gradient itself, not the screen

    i = np.unravel_index(np.argmax(spec), spec.shape)
    expected = s["dots_across"] / n  # cycles per pixel: a pitch of 1000/110 px
    assert abs(r[i] - expected) <= 0.03 * expected, (r[i], expected)
    assert abs(ang[i] % 90.0 - 45.0) <= 2.0, ang[i]

    # the grid's other direction, at right angles, carries the same pitch
    perp = (ang[i] + 90.0) % 180.0
    other = spec.copy()
    other[np.abs(((ang - perp) + 90.0) % 180.0 - 90.0) > 5.0] = 0.0
    j = np.unravel_index(np.argmax(other), other.shape)
    assert abs(r[j] - expected) <= 0.03 * expected, (r[j], expected)
    assert other[j] >= 0.5 * spec[i]


def test_f14_dot_area_grows_with_brightness_and_matches_coverage():
    tone, ht = _tone(), _halftone()
    n = 1000
    s = _settings(size_px=n)
    pitch = n / s["dots_across"]
    grey = np.tile(np.linspace(0.0, 1.0, n, dtype=np.float32), (n, 1))
    mask = np.ones((n, n), np.float32)
    cov = np.asarray(
        tone.tone_to_coverage(grey, mask, [0.0, 0.0, float(n), float(n)], pitch, s), np.float32
    )
    dots = np.asarray(ht.halftone(cov, s), np.float64)

    bands = np.array([dots[:, k : k + 50].mean() for k in range(0, n, 50)])
    want = np.array([cov[:, k : k + 50].mean() for k in range(0, n, 50)])
    assert np.all(np.diff(bands) > 0), bands  # brighter tone, bigger dots
    assert bands[0] < 0.05 and bands[-1] > 0.9, bands
    np.testing.assert_allclose(bands, want, atol=0.03)  # dot area follows coverage

    # round dots, one per cell: at a light coverage they stand apart, about (side / pitch)^2 of them
    flat = np.asarray(ht.halftone(np.full((n, n), 0.2, np.float32), s), np.float64)
    count, _, _, cent = cv2.connectedComponentsWithStats((flat > 0.5).astype(np.uint8), 8)
    cx, cy = cent[1:, 0], cent[1:, 1]
    inside = np.sum((cx >= 100) & (cx < 900) & (cy >= 100) & (cy < 900))
    expected = (800 / pitch) ** 2
    assert abs(inside - expected) <= 0.03 * expected, (inside, expected)


def test_f14_halftone_matches_the_prototypes_screening():
    ht = _halftone()
    n = 400
    s = _settings(size_px=n, dots_across=44)
    yy, xx = np.mgrid[:n, :n].astype(np.float32)
    cov = np.clip(0.5 + 0.45 * np.sin(xx / 37.0) * np.cos(yy / 23.0), 0, 1).astype(np.float32)
    dots = np.asarray(ht.halftone(cov, s), np.float64)
    _assert_dots_match(dots, _reference_dots(cov, s), s["supersample"])


# --- check 2: dark tones transparent, the brightest face tone near full coverage ----------


def test_f14_dark_tones_are_fully_transparent_and_the_brightest_face_tone_is_near_full_coverage():
    tone, ht = _tone(), _halftone()
    n = 1000
    s = _settings(size_px=n)
    pitch = n / s["dots_across"]
    grey, mask, box = _face_frame(n)
    cov = np.asarray(tone.tone_to_coverage(grey, mask, box, pitch, s), np.float32)
    assert cov.shape == (n, n)
    assert cov.min() >= 0.0 and cov.max() <= 1.0

    dots = np.asarray(ht.halftone(cov, s), np.float64)
    shadow = (slice(795, 865), slice(295, 365))  # the dark patch, away from its edges
    assert np.all(cov[shadow] == 0.0)
    assert np.all(dots[shadow] == 0.0)  # fully transparent: the page shows through

    # the face's brightest tone: its tones at or above their own 98th percentile, inside the box
    face = grey[300:700, 350:650]
    bright = np.zeros_like(mask, dtype=bool)
    bright[300:700, 400:600] = grey[300:700, 400:600] >= np.percentile(face, 98)
    assert bright.sum() >= 1000
    assert cov[bright].mean() >= 0.9, cov[bright].mean()
    assert dots[bright].mean() >= 0.88, dots[bright].mean()


def test_f14_tone_to_coverage_matches_the_prototype_levels_gamma_and_unsharp_mask():
    tone = _tone()
    n = 1000
    s = _settings(size_px=n)
    pitch = n / s["dots_across"]
    grey, mask, box = _face_frame(n)
    rng = np.random.default_rng(14)
    grey = np.clip(grey + rng.normal(0, 0.02, grey.shape), 0, 1).astype(np.float32)
    cov = np.asarray(tone.tone_to_coverage(grey, mask, box, pitch, s), np.float64)
    ref, _levels = _prototype().tone_to_coverage(grey, mask, box, pitch, s)
    np.testing.assert_allclose(cov, ref, atol=1e-4)


def test_f14_levels_come_from_the_face_not_the_background():
    tone = _tone()
    n = 1000
    s = _settings(size_px=n)
    pitch = n / s["dots_across"]
    grey, mask, box = _face_frame(n)
    cov = np.asarray(tone.tone_to_coverage(grey, mask, box, pitch, s), np.float64)

    # a much brighter surround (outside the figure) leaves the face's coverage as it was
    lit = grey.copy()
    lit[mask <= 0.5] = 0.98
    cov_lit = np.asarray(tone.tone_to_coverage(lit, mask, box, pitch, s), np.float64)
    inner = (slice(350, 650), slice(400, 600))
    np.testing.assert_allclose(cov_lit[inner], cov[inner], atol=1e-4)

    # the same photograph printed lighter (every tone + 0.1) gives the same coverage
    shifted = (grey + 0.1).astype(np.float32)
    cov_shift = np.asarray(tone.tone_to_coverage(shifted, mask, box, pitch, s), np.float64)
    np.testing.assert_allclose(cov_shift, cov, atol=1e-3)


# --- check 3: the threshold map against the prototype's reference -------------------------


def test_f14_threshold_map_matches_the_prototype_reference_within_its_tolerance():
    ht = _halftone()
    meta = json.loads((PARITY / "threshold_map.json").read_text())
    shape = tuple(meta["shape"])
    ref = np.fromfile(PARITY / "threshold_map.f32", dtype="<f4").reshape(shape)

    got = ht.threshold_map(64, 2, 64 / 11, 45)
    assert isinstance(got, np.ndarray)
    assert got.dtype == np.float32
    assert got.shape == shape == (128, 128)
    assert got.min() >= 0.0 and got.max() <= 1.0

    diff = np.abs(got.astype(np.float64) - ref.astype(np.float64))
    tol = meta["tolerance"]
    # within max_abs everywhere, or off by one rank in no more than the allowed share
    assert (diff > tol["max_abs"]).mean() <= tol["or_share_off_by_one_rank"], diff.max()


def test_f14_a_threshold_map_outside_the_tolerance_is_told_apart():
    # the failure example: a map for another angle or pitch does not pass the reference's tolerance
    ht = _halftone()
    meta = json.loads((PARITY / "threshold_map.json").read_text())
    ref = np.fromfile(PARITY / "threshold_map.f32", dtype="<f4").reshape(tuple(meta["shape"]))
    tol = meta["tolerance"]
    for wrong in (ht.threshold_map(64, 2, 64 / 11, 0), ht.threshold_map(64, 2, 64 / 10, 45)):
        diff = np.abs(np.asarray(wrong, np.float64) - ref)
        assert (diff > tol["max_abs"]).mean() > tol["or_share_off_by_one_rank"]


# --- check 4: the map is built once per recipe and reused ---------------------------------


def test_f14_the_map_is_built_once_per_recipe_and_a_second_portrait_reuses_it():
    ht = _halftone()
    n = 240
    # a recipe no other test uses, so the count starts from a map not yet built
    s = _settings(size_px=n, dots_across=37)
    yy, xx = np.mgrid[:n, :n].astype(np.float32)
    first = np.clip(xx / n, 0, 1).astype(np.float32)
    second = np.clip(0.5 + 0.4 * np.sin(yy / 19.0), 0, 1).astype(np.float32)

    before = ht.halftone_stats()["threshold_map_builds"]
    assert isinstance(before, int)
    dots1 = np.asarray(ht.halftone(first, s), np.float64)
    assert ht.halftone_stats()["threshold_map_builds"] == before + 1

    dots2 = np.asarray(ht.halftone(second, s), np.float64)
    # the second portrait reuses it
    assert ht.halftone_stats()["threshold_map_builds"] == before + 1

    again = ht.threshold_map(n, s["supersample"], n / s["dots_across"], s["grid_angle_deg"])
    assert ht.halftone_stats()["threshold_map_builds"] == before + 1
    assert again.shape == (n * s["supersample"], n * s["supersample"])

    # reusing the map changes nothing in the result: each portrait is screened by its own coverage
    _assert_dots_match(dots1, _reference_dots(first, s), s["supersample"])
    _assert_dots_match(dots2, _reference_dots(second, s), s["supersample"])


def test_f14_a_different_recipe_builds_its_own_map():
    ht = _halftone()
    n = 180
    s = _settings(size_px=n, dots_across=29)
    before = ht.halftone_stats()["threshold_map_builds"]
    ht.halftone(np.full((n, n), 0.4, np.float32), s)
    assert ht.halftone_stats()["threshold_map_builds"] == before + 1
    s2 = dict(s, dots_across=31)
    ht.halftone(np.full((n, n), 0.4, np.float32), s2)
    assert ht.halftone_stats()["threshold_map_builds"] == before + 2
