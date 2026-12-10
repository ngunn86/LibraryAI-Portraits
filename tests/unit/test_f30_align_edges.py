"""F-30 builder's unit tests: same map as the prototype, error paths, figure_mask over the key."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from portraits.imaging.align import Alignment, align_enhanced, key_mask, local_drift
from portraits.imaging.blend import blend_enhanced, copy_in_frame, map_mask_back
from portraits.imaging.crop import Region

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f30"


def _helpers():
    spec = importlib.util.spec_from_file_location("f30_helpers", _FIXTURES / "f30_helpers.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _helpers()
M = H.copies()


@pytest.fixture(scope="module")
def small():
    rgb, figure, face = M.synthetic_original(300, 240)
    grey = M.to_grey(rgb)
    copy, fig_copy, matrix = M.make_copy(grey, figure, scale=2.0)
    return grey, figure, face, copy, fig_copy, matrix


def test_f30_same_map_and_correlation_as_the_prototype(small):
    grey, _figure, _face, copy, _fig, _matrix = small
    s = H.recipe_settings()
    a = align_enhanced(grey, copy, s)
    want_a, want_cc, _eg, _em = H.prototype().align_enhanced(grey, copy, s)
    assert a.refused is False
    assert a.correlation == pytest.approx(want_cc, abs=1e-6)
    np.testing.assert_allclose(np.asarray(a.matrix), want_a, rtol=0, atol=1e-6)


def test_f30_non_square_copy_size_is_mapped_per_axis(small):
    """A copy rescaled differently across and down (an edit model's own aspect) still aligns."""
    import cv2

    grey, figure, _face, copy, _fig, matrix = small
    hh, ww = copy.shape[:2]
    stretched = cv2.resize(copy, (int(ww * 1.1), hh), interpolation=cv2.INTER_CUBIC)
    a = align_enhanced(grey, np.clip(stretched, 0, 1), H.recipe_settings())
    assert a.refused is False and a.correlation >= 0.99
    want = np.diag([int(ww * 1.1) / ww, 1.0, 1.0]) @ matrix
    pts = np.array([[120.0, 100.0], [100.0, 200.0]])
    assert np.abs(M.map_points(a.matrix, pts) - M.map_points(want, pts)).max() <= 2.0


def test_f30_figure_mask_is_used_instead_of_the_green(small):
    grey, _figure, _face, copy, fig, _matrix = small
    green = np.zeros_like(copy)
    green[..., 1] = 1.0  # all green: no key, but the given figure is the real one
    f = fig[..., None]
    plain = (copy * f + np.dstack([M.to_grey(copy)] * 3) * (1 - f)).astype(np.float32)
    assert align_enhanced(grey, green, H.recipe_settings()).refused is True
    a = align_enhanced(grey, plain, H.recipe_settings(), figure_mask=fig)
    assert a.refused is False


def test_f30_an_empty_figure_mask_is_refused(small):
    grey, _figure, _face, copy, fig, _matrix = small
    a = align_enhanced(grey, copy, H.recipe_settings(), figure_mask=np.zeros_like(fig))
    assert a.refused is True and a.matrix is None and a.correlation == 0.0
    assert "figure" in a.reason


def test_f30_key_mask_takes_float64_and_returns_float32():
    rgb = np.zeros((4, 4, 3), np.float64)
    rgb[0, 0] = (0, 1, 0)
    rgb[1, 1] = (0.5, 0.5, 0.5)
    out = key_mask(rgb, H.recipe_settings())
    assert out.dtype == np.float32
    assert out[0, 0] == 0.0 and out[1, 1] == 1.0


def test_f30_without_a_matrix_drift_and_map_back_raise():
    a = Alignment(None, 0.0, True, "refused", (10, 10))
    with pytest.raises(ValueError):
        local_drift(
            np.zeros((10, 10), np.float32),
            np.zeros((20, 20)),
            a,
            [0, 0, 9, 9],
            1.0,
            H.recipe_settings(),
        )
    with pytest.raises(ValueError):
        map_mask_back(np.ones((20, 20), np.float32), a)


def test_f30_map_back_with_a_region_needs_the_original_shape():
    a = Alignment(np.eye(3), 1.0, False, None, (10, 10))
    region = Region(np.zeros((10, 10, 3), np.uint8), (5.0, 5.0), 0.5)
    with pytest.raises(ValueError):
        map_mask_back(np.ones((10, 10), np.float32), a, region)
    out = map_mask_back(np.ones((10, 10), np.float32), a, region, original_shape=(40, 40))
    assert out.shape == (40, 40)
    # original (5..24) lands inside the 10 x 10 region and copy; beyond it, nothing
    assert out[10, 10] == 1.0 and out[35, 35] == 0.0 and out[0, 0] == 0.0


def test_f30_blend_takes_float64_and_returns_float32():
    a = np.full((3, 3), 0.2)
    b = np.full((3, 3), 0.6)
    out = blend_enhanced(a, b, 0.5)
    assert out.dtype == np.float32
    np.testing.assert_allclose(out, 0.4, atol=1e-6)


def test_f30_copy_in_frame_matches_the_prototypes_sampling_and_blur(small):
    grey, _figure, face, copy, _fig, _matrix = small
    s = H.recipe_settings()
    a = align_enhanced(grey, copy, s)
    crop = H.crop_transform(face, s)
    before = copy.copy()

    got = copy_in_frame(copy, a, crop, s)

    np.testing.assert_array_equal(copy, before)
    want = H.copy_in_frame(copy, a.matrix, crop, s)
    assert got.shape == (s["size_px"], s["size_px"]) and got.dtype == np.float32
    np.testing.assert_allclose(got, want, rtol=0, atol=1e-6)
    # the blur is read from settings
    other = copy_in_frame(copy, a, crop, H.recipe_settings(edge_blur_cells=0.1))
    assert np.abs(other - got).max() > 0.01


def test_f30_copy_in_frame_needs_a_matrix():
    a = Alignment(None, 0.0, True, "refused", (10, 10))
    with pytest.raises(ValueError):
        copy_in_frame(np.zeros((20, 20, 3), np.float32), a, np.eye(2, 3), H.recipe_settings())


def test_f30_a_figure_mask_not_the_copys_size_is_refused(small):
    grey, _figure, _face, copy, fig, _matrix = small
    a = align_enhanced(grey, copy, H.recipe_settings(), figure_mask=fig[:-1])
    assert a.refused is True and a.matrix is None and "figure_mask" in a.reason
