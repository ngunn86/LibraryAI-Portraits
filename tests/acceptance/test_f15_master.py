"""F-15 acceptance: the white master and its check (STY-06, PIP-08).

Covers the card's second check (the master passes STY-06: every visible pixel is pure white, and
the corners and the outside are transparent), its main example (the three examples' masters pass
STY-06, with a 6 px line starting 2 px outside the figure) and the composite (PIP-08: the line
laid over the dots). `check_master` refuses a master with a coloured pixel, visible top corners or
the wrong size, naming the problem.

Shapes fixed here (the card names the functions; where it's silent, the plainest form):

- `portraits.imaging.compose.make_master(cropped_grey, cropped_mask, face, settings) -> Master`
  - the prototype's `make_master` from just after its blend step: tone (F-14's
    `tone_to_coverage`, with levels from the face box), the tone blur, the halftone (F-14), the
    smoothed figure (`smooth_mask`, with `chin_y = mouth_y + 0.8 * (mouth_y - eye_y)` from the
    landmarks), the dots clipped to the figure, the line (`draw_outline`) and the composite;
  - `cropped_grey`: N x N float32, tones 0..1, already descreened, cropped and blended;
  - `cropped_mask`: N x N float32, the cut-out warped into the frame (`> 0.5` is the figure);
  - `face`: any object with `box` (`[x0, y0, x1, y1]`) and `landmarks` (five `(x, y)`, YuNet's
    order: left eye, right eye, nose, left and right mouth corner), read by attribute, **in the
    frame's pixels** (F-12's `FaceResult` with its points mapped through the crop); the tests pass
    a `types.SimpleNamespace`;
  - `settings`: a Mapping of the recipe's snake_case names (the tests pass a plain dict of recipe
    0.5.0's values read from `prototype/recipe.py`, as F-14's tests do).
- `Master` (defined in `compose.py`, read by attribute):
  - `rgba`: N x N x 4 uint8, the white master;
  - `layers`: a Mapping with the prototype's four layers, each N x N float in 0..1 except `dist`:
    `dots` (the dots' alpha, clipped to the figure), `figure` (the smoothed figure, anti-aliased),
    `ring` (the line's alpha) and `dist` (each pixel's distance outside the figure, px), as the
    prototype's `info["layers"]`; F-41's `bw_version(layers, settings)` reads them.
- `portraits.imaging.checks.check_master(rgba, size=1000) -> list[str]`: the problems found,
  empty when it passes. `size` is the expected side (F-41 passes 500 for `white-500`). The tests
  fix these words in the problems: "size" for a wrong shape (not N x N x 4), "white" for a
  visible pixel that isn't pure white, "corner" for a visible top corner. It changes nothing in
  `rgba`.

Parity with the prototype uses the architecture's tolerances for the white master: figure overlap
>= 0.98 and mean alpha difference <= 0.02, against `prototype/out/<tid>.auto-crop.png` (read in
place) and the prototype's own master made from the same frame inputs.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f15" / "f15_helpers.py"


def load_helpers():
    spec = importlib.util.spec_from_file_location("f15_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = load_helpers()
N = H.N
_MASTERS: dict[str, object] = {}


def _make(tid: str):
    """The package's master for one example (made once per test session, read-only)."""
    if tid not in _MASTERS:
        from portraits.imaging.compose import make_master

        f = H.example_frame(tid)
        _MASTERS[tid] = make_master(f["grey"], f["mask"], f["face"], H.settings())
    return _MASTERS[tid]


def _check_master(*args, **kwargs):
    from portraits.imaging.checks import check_master

    return check_master(*args, **kwargs)


def _a_good_master() -> np.ndarray:
    master, _ = H.prototype_master("charles-fillmore")
    return master


