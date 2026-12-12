"""Batch C3, Neon R2-7 and R2-8: empty cut-outs and degenerate geometry (PIP-04, PIP-06, PIP-19,
PIP-20, PIP-23).

Covers the accepted fixes in `brain/reviews/phases-1-4-round2-triage.md`:

- R2-7: an empty cut-out (an all-zero mask) no longer crashes `tone.tone_to_coverage`: when no
  figure is left to read the face's levels from, the whole picture's tones are used, so
  `render_portrait` finishes and its `limits` (F-15's `check_cutout_limits`) report the empty
  cut-out: `ok` is False and `failed` is `["fill", "largest_piece", "face_box", "bottom_edge"]`.
  `tone_to_coverage` with an empty mask returns a finite coverage of the grey's shape, in 0-1.
- R2-8, Neon's four concrete cases:
  - `crop.crop_transform(face)` raises `ValueError` when the eyes' and the mouth's midpoints are
    at the same place (a zero-size box), instead of returning an infinite scale;
  - `crop.working_region(image, transform, max_working_px, size_px=...)` raises `ValueError`
    when the crop's square falls wholly outside a large picture (an empty cut), instead of
    returning an empty region;
  - a 6000 x 4 (and 4 x 6000) picture goes through `face.find_face` (no face: `NoFaceError`
    without a pre-check box, the box's estimate with one), `same_photo.feature_points` and
    `ops.sift_ransac_inliers` (0 inliers) without an OpenCV error: resized sizes are at least
    1 px;
  - `yunet.run_yunet` on an RGBA picture uses its first three channels: the faces it finds are
    the ones it finds on the RGB picture (the owner's three originals, read through F-39's
    fixtures helper, read-only), whatever the alpha.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

_F39 = Path(__file__).resolve().parents[1] / "fixtures" / "f39" / "f39_helpers.py"


def _f39():
    spec = importlib.util.spec_from_file_location("c3_f39_helpers", _F39)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _face(box):
    from portraits.imaging.face import FaceResult, landmarks_from_box

    return FaceResult(list(map(float, box)), landmarks_from_box(box), None, True, False)


# ---------- R2-7: an empty cut-out ----------


def test_c3_render_portrait_reports_an_empty_cut_out_instead_of_crashing():
    """Neon R2-7: an all-zero mask reaches `check_cutout_limits`, which reports it not ok."""
    from portraits.config import SETTINGS
    from portraits.imaging.recipe import PortraitInput, render_portrait

    rng = np.random.default_rng(7)
    original = rng.integers(60, 200, (300, 240, 3), dtype=np.uint8)
    mask = np.zeros((300, 240), np.float32)
    result = render_portrait(
        PortraitInput(original=original, face=_face([80, 60, 160, 160]), mask=mask), SETTINGS
    )
    assert result.limits.ok is False
    assert result.limits.failed == ["fill", "largest_piece", "face_box", "bottom_edge"]
    assert set(result.images) == {"white-1000", "white-500", "bw-1000", "bw-500"}


def test_c3_tone_to_coverage_with_an_empty_mask_uses_the_whole_pictures_tones():
    """Neon R2-7: no figure pixels left: the levels come from the whole picture, no IndexError."""
    from portraits.config import SETTINGS
    from portraits.imaging.tone import tone_to_coverage

    grey = np.tile(np.linspace(0.1, 0.9, 120, dtype=np.float32), (120, 1))
    cov = tone_to_coverage(
        grey, np.zeros((120, 120), np.float32), [20, 20, 80, 80], 4.0, SETTINGS.recipe
    )
    cov = np.asarray(cov)
    assert cov.shape == grey.shape
    assert np.isfinite(cov).all()
    assert float(cov.min()) >= 0 and float(cov.max()) <= 1
    # the levels follow the picture: dark side less coverage than the light side
    assert float(cov[:, :10].mean()) < float(cov[:, -10:].mean())


# ---------- R2-8: degenerate crop geometry ----------


def test_c3_crop_transform_refuses_a_zero_eye_to_mouth_distance():
    """Neon R2-8: a zero-size face box (eyes and mouth at one point) is a ValueError, not inf."""
    from portraits.imaging.crop import crop_transform

    with pytest.raises(ValueError):
        crop_transform(_face([10, 10, 10, 10]))


def test_c3_working_region_refuses_a_crop_square_wholly_outside_the_picture():
    """Neon R2-8: a large picture whose crop square lies outside it gives no empty region."""
    from portraits.imaging.crop import working_region

    image = np.zeros((300, 300), np.float32)
    transform = np.array([[1, 0, -1000], [0, 1, -1000]], np.float32)  # square at (1000, 1000)
    with pytest.raises(ValueError):
        working_region(image, transform, 100, size_px=50)


# ---------- R2-8: extreme aspect ratios ----------

_STRIPS = [pytest.param((4, 6000), id="6000x4"), pytest.param((6000, 4), id="4x6000")]


@pytest.mark.parametrize("shape", _STRIPS)
def test_c3_find_face_on_a_thin_strip_finds_no_face_without_an_opencv_error(shape):
    """Neon R2-8: `find_face(np.zeros((4, 6000, 3)))` raises NoFaceError, not cv2.error."""
    from portraits.imaging.face import NoFaceError, find_face

    with pytest.raises(NoFaceError):
        find_face(np.zeros((*shape, 3), np.uint8))


@pytest.mark.parametrize("shape", _STRIPS)
def test_c3_find_face_on_a_thin_strip_falls_back_to_the_pre_check_box(shape):
    """Neon R2-8: with a pre-check box, a thin strip gives the box's estimate."""
    from portraits.imaging.face import find_face

    face = find_face(np.zeros((*shape, 3), np.uint8), pre_box=[0, 0, 4, 4])
    assert face.from_pre_box is True
    assert face.box == [0.0, 0.0, 4.0, 4.0]


