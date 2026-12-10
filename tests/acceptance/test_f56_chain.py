"""F-56 acceptance: the local enhance chain, `run_chain` (PIP-25, PIP-03, PIP-13).

Covers the card's main example and failure example, and these checks:
- with `StubUpscaler` and `StubMatter`, each example's original (with its fixture face, and its
  fixture cut-out as the stand-in matte) gives an `EnhancedCopy` that aligns with correlation
  >= 0.99, is used, and a mask in the original's frame that overlaps the fixture cut-out by at
  least 0.97 and passes PIP-19's limits;
- a stand-in upscaler that moves the eyes and mouth by about 1.2 dot cells gives `used = false`
  with the drift as the reason, and the mask is matted from the descreened original;
- the upscaler's input is at most `upscale_input_max_px` on its long side for a 4,000 x 5,000
  original, and a small original isn't enlarged before upscaling;
- `ChainResult` lists the steps applied and the seconds each took, on a fake clock.

Shapes fixed here (the card names the functions; where it's silent, the plainest form):

`src/portraits/restore/chain.py`
- `run_chain(original_rgb, face, settings, *, upscaler, matter, clock=None) -> ChainResult`
  - `original_rgb`: H x W x 3 uint8 RGB, as F-39's `decode_image` gives;
  - `face`: read by attribute only, with F-12's `FaceResult` attributes (`box` `[x0, y0, x1, y1]`,
    `landmarks` (5, 2) in YuNet's order, `score`, `from_pre_box`, `too_small`), in the original's
    pixels. The tests pass a `types.SimpleNamespace` built from `prototype/fixtures/<name>.json`
    (the fixture's face, given, not detected);
  - `settings`: what F-51's `portraits.config.load_settings()` returns: `restore.*` read with
    `settings.value(...)`, the recipe's values from `settings.recipe` (as F-13 and F-30 take them);
  - `upscaler` and `matter` are used only through `upscaler.upscale(rgb)` and `matter.matte(rgb)`
    (duck-typed, so the tests can wrap them in spies). Both take H x W x 3 float32 RGB in 0..1;
  - `clock` (added here, since the card asks for seconds "on a fake clock" and its signature has
    no clock): any object whose `now()` returns an aware `datetime` (F-04's clock shape);
    `None` means the system clock. Each step's seconds are differences of `clock.now()`.
- `ChainResult` (read by attribute):
  - `enhanced`: F-30's `EnhancedCopy`, or `None`; its picture is `enhanced.image` (the copy at
    the upscaler's size, H x W x 3) and its alignment `enhanced.alignment`, whose correlation is
    `.correlation` (F-30's names as assumed here; they are read only in
    `tests/fixtures/f56/f56_helpers.py`, `copy_image` and `copy_correlation`);
  - `used`: bool; `reason`: `None` when used, else a string (a drift refusal names "drift");
  - `mask`: H x W float32 in 0..1 at the original's own size and position (`> 0.5` is the figure);
  - `limits`: F-15's `LimitResult` for that mask (`ok`, `failed`, `measures`);
  - `steps`: the names of the steps applied, in order. These names are fixed and must appear in
    this order: `"descreen"`, `"clean_up"`, `"upscale"`, `"matte"`, `"align"`; other names (the
    working region, the reduction, the mapping back, the limit check, a second matte) are the
    builder's;
  - `seconds`: dict, one entry for each name in `steps` and no others (no total), each >= 0.
- For an original of at most `max_working_px` (2,000) and at most
  `restore.upscaler.upscale_input_max_px` on its long side, the upscaler's input has exactly the
  original's height and width (used whole, never enlarged first).
- When the copy is refused, the last `matte` call gets the descreened original (at its own size,
  the descreened grey in three channels, cleaned up or not).

`src/portraits/restore/upscale.py` and `src/portraits/restore/matte.py` (the stand-ins)
- `StubUpscaler(distortion=None)`: `upscale(rgb)` enlarges an H x W x 3 float32 picture 4 times
  by interpolation, to 4H x 4W x 3 float32 in 0..1, then, when `distortion` is given, returns
  `distortion(enlarged)` (a callable taking and returning a 4H x 4W x 3 float32 picture).
- `StubMatter(mask)`: `matte(rgb)` returns the given mask resized (bilinear) to `rgb`'s height
  and width, H x W float32 in 0..1, whatever the picture shows.

The moved-features copy uses the prototype's generator (`prototype/test_enhance_mechanics.py`,
sigma 0.06 of the width, 1.2 dot cells) in `tests/fixtures/f56/f56_helpers.py`, since F-30's
copy of it (`tests/fixtures/f30/`) wasn't written when these tests were.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f56" / "f56_helpers.py"


def load_helpers():
    spec = importlib.util.spec_from_file_location("f56_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = load_helpers()
FIXED_STEPS = ["descreen", "clean_up", "upscale", "matte", "align"]


def _chain():
    from portraits.restore import chain

    return chain


def _stubs(mask, distortion=None):
    from portraits.restore.matte import StubMatter
    from portraits.restore.upscale import StubUpscaler

    up = StubUpscaler() if distortion is None else StubUpscaler(distortion=distortion)
    return up, StubMatter(mask)


def _check_mask(result, shape):
    mask = np.asarray(result.mask)
    assert mask.shape == shape
    assert np.isfinite(mask).all()
    assert mask.min() >= -1e-6 and mask.max() <= 1 + 1e-6
    return mask


def _is_subsequence(wanted, steps) -> bool:
    it = iter(steps)
    return all(any(s == w for s in it) for w in wanted)


# --- main example: each example's copy is used, aligned, and its mask passes ------------------


@pytest.mark.parametrize("name", H.EXAMPLES)
def test_f56_each_example_gives_a_used_copy_aligned_at_099_and_a_mask_that_passes_pip19(
    name, monkeypatch, tmp_path
):
    settings = H.settings(monkeypatch, tmp_path)
    rgb = H.original_rgb(name)
    before = rgb.copy()
    cut = H.cutout(name)
    upscaler, matter = _stubs(cut)
    h, w = rgb.shape[:2]

    result = _chain().run_chain(rgb, H.face(name), settings, upscaler=upscaler, matter=matter)

    np.testing.assert_array_equal(rgb, before)  # the original is not changed
    assert result.used is True, result.reason
    assert result.reason is None
    assert result.enhanced is not None
    image = H.copy_image(result.enhanced)
    assert image.shape[:2] == (4 * h, 4 * w)  # the stand-in's scale, 4
    assert H.copy_correlation(result.enhanced) >= 0.99
    mask = _check_mask(result, (h, w))
    assert H.iou(mask, cut) >= 0.97
    assert result.limits.ok is True, (result.limits.failed, result.limits.measures)
    assert list(result.limits.failed) == []


# --- failure example: a copy whose features moved is refused for drift -----------------------


def test_f56_moved_eyes_and_mouth_give_used_false_for_drift_and_a_mask_from_the_descreened_original(
    monkeypatch, tmp_path
):
    from portraits.imaging.descreen import descreen

    name = "ernest-holmes"
    settings = H.settings(monkeypatch, tmp_path)
    rgb = H.original_rgb(name)
    face = H.face(name)
    cut = H.cutout(name)
    h, w = rgb.shape[:2]
    cell = H.cell_px(face)
    # landmarks in the 4x copy's pixels (pixel centres: x' = 4x + 1.5), cell in the copy's pixels
    kps_copy = np.asarray(face.landmarks) * 4 + 1.5

    def move(enlarged):
        return H.move_features(enlarged, kps_copy, 4 * cell, cells=1.2)

    upscaler, inner_matter = _stubs(cut, distortion=move)
    matter = H.SpyMatter(inner_matter)

    result = _chain().run_chain(rgb, face, settings, upscaler=upscaler, matter=matter)

    assert result.used is False
    assert isinstance(result.reason, str) and "drift" in result.reason.lower(), result.reason
    # a cut-out still comes back, in the original's frame
    mask = _check_mask(result, (h, w))
    assert H.iou(mask, cut) >= 0.97
    assert result.limits is not None
    # ... matted from the descreened original, not from the refused copy
    assert matter.inputs, "the matter was never called"
    last = np.asarray(matter.inputs[-1])
    assert last.shape == (h, w, 3), last.shape
    assert last.dtype == np.float32
    expected, _ = descreen(H.grey_of(rgb), cell, dict(settings.recipe))
    assert float(np.abs(H.grey_of(last) - expected).mean()) <= 0.02


# --- the upscaler's input size --------------------------------------------------------------


def test_f56_upscaler_input_is_at_most_upscale_input_max_px_for_a_4000_by_5000_original(
    monkeypatch, tmp_path
):
    limit = 600  # not the committed value, so the setting is what's read
    settings = H.settings(monkeypatch, tmp_path, {"restore.upscaler.upscale_input_max_px": limit})
    rgb, face = H.large_original()
    assert rgb.shape == (5000, 4000, 3)
    big_cut = np.ones(rgb.shape[:2], np.float32)
    up, matter = _stubs(big_cut)
    spy = H.SpyUpscaler(up, stop=True)  # stops the run once the input is seen

    try:
        _chain().run_chain(rgb, face, settings, upscaler=spy, matter=matter)
    except H.Stop:
        pass

    assert len(spy.inputs) >= 1
    first = np.asarray(spy.inputs[0])
    assert first.ndim == 3 and first.shape[2] == 3
    assert first.dtype == np.float32
    assert max(first.shape[:2]) <= limit, first.shape
    assert min(first.shape[:2]) >= 50  # a real picture of the region, not a sliver


def test_f56_a_small_original_is_not_enlarged_before_upscaling(monkeypatch, tmp_path):
    name = "ernest-holmes"  # 340 x 496, under both max_working_px and upscale_input_max_px
    settings = H.settings(monkeypatch, tmp_path)
    rgb = H.original_rgb(name)
    up, matter = _stubs(H.cutout(name))
    spy = H.SpyUpscaler(up)

    _chain().run_chain(rgb, H.face(name), settings, upscaler=spy, matter=matter)

    assert len(spy.inputs) == 1
    first = np.asarray(spy.inputs[0])
    assert first.shape == (rgb.shape[0], rgb.shape[1], 3)
    assert first.dtype == np.float32
    assert first.min() >= -1e-6 and first.max() <= 1 + 1e-6


# --- the steps and their seconds, on a fake clock -------------------------------------------


def test_f56_chainresult_lists_the_steps_applied_and_the_seconds_each_took_on_a_fake_clock(
    monkeypatch, tmp_path
):
    name = "emilie-cady"
    settings = H.settings(monkeypatch, tmp_path)
    clock = H.FakeClock()
    up, matter = _stubs(H.cutout(name))
    spy_up = H.SpyUpscaler(up, clock=clock, seconds=7.0)
    spy_matter = H.SpyMatter(matter, clock=clock, seconds=3.0)

    result = _chain().run_chain(
        H.original_rgb(name),
        H.face(name),
        settings,
        upscaler=spy_up,
        matter=spy_matter,
        clock=clock,
    )

    assert result.used is True, result.reason
    steps = list(result.steps)
    assert _is_subsequence(FIXED_STEPS, steps), steps
    seconds = dict(result.seconds)
    assert set(seconds) == set(steps), (seconds, steps)
    assert all(float(v) >= 0 for v in seconds.values())
    # only the stubs move the fake clock: one upscale (7 s) and one matte (3 s)
    assert len(spy_up.inputs) == 1 and len(spy_matter.inputs) == 1
    assert float(seconds["upscale"]) == pytest.approx(7.0)
    assert float(seconds["matte"]) == pytest.approx(3.0)
    assert sum(float(v) for v in seconds.values()) == pytest.approx(10.0)
