"""F-41 acceptance, part 2: the whole code recipe in one call, `render_portrait` (STY-08, STY-09).

What it covers, one test per card check (the versions themselves are in `test_f41_versions.py`):
- `render_portrait` on each example's fixture (with its given landmarks and cut-out) returns the
  four versions, each passing its checker, with what the steps found (the card's main example);
- given an `EnhancedCopy`, it blends it at `enhance_blend`; given one whose alignment was refused,
  it renders without it and says so;
- given `framing`, it crops by that instead of the automatic crop.
Parity with the prototype's outputs is F-16's (STY-07); the comparisons here are only as close as
these checks need.

Shapes fixed here (the card names the functions; where it's silent, the plainest form):

`src/portraits/imaging/recipe.py`
- `PortraitInput` (a dataclass or similar), built with keywords:
  - `original`: H x W x 3 uint8 RGB (as F-39's `decode_image` gives it);
  - `face`: any object with `box` (`[x0, y0, x1, y1]`) and `landmarks` (five `(x, y)`, YuNet's
    order), read by attribute, in the original's pixels (F-12's `FaceResult` has both); the tests
    pass a `types.SimpleNamespace`;
  - `mask`: H x W float32 0..1, the cut-out in the original's pixels (`> 0.5` is the figure);
  - `enhanced`: an F-30 `EnhancedCopy` or None (the default);
  - `framing`: a 2 x 3 transform from the original's pixels to the 1,000 px frame that replaces
    the automatic crop, or None (the default). The owner's framing is the fixture's
    `target_warp_500` times 2, as `prototype/run_examples.py` makes it.
- `render_portrait(inp, settings) -> PortraitImages`
  - `settings`: F-51's `Settings` (the tests pass `portraits.config.SETTINGS`, recipe 0.5.0); the
    recipe's values are `settings.recipe`, passed on to the imaging functions that take the
    recipe's Mapping (F-13, F-15, F-30, `bw_version`, `small`); F-12's `crop_transform` takes the
    `Settings` itself. (F-16 builds a `Settings` around its frozen recipe.)
  - the prototype's order: the original's grey descreened (F-13, cell = `(size_px / dots_across)
    / crop scale`), cropped into the frame by the crop (F-12's `crop_transform`, or `framing`),
    the copy blended when one is given and its alignment isn't refused, `make_master` (F-15), then
    `bw_version` and the two `small` copies. An original over `max_working_px` goes through
    F-12's working region (PIP-23); the three examples are all under it, so it's the whole
    original here.
  - the blend: the copy's grey is sampled into the frame through its alignment (`matrix`, the
    original's pixels -> the copy's) and the crop, given the original's edge-preserving blur, and
    blended by calling F-30's `portraits.imaging.blend.blend_enhanced(cropped_grey,
    aligned_crop, share)` with `share = settings.recipe["enhance_blend"]`, looked up when
    `render_portrait` runs (through the `blend` module, or a name imported into `recipe.py`: the
    tests patch both). The copy's `alignment` is used as given: `render_portrait` doesn't align
    again, and a copy whose `alignment.refused` is true is never blended. (Whether it repeats the
    drift check is the builder's; the tests give it no drifted copy.)
  - it changes none of its inputs.
- `PortraitImages` (a dataclass or similar, read by attribute):
  - `images`: a Mapping with exactly the keys `white-1000`, `white-500`, `bw-1000`, `bw-500`
    (OUT-11's file names without `.png`), each an RGBA uint8 array, 1,000 or 500 px square;
    `white-500` and `bw-500` are `small` of the 1,000 px ones;
  - `screen`: F-13's `ScreenInfo` for the original (`screen_found`, `screen_peaks`,
    `edge_blur_sigma_px`);
  - `crop`: the 2 x 3 transform used (the original's pixels -> the frame): `framing` when given,
    otherwise the automatic crop;
  - `blended`: bool, whether the copy was blended;
  - `blend_reason`: None when no copy was given or the copy was blended; otherwise a non-empty
    str saying why it wasn't (for example, its alignment was refused, with the alignment's reason).

`EnhancedCopy` and `align_enhanced` are F-30's (`portraits.imaging.align`), and `descreen` F-13's,
as their locked tests fix them: `EnhancedCopy(rgb=..., alignment=...)`; `align_enhanced(grey,
enhanced_rgb, recipe)` on the original's descreened grey. The copies come from F-30's generator
(`tests/fixtures/f30/make_copies.py`, `example_copies`), read-only. The checkers are F-15's
`check_master(rgba, size=...)` and this card's `check_bw`.

The examples' inputs are `prototype/parity/inputs/<tid>.rgb.png` and `prototype/fixtures/` (the
face and the cut-out), read in place. Nothing is written; no network.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f41" / "f41_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f41_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()
N, SMALL = H.N, H.SMALL
SCREENED = {"charles-fillmore": True, "emilie-cady": True, "ernest-holmes": False}


def _settings():
    from portraits.config import SETTINGS

    return SETTINGS


def _input(tid: str, **extra):
    from portraits.imaging.recipe import PortraitInput

    e = H.example(tid)
    return PortraitInput(original=e["original"], face=e["face"], mask=e["mask"], **extra)


def _render(inp):
    from portraits.imaging.recipe import render_portrait

    return render_portrait(inp, _settings())


_AUTO: dict[str, object] = {}


def _auto(tid: str):
    """The package's render of one example at the automatic crop, no copy (once per session)."""
    if tid not in _AUTO:
        _AUTO[tid] = _render(_input(tid))
    return _AUTO[tid]


