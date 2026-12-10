"""F-30's acceptance tests, part 1: the green key, alignment and drift check (PIP-13, PIP-03).

What they cover, one test per card check (the blend and the mask mapped back are in
`test_f30_blend.py`):
- synthetic keyed copies (2.8x larger, sharpened, rescaled by 2%, shifted, on green) of the owner's
  three originals align with correlation >= 0.99 (the card's main example);
- the same copies on their original background, aligned with `figure_mask` set to the true figure,
  align with correlation >= 0.99; `figure_mask` decides the region compared;
- `key_mask` on `prototype/parity/synthetic/key_strip.f32` matches `key_mask.f32` within its
  tolerance;
- the drift check, inside the face box shrunk by `drift_box_inset`, measures the moved-feature
  copies above 0.7 cells and the good copies below, each within 0.1 of
  `prototype/out/enhance-mechanics.json` (the card's failure example);
- a copy that can't be aligned (a different face, or nothing but green) is refused, with its
  reason.

Shapes these tests fix (the card names the functions; where it is silent, the plainest choice):

`src/portraits/imaging/align.py`
- `key_mask(rgb, settings) -> ndarray`: `rgb` H x W x 3 float32 RGB in 0..1; returns H x W float32
  in 0..1, 1 = the person, 0 = the flat green background, soft between: the prototype's
  `1 - clip((G - max(R, B) - key_lo) / (key_hi - key_lo), 0, 1)`. `rgb` is not changed.
- `align_enhanced(grey, enhanced_rgb, settings, figure_mask=None) -> Alignment`
  - `grey`: H x W float32 0..1, the descreened original (or its working region, PIP-23);
  - `enhanced_rgb`: H' x W' x 3 float32 RGB 0..1, the copy at its own (larger) size;
  - `figure_mask`: None, or H' x W' (the copy's own pixels, > 0.5 = the figure), as the local
    chain's matte of the copy gives it; when given, the region compared is that figure and the
    copy's green key is not used; otherwise the region is `key_mask(enhanced_rgb)`;
  - the prototype's method: the copy's grey reduced to the original's size, ECC (affine) over the
    figure, then the map turned into one from the original's pixels to the copy's.
- `Alignment` (a dataclass or similar, read by attribute):
  - `matrix`: 3 x 3 array-like mapping `grey`'s pixels to the copy's pixels (the prototype's `A`,
    original -> enhanced); may be None only when `refused` is true;
  - `correlation`: float, ECC's correlation (0.0 when ECC fails);
  - `refused`: bool, true when ECC fails or `correlation < settings["enhance_min_align"]`;
  - `reason`: a non-empty str when `refused`, otherwise None;
  - `grey_shape`: `(h, w)` of the `grey` it was aligned to (what `map_mask_back` maps onto when no
    working region is given).
  The drift check is separate: `align_enhanced` does not run it.
- `local_drift(grey, aligned_grey, alignment, face_box, cell_px, settings) -> float`
  - `aligned_grey`: the copy's grey (`0.299 R + 0.587 G + 0.114 B`) at the copy's own size, the
    copy that `alignment` aligned; `local_drift` warps it onto `grey` through `alignment.matrix`
    itself (the prototype's `local_drift(L, Eg, A, ...)`, whose second argument is the enhanced
    grey before warping);
  - `face_box`: `[x0, y0, x1, y1]` in `grey`'s pixels; `cell_px`: one dot cell in `grey`'s pixels;
  - returns the 95th percentile of the dense optical flow's magnitude inside the face box shrunk
    by `settings["drift_box_inset"]` on each side, in dot cells. Whether that refuses the copy
    (above `enhance_max_drift_cells`) is the caller's decision (F-41, F-56).
- `EnhancedCopy` (a dataclass or similar): built with the keywords `rgb=` (the copy) and
  `alignment=` (its `Alignment`), read back by the same attribute names.

`settings` is a Mapping of the recipe's snake_case names (F-51's recipe block), read with
`settings[...]` (the convention of F-13's and F-14's tests): `key_lo`, `key_hi`,
`enhance_min_align`, `drift_box_inset`. The tests pass a plain dict of recipe 0.5.0's values, read
from `prototype/recipe.py` in place; a changed value must change the result (no module-level copy).

The descreened original comes from F-13's `portraits.imaging.descreen.descreen(grey, cell_px,
settings) -> (ndarray, ScreenInfo)`, as F-13's locked tests fix it, with `cell_px` =
`(size_px / dots_across) / crop scale` (the prototype's `pitch / scale`).

The copies come from `tests/fixtures/f30/make_copies.py`, the generator of
`prototype/test_enhance_mechanics.py` moved; the prototype, its fixtures and its parity files are
read in place, never copied or changed. No network, no keys, nothing written.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import cv2
import numpy as np
import pytest

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f30"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f30_helpers", _FIXTURES / "f30_helpers.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()
M = H.copies()
NAMES = list(M.EXAMPLES)
MECH = H.mechanics()


def _align():
    from portraits.imaging import align

    return align


_cache: dict = {}


def _example(name: str):
    """The example's copies and its descreened grey (computed once per example per session)."""
    if name not in _cache:
        from portraits.imaging.descreen import descreen

        settings = H.recipe_settings()
        c = M.example_copies(name, settings)
        grey, _info = descreen(c["grey"].copy(), c["cell_px"], settings)
        c["L"] = np.asarray(grey, np.float32)
        _cache[name] = c
    return _cache[name]