# ---------- the main example ----------


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f15_the_master_passes_sty06_every_visible_pixel_white_corners_and_outside_transparent(
    tid,
):
    m = _make(tid)
    rgba = np.asarray(m.rgba)
    assert rgba.shape == (N, N, 4) and rgba.dtype == np.uint8
    assert _check_master(rgba) == []

    alpha = rgba[..., 3]
    visible = alpha > 0
    assert visible.any()
    assert (rgba[..., :3][visible] == 255).all(), "a visible pixel isn't pure white"
    assert alpha[0, 0] == 0 and alpha[0, N - 1] == 0, "a top corner is visible"
    # The outside: nothing beyond the line's outer edge (gap 2 + width 6 px, with 1 px of slack
    # and the half pixel of the 1,000 px distance).
    d = H.dist_outside(np.asarray(m.layers["figure"]))
    assert not visible[d > 10.5].any(), "something is visible outside the line"


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f15_the_masters_line_is_6_px_wide_starting_2_px_outside_the_figure(tid):
    m = _make(tid)
    alpha = np.asarray(m.rgba)[..., 3].astype(np.float64) / 255
    d = H.dist_outside(np.asarray(m.layers["figure"]))
    assert (alpha[(d >= 3.5) & (d <= 6.5)] > 0.5).mean() >= 0.995
    assert (alpha[(d >= 1.0) & (d <= 1.5)] > 0.5).mean() <= 0.005, "no gap before the line"


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f15_the_master_is_the_line_laid_over_the_dots_clipped_to_the_figure(tid):
    m = _make(tid)
    layers = m.layers
    for key in ("dots", "figure", "ring", "dist"):
        assert np.asarray(layers[key]).shape == (N, N), key
    dots = np.asarray(layers["dots"], np.float64)
    ring = np.asarray(layers["ring"], np.float64)
    fig = np.asarray(layers["figure"], np.float64)
    alpha = np.asarray(m.rgba)[..., 3].astype(np.float64) / 255

    np.testing.assert_allclose(alpha, np.maximum(dots, ring), atol=1 / 255 + 1e-6)
    assert not (dots[fig == 0] > 0).any(), "dots outside the figure"
    assert dots[fig > 0.99].mean() > 0.05, "no dots inside the figure"


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f15_the_master_matches_the_prototype(tid):
    m = _make(tid)
    ours = np.asarray(m.rgba)[..., 3].astype(np.float64) / 255
    for ref_rgba in (H.reference_master(tid), H.prototype_master(tid)[0]):
        ref = ref_rgba[..., 3].astype(np.float64) / 255
        assert H.overlap(H.filled(ours), H.filled(ref)) >= 0.98
        assert np.abs(ours - ref).mean() <= 0.02

    _, proto_layers = H.prototype_master(tid)
    for key in ("dots", "figure", "ring"):
        assert np.abs(np.asarray(m.layers[key], np.float64) - proto_layers[key]).mean() <= 0.02, key
    np.testing.assert_allclose(
        np.asarray(m.layers["dist"], np.float64), proto_layers["dist"], atol=1.0
    )


def test_f15_make_master_changes_none_of_its_inputs():
    from portraits.imaging.compose import make_master

    f = H.example_frame("ernest-holmes")
    grey, mask = f["grey"].copy(), f["mask"].copy()
    box, kps = list(f["face"].box), np.array(f["face"].landmarks, copy=True)
    make_master(f["grey"], f["mask"], f["face"], H.settings())
    np.testing.assert_array_equal(f["grey"], grey)
    np.testing.assert_array_equal(f["mask"], mask)
    assert list(f["face"].box) == box
    np.testing.assert_array_equal(np.asarray(f["face"].landmarks), kps)


# ---------- check_master refuses, naming the problem ----------


def test_f15_check_master_refuses_a_visible_pixel_that_isnt_pure_white():
    rgba = _a_good_master()
    ys, xs = np.nonzero(rgba[..., 3] == 255)
    rgba[ys[0], xs[0], :3] = (255, 254, 255)
    before = rgba.copy()
    problems = _check_master(rgba)
    assert problems and any("white" in p for p in problems), problems
    np.testing.assert_array_equal(rgba, before)


def test_f15_check_master_refuses_a_faint_coloured_pixel():
    rgba = _a_good_master()
    ys, xs = np.nonzero(rgba[..., 3] == 0)
    i = len(ys) // 2
    rgba[ys[i], xs[i]] = (0, 0, 0, 1)  # barely visible, and black
    problems = _check_master(rgba)
    assert problems and any("white" in p for p in problems), problems


def test_f15_check_master_refuses_a_visible_top_corner():
    for x in (0, N - 1):
        rgba = _a_good_master()
        rgba[0, x] = (255, 255, 255, 40)
        problems = _check_master(rgba)
        assert problems and any("corner" in p for p in problems), (x, problems)


def test_f15_check_master_refuses_the_wrong_size_or_no_alpha():
    good = _a_good_master()
    for bad in (good[:999], good[..., :3], np.zeros((500, 500, 4), np.uint8)):
        problems = _check_master(bad)
        assert problems and any("size" in p for p in problems), (bad.shape, problems)


def test_f15_check_master_takes_the_small_size_when_told():
    from PIL import Image

    rgba = H.reference_master("emilie-cady")
    small = np.asarray(Image.fromarray(rgba, "RGBA").resize((500, 500), Image.Resampling.NEAREST))
    assert _check_master(small, size=500) == []
    assert any("size" in p for p in _check_master(small))
