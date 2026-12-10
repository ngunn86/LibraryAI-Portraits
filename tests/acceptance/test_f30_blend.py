"""F-30's acceptance tests, part 2: the blend (PIP-13, STY-04) and the cut-out mapped back (PIP-03).

What they cover, one test per card check (the alignment and the drift check are in
`test_f30_align.py`):
- the blend's share is exactly `enhance_blend` (STY-04: the copy gives at most that share);
- the blend shows no double edges: in the portrait's frame, its edges agree with the blend of a
  perfectly placed copy (edge agreement >= 0.98, the prototype's measure, Sobel of a 6 px blur);
  the same copy placed 1.2 dot cells off measures below 0.98, so the measure sees double edges;
- the mask from a keyed copy's green, mapped back onto the original, matches the prototype's
  cut-out fixture with overlap >= 0.94;
- the key mask, mapped back through the inverse of the alignment (and the working region's offset
  and scale for a large original), overlaps the true figure by at least 0.97, for a small and a
  4,000 x 5,000 synthetic original.

Shapes these tests fix (beyond those in `test_f30_align.py`):

`src/portraits/imaging/blend.py`
- `blend_enhanced(cropped_grey, aligned_crop, share) -> ndarray`: both N x N float32 0..1 in the
  portrait's frame (the copy already sampled into the frame and given the original's
  edge-preserving blur, as the prototype's `make_master` does before it blends); returns
  `(1 - share) * cropped_grey + share * aligned_crop`, float32, N x N. The inputs are not changed.
- `map_mask_back(mask, alignment, region=None, *, original_shape=None) -> ndarray`:
  - `mask`: H' x W' float 0..1 in the copy's own pixels (the copy's key mask, or a matte of the
    copy), the copy that `alignment` (an `Alignment` from `align_enhanced`) aligned;
  - without `region`: returns the mask in the aligned grey's pixels, `alignment.grey_shape`;
  - with `region` (F-12's `Region`: `image`, `offset` `(x, y)` in the original's pixels, `scale`
    region px per original px), the alignment was made on the region's grey; returns the mask on
    the original's own pixels, of shape `original_shape` `(H, W)` (a keyword the card leaves
    open: F-12's `Region` doesn't carry the original's size). Original point p sits at region
    point (p - offset) * scale, and at copy point `alignment.matrix` @ that;
  - float32 in 0..1, 0 outside the copy (the mask is sampled with a zero border).

The working region comes from F-12's `portraits.imaging.crop.working_region(image, transform,
max_working_px) -> Region` as F-12's locked tests fix it (`image` H x W x 3 uint8, `max_working_px`
2,000). The crop's transform and the copy's sampling into the frame are computed in the tests'
helpers with OpenCV, the prototype's formulas (`tests/fixtures/f30/f30_helpers.py`), so this card's
tests need no other card's crop code beyond `working_region`.

How the overlaps are measured: IoU of the masks above 0.5, on the original's pixels that the copy
actually shows (`f30_helpers.covered`: the synthetic shift and 2% rescale push a strip of the
picture out of the copy, where no cut-out can be judged). The prototype's cut-out fixtures have
soft edges (Holmes's especially); the key's 0.5 level falls where the copy's green share is
`(key_lo + key_hi) / 2` (0.3), so the copy's green carries the cut-out's figure at the level
`1 - (key_lo + key_hi) / 2` (0.7), and that is the level the fixture is compared at.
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
MAX_WORKING_PX = 2000


_cache: dict = {}


def _example(name: str):
    if name not in _cache:
        from portraits.imaging.descreen import descreen

        settings = H.recipe_settings()
        c = M.example_copies(name, settings)
        grey, _info = descreen(c["grey"].copy(), c["cell_px"], settings)
        c["L"] = np.asarray(grey, np.float32)
        _cache[name] = c
    return _cache[name]


# --- the share ----------------------------------------------------------------------------------


def test_f30_the_blend_share_is_exactly_enhance_blend():
    from portraits.imaging.blend import blend_enhanced

    rng = np.random.default_rng(3)
    a = rng.random((64, 64)).astype(np.float32)
    b = rng.random((64, 64)).astype(np.float32)
    a0, b0 = a.copy(), b.copy()
    share = H.recipe_settings()["enhance_blend"]
    assert share == 0.5

    out = np.asarray(blend_enhanced(a, b, share))

    np.testing.assert_array_equal(a, a0)
    np.testing.assert_array_equal(b, b0)
    assert out.shape == a.shape and out.dtype == np.float32
    np.testing.assert_allclose(out, 0.5 * a0 + 0.5 * b0, rtol=0, atol=1e-6)
    # the share given is the share used
    out3 = np.asarray(blend_enhanced(a, b, 0.3), np.float64)
    np.testing.assert_allclose(out3, 0.7 * a0 + 0.3 * b0, rtol=0, atol=1e-6)
    np.testing.assert_allclose(np.asarray(blend_enhanced(a, b, 0.0)), a0, rtol=0, atol=1e-6)


# --- no double edges ----------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_f30_the_blend_shows_no_double_edges_edge_agreement_at_least_098(name):
    from portraits.imaging.align import align_enhanced
    from portraits.imaging.blend import blend_enhanced

    c = _example(name)
    settings = H.recipe_settings()
    n, k = settings["size_px"], settings["enhance_blend"]
    crop = H.crop_transform(c["face"], settings)
    plain = cv2.warpAffine(
        c["L"], crop, (n, n), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )

    a = align_enhanced(c["L"], c["keyed"], settings)
    assert bool(a.refused) is False
    blended = blend_enhanced(plain, H.copy_in_frame(c["keyed"], a.matrix, crop, settings), k)
    ideal = blend_enhanced(plain, H.copy_in_frame(c["keyed"], c["matrix"], crop, settings), k)

    assert H.edge_agreement(blended, ideal, sigma=6.0) >= 0.98

    # the measure sees a double image: the same copy placed 1.2 dot cells off
    off = c["matrix"].copy()
    off[0, 2] += 1.2 * M.SCALE * c["cell_px"]
    doubled = blend_enhanced(plain, H.copy_in_frame(c["keyed"], off, crop, settings), k)
    assert H.edge_agreement(doubled, ideal, sigma=6.0) < 0.98


# --- the cut-out from the green, mapped back ---------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_f30_the_mask_from_a_keyed_copys_green_matches_the_cutout_fixture_overlap_094(name):
    from portraits.imaging.align import align_enhanced, key_mask
    from portraits.imaging.blend import map_mask_back

    c = _example(name)
    settings = H.recipe_settings()
    a = align_enhanced(c["L"], c["keyed"], settings)
    assert bool(a.refused) is False

    back = np.asarray(map_mask_back(key_mask(c["keyed"], settings), a))

    assert back.shape == c["L"].shape
    assert back.min() >= 0 and back.max() <= 1
    level = 1 - (settings["key_lo"] + settings["key_hi"]) / 2
    cov = H.covered(c["L"].shape, c["matrix"], c["keyed"].shape)
    assert H.iou((back > 0.5) & cov, (c["mask"] > level) & cov) >= 0.94


def test_f30_key_mask_mapped_back_overlaps_the_true_figure_097_small_original():
    from portraits.imaging.align import align_enhanced, key_mask
    from portraits.imaging.blend import map_mask_back

    settings = H.recipe_settings()
    rgb, figure, _face = M.synthetic_original(500, 400)
    grey = M.to_grey(rgb)
    copy, _fig_copy, matrix = M.make_copy(grey, figure)

    a = align_enhanced(grey, copy, settings)
    assert bool(a.refused) is False and float(a.correlation) >= 0.99
    back = np.asarray(map_mask_back(key_mask(copy, settings), a))

    assert back.shape == grey.shape
    cov = H.covered(grey.shape, matrix, copy.shape)
    assert H.iou((back > 0.5) & cov, (figure > 0.5) & cov) >= 0.97


def test_f30_key_mask_mapped_back_through_the_working_region_overlaps_097_4000x5000_original():
    from portraits.imaging.align import align_enhanced, key_mask
    from portraits.imaging.blend import map_mask_back
    from portraits.imaging.crop import working_region

    settings = H.recipe_settings()
    rgb, figure, face = M.synthetic_original(5000, 4000)
    original_u8 = np.round(rgb * 255).astype(np.uint8)
    del rgb
    crop = H.crop_transform(face, settings)

    region = working_region(original_u8, crop, MAX_WORKING_PX)
    rimg = np.asarray(region.image)
    rh, rw = rimg.shape[:2]
    ox, oy = (float(v) for v in region.offset)
    scale = float(region.scale)
    assert max(rh, rw) <= MAX_WORKING_PX and scale < 1  # it is a reduced working region

    # The copy is made from the region (as the local chain makes it), at 1.5x to keep the test
    # light; the region's true figure is the original's, cut and reduced the same way.
    rgrey = M.to_grey(rimg.astype(np.float32) / 255)
    to_region = np.array([[scale, 0, -scale * ox], [0, scale, -scale * oy]], np.float64)
    rfigure = cv2.warpAffine(figure, to_region, (rw, rh), flags=cv2.INTER_LINEAR)
    copy, _fig_copy, matrix = M.make_copy(rgrey, rfigure, scale=1.5)

    a = align_enhanced(rgrey, copy, settings)
    assert bool(a.refused) is False and float(a.correlation) >= 0.99
    assert tuple(a.grey_shape) == (rh, rw)

    back = np.asarray(
        map_mask_back(key_mask(copy, settings), a, region, original_shape=figure.shape)
    )

    assert back.shape == figure.shape
    assert back.min() >= 0 and back.max() <= 1
    # judged where the copy shows the original: the region's footprint, less the strip the
    # synthetic shift pushes out (the original -> copy map is the copy's map after the region's)
    whole = np.asarray(matrix, np.float64) @ np.vstack([to_region, [0, 0, 1]])
    cov = H.covered(figure.shape, whole, copy.shape)
    assert cov.sum() > 0.2 * figure.size
    assert H.iou((back > 0.5) & cov, (figure > 0.5) & cov) >= 0.97
    # and next to nothing is placed outside it (only the thin strips at its edges)
    assert (back[~cov] > 0.5).sum() <= 0.01 * (back > 0.5).sum()