def _matrix(alignment) -> np.ndarray:
    m = np.asarray(alignment.matrix, np.float64)
    assert m.shape == (3, 3)
    return m


# --- the main example: keyed copies align ---------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_f30_synthetic_keyed_copies_align_with_correlation_at_least_099(name):
    align = _align()
    c = _example(name)
    settings = H.recipe_settings()
    copy = c["keyed"].copy()
    grey = c["L"].copy()

    a = align.align_enhanced(grey, copy, settings)

    np.testing.assert_array_equal(copy, c["keyed"])  # the inputs are not changed
    np.testing.assert_array_equal(grey, c["L"])
    assert bool(a.refused) is False and a.reason is None
    assert float(a.correlation) >= 0.99
    assert float(a.correlation) == pytest.approx(MECH[name]["align_corr"], abs=0.01)
    assert tuple(a.grey_shape) == c["L"].shape
    # The map lands the face where the copy really has it: within one original pixel (2.8 copy px;
    # the prototype's own method sits about 1 copy px off, from its pixel-size convention).
    got = M.map_points(_matrix(a), c["face"]["kps"])
    want = M.map_points(c["matrix"], c["face"]["kps"])
    assert np.abs(got - want).max() <= M.SCALE


@pytest.mark.parametrize("name", NAMES)
def test_f30_copies_without_the_green_aligned_with_figure_mask_set_to_the_true_figure_align_099(
    name,
):
    align = _align()
    c = _example(name)

    a = align.align_enhanced(c["L"], c["plain_bg"], H.recipe_settings(), figure_mask=c["figure"])

    assert bool(a.refused) is False
    assert float(a.correlation) >= 0.99
    got = M.map_points(_matrix(a), c["face"]["kps"])
    want = M.map_points(c["matrix"], c["face"]["kps"])
    assert np.abs(got - want).max() <= M.SCALE


@pytest.mark.parametrize("name", NAMES)
def test_f30_figure_mask_decides_the_region_compared(name):
    """The copy's background replaced by a texture that isn't green and isn't the original's: over
    the whole picture it can't align; over the true figure (`figure_mask`) it does."""
    align = _align()
    c = _example(name)
    settings = H.recipe_settings()
    rng = np.random.default_rng(30)
    hh, ww = c["keyed"].shape[:2]
    noise = cv2.resize(rng.random((60, 60)).astype(np.float32), (ww, hh), cv2.INTER_CUBIC)
    f = c["figure"][..., None]
    copy = (c["keyed"] * f + np.dstack([noise] * 3) * (1 - f)).astype(np.float32)

    with_figure = align.align_enhanced(c["L"], copy, settings, figure_mask=c["figure"])
    without = align.align_enhanced(c["L"], copy, settings)

    assert bool(with_figure.refused) is False
    assert float(with_figure.correlation) >= 0.98
    assert float(with_figure.correlation) >= float(without.correlation) + 0.1


# --- the green key ----------------------------------------------------------------------------


def test_f30_key_mask_on_key_strip_matches_the_prototypes_key_mask_within_its_tolerance():
    align = _align()
    strip = H.load_synthetic("key_strip")
    want = H.load_synthetic("key_mask")
    tol = H.synthetic_tolerance("key_mask")
    before = strip.copy()

    got = np.asarray(align.key_mask(strip, H.recipe_settings()))

    np.testing.assert_array_equal(strip, before)
    assert got.shape == want.shape
    assert got.min() >= 0 and got.max() <= 1
    np.testing.assert_allclose(got.astype(np.float64), want, rtol=0, atol=tol["max_abs"])