@pytest.mark.parametrize("shape", _STRIPS)
def test_c3_feature_points_of_a_thin_strip_do_not_crash(shape):
    """Neon R2-8: `feature_points(np.zeros((4, 6000, 3)))` returns, no cv2.error."""
    from portraits.imaging.same_photo import feature_points

    feature_points(np.zeros((*shape, 3), np.uint8))


@pytest.mark.parametrize("shape", _STRIPS)
def test_c3_sift_ransac_inliers_of_thin_strips_are_zero(shape):
    """Neon R2-8: `ops`'s SIFT resize clamps to 1 px; flat strips have no inliers."""
    from portraits.imaging.ops import sift_ransac_inliers

    a = np.zeros(shape, np.uint8)
    assert sift_ransac_inliers(a, a.copy()) == 0


# ---------- R2-8: YuNet on RGBA ----------


@pytest.mark.parametrize("alpha", [255, 0])
@pytest.mark.parametrize("tid", ["charles-fillmore", "emilie-cady", "ernest-holmes"])
def test_c3_run_yunet_on_rgba_finds_the_same_faces_as_on_rgb(tid, alpha):
    """Neon R2-8: YuNet takes an RGBA picture's first three channels, so alpha changes nothing."""
    from portraits.imaging.yunet import run_yunet

    h = _f39()
    rgb = h.original_rgb(tid)
    rgba = np.dstack([rgb, np.full(rgb.shape[:2], alpha, np.uint8)])
    want = run_yunet(rgb, model_path=h.YUNET_FILE)
    got = run_yunet(rgba, model_path=h.YUNET_FILE)
    assert len(got) == len(want) >= 1
    for g, w in zip(got, want, strict=True):
        np.testing.assert_allclose(g.box_xywh, w.box_xywh, rtol=0, atol=0.01)
        np.testing.assert_allclose(g.landmarks, w.landmarks, rtol=0, atol=0.01)
        assert abs(g.score - w.score) <= 1e-4