def _images(result) -> dict[str, np.ndarray]:
    imgs = {k: np.asarray(v) for k, v in dict(result.images).items()}
    assert set(imgs) == set(H.VERSIONS), sorted(imgs)
    return imgs


def _assert_four_versions_pass(result):
    from portraits.imaging.checks import check_master
    from portraits.imaging.versions import check_bw

    imgs = _images(result)
    for key, side in (("white-1000", N), ("bw-1000", N), ("white-500", SMALL), ("bw-500", SMALL)):
        assert imgs[key].shape == (side, side, 4) and imgs[key].dtype == np.uint8, key
    assert check_master(imgs["white-1000"]) == []
    assert check_master(imgs["white-500"], size=SMALL) == []
    assert check_bw(imgs["bw-1000"], imgs["white-1000"]) == []
    assert check_bw(imgs["bw-500"], imgs["white-500"]) == []
    return imgs


def _copy(tid: str, copy_of: str | None = None):
    """An F-30 `EnhancedCopy` of F-30's keyed copy (of `copy_of`'s picture, default the example's
    own), aligned to the example's descreened original."""
    from portraits.imaging.align import EnhancedCopy, align_enhanced
    from portraits.imaging.descreen import descreen

    s = H.settings()
    c = H.copies().example_copies(tid, s)
    grey, _ = descreen(c["grey"].copy(), c["cell_px"], s)
    rgb = c["keyed"] if copy_of is None else H.copies().example_copies(copy_of, s)["keyed"]
    alignment = align_enhanced(np.asarray(grey, np.float32), rgb, s)
    return EnhancedCopy(rgb=rgb, alignment=alignment)


def _spy_on_blend(monkeypatch) -> list[dict]:
    from portraits.imaging import blend
    from portraits.imaging import recipe as recipe_module

    real = blend.blend_enhanced
    calls: list[dict] = []

    def spy(*args, **kwargs):
        names = ("cropped_grey", "aligned_crop", "share")
        got = dict(zip(names, args, strict=False))
        got.update(kwargs)
        calls.append(got)
        return real(*args, **kwargs)

    monkeypatch.setattr(blend, "blend_enhanced", spy)
    if hasattr(recipe_module, "blend_enhanced"):
        monkeypatch.setattr(recipe_module, "blend_enhanced", spy)
    return calls