def test_f30_key_mask_reads_key_lo_and_key_hi_from_settings():
    align = _align()
    strip = H.load_synthetic("key_strip")
    settings = H.recipe_settings(key_lo=0.05, key_hi=0.35)

    got = np.asarray(align.key_mask(strip, settings), np.float64)

    r, g, b = strip[..., 0], strip[..., 1], strip[..., 2]
    want = 1 - np.clip((g - np.maximum(r, b) - 0.05) / 0.30, 0, 1)
    np.testing.assert_allclose(got, want, rtol=0, atol=1e-6)
    assert np.abs(got - H.load_synthetic("key_mask")).max() > 0.1


# --- the drift check ----------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_f30_drift_check_measures_moved_copies_above_07_and_good_copies_below_each_within_01(name):
    align = _align()
    c = _example(name)
    settings = H.recipe_settings()
    ref = MECH[name]
    limit = settings["enhance_max_drift_cells"]
    box = c["face"]["box"]

    good = align.align_enhanced(c["L"], c["keyed"], settings)
    d_good = float(
        align.local_drift(c["L"], M.to_grey(c["keyed"]), good, box, c["cell_px"], settings)
    )
    moved = align.align_enhanced(c["L"], c["moved"], settings)
    assert moved.matrix is not None
    d_moved = float(
        align.local_drift(c["L"], M.to_grey(c["moved"]), moved, box, c["cell_px"], settings)
    )

    assert d_good < limit
    assert d_moved > limit
    assert d_good == pytest.approx(ref["face_drift_cells"], abs=0.1)
    assert d_moved == pytest.approx(ref["moved_features_drift_cells"], abs=0.1)


@pytest.mark.parametrize("inset", [0.15, 0.0])
def test_f30_drift_is_measured_inside_the_face_box_shrunk_by_drift_box_inset(inset):
    """Given the same alignment, `local_drift` gives the prototype's own `local_drift` value, for
    the recipe's inset (0.15) and for none: the box is shrunk by the setting, read when it runs."""
    align = _align()
    proto = H.prototype()
    c = _example("charles-fillmore")
    settings = H.recipe_settings(drift_box_inset=inset)
    eg = M.to_grey(c["moved"])
    a = align.align_enhanced(c["L"], c["moved"], settings)

    got = float(align.local_drift(c["L"], eg, a, c["face"]["box"], c["cell_px"], settings))
    want = proto.local_drift(c["L"], eg, _matrix(a), c["face"]["box"], c["cell_px"], settings)

    assert got == pytest.approx(want, abs=1e-3)
    if inset == 0.0:
        recipe = proto.local_drift(
            c["L"], eg, _matrix(a), c["face"]["box"], c["cell_px"], H.recipe_settings()
        )
        assert abs(got - recipe) > 0.01  # the inset changes the measure


# --- refusals -----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_f30_a_copy_that_cant_be_aligned_a_different_face_is_refused_with_its_reason(name):
    align = _align()
    c = _example(name)
    other = NAMES[(NAMES.index(name) + 1) % len(NAMES)]
    wrong = _example(other)["keyed"]

    a = align.align_enhanced(c["L"], wrong, H.recipe_settings())

    assert bool(a.refused) is True
    assert isinstance(a.reason, str) and a.reason.strip()
    assert float(a.correlation) < H.recipe_settings()["enhance_min_align"]


def test_f30_a_copy_with_nothing_but_green_is_refused_with_its_reason():
    align = _align()
    c = _example("ernest-holmes")
    green = np.zeros_like(c["keyed"])
    green[..., 1] = 1.0

    a = align.align_enhanced(c["L"], green, H.recipe_settings())

    assert bool(a.refused) is True
    assert isinstance(a.reason, str) and a.reason.strip()


def test_f30_alignment_below_enhance_min_align_is_refused():
    """The threshold is read from settings: the same good copy is refused under a stricter one."""
    align = _align()
    c = _example("charles-fillmore")

    normal = align.align_enhanced(c["L"], c["keyed"], H.recipe_settings())
    strict = align.align_enhanced(c["L"], c["keyed"], H.recipe_settings(enhance_min_align=0.99999))

    assert bool(normal.refused) is False
    assert bool(strict.refused) is True
    assert isinstance(strict.reason, str) and strict.reason.strip()
    assert float(strict.correlation) == pytest.approx(float(normal.correlation), abs=1e-6)


def test_f30_enhanced_copy_holds_the_copy_and_its_alignment():
    align = _align()
    c = _example("ernest-holmes")
    a = align.align_enhanced(c["L"], c["keyed"], H.recipe_settings())

    e = align.EnhancedCopy(rgb=c["keyed"], alignment=a)

    assert e.alignment is a
    np.testing.assert_array_equal(np.asarray(e.rgb), c["keyed"])