# ---------- the main example ----------


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f41_render_portrait_on_each_example_returns_the_four_versions_each_passing_its_checker(
    tid,
):
    from portraits.imaging.versions import small

    result = _auto(tid)
    imgs = _assert_four_versions_pass(result)

    recipe = _settings().recipe
    np.testing.assert_array_equal(imgs["white-500"], np.asarray(small(imgs["white-1000"], recipe)))
    np.testing.assert_array_equal(imgs["bw-500"], np.asarray(small(imgs["bw-1000"], recipe)))

    # what the steps found: the screen, the crop, no copy
    assert bool(result.screen.screen_found) is SCREENED[tid]
    np.testing.assert_allclose(
        np.asarray(result.crop, np.float64), H.prototype_crop(tid), rtol=1e-4, atol=1e-3
    )
    assert bool(result.blended) is False
    assert result.blend_reason is None

    # the figure is where the prototype's automatic crop puts it
    ours = H.filled(H.alpha01(imgs["white-1000"]))
    assert H.overlap(ours, H.filled(H.alpha01(H.reference(tid, "auto-crop")))) >= 0.95


# ---------- the enhanced copy ----------


def test_f41_given_an_enhanced_copy_it_blends_it_at_enhance_blend(monkeypatch):
    tid = "charles-fillmore"
    copy = _copy(tid)
    assert bool(copy.alignment.refused) is False  # F-30's good keyed copy
    calls = _spy_on_blend(monkeypatch)

    result = _render(_input(tid, enhanced=copy))

    imgs = _assert_four_versions_pass(result)
    assert bool(result.blended) is True
    assert result.blend_reason is None
    assert len(calls) == 1, calls
    assert calls[0]["share"] == pytest.approx(_settings().recipe["enhance_blend"])
    for key in ("cropped_grey", "aligned_crop"):
        assert np.asarray(calls[0][key]).shape == (N, N), key

    # the blend shows: closer to the prototype's blended master than to its plain one
    ours = H.alpha01(imgs["white-1000"])
    to_blended = np.abs(ours - H.alpha01(H.prototype_blended(tid))).mean()
    to_plain = np.abs(ours - H.alpha01(H.prototype_master(tid)[0])).mean()
    assert to_blended <= 0.02
    assert to_blended < to_plain


def test_f41_given_a_copy_whose_alignment_was_refused_it_renders_without_it_and_says_so(
    monkeypatch,
):
    tid = "charles-fillmore"
    copy = _copy(tid, copy_of="ernest-holmes")  # another teacher's face: F-30 refuses it
    assert bool(copy.alignment.refused) is True
    calls = _spy_on_blend(monkeypatch)

    result = _render(_input(tid, enhanced=copy))

    assert bool(result.blended) is False
    assert isinstance(result.blend_reason, str) and result.blend_reason.strip()
    assert calls == []
    _assert_four_versions_pass(result)
    plain = _images(_auto(tid))
    for key, im in _images(result).items():
        np.testing.assert_array_equal(im, plain[key], err_msg=key)


# ---------- the owner's framing ----------


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f41_given_framing_it_crops_by_that_instead_of_the_automatic_crop(tid):
    e = H.example(tid)
    framing = e["framing"].copy()
    inp = _input(tid, framing=framing)

    result = _render(inp)

    imgs = _assert_four_versions_pass(result)
    np.testing.assert_allclose(np.asarray(result.crop, np.float64), e["framing"], atol=1e-5)
    ours = H.filled(H.alpha01(imgs["white-1000"]))
    owner = H.filled(H.alpha01(H.reference(tid, "owner-framing")))
    auto = H.filled(H.alpha01(H.reference(tid, "auto-crop")))
    # the owner's framing differs from the automatic crop (overlap 0.60-0.71 on the examples)
    assert H.overlap(ours, owner) >= 0.95
    assert H.overlap(ours, owner) > H.overlap(ours, auto) + 0.15

    # render_portrait changed none of its inputs
    np.testing.assert_array_equal(np.asarray(inp.framing), e["framing"])
    np.testing.assert_array_equal(np.asarray(inp.original), e["original"])
    np.testing.assert_array_equal(np.asarray(inp.mask), e["mask"])
    assert list(inp.face.box) == list(e["face"].box)
    np.testing.assert_array_equal(np.asarray(inp.face.landmarks), e["face"].landmarks)
