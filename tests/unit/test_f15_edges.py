"""F-15 builder's unit tests: edge cases of the mask, outline, master check and limits."""

from __future__ import annotations

import numpy as np

from portraits.imaging.checks import check_cutout_limits, check_master
from portraits.imaging.mask import smooth_mask
from portraits.imaging.outline import draw_outline

S = {
    "mask_smooth_px": 9,
    "body_smooth_px": 28,
    "body_blend_px": 120,
    "supersample": 4,
    "outline_gap_px": 2,
    "outline_width_px": 6,
}


def _block(n=200):
    m = np.zeros((n, n), np.float32)
    m[60:, 50:150] = 1
    return m


def test_f15_an_empty_mask_smooths_to_empty_and_draws_no_line():
    empty = np.zeros((100, 100), np.float32)
    fig = smooth_mask(empty, S, chin_y=50.0)
    assert fig.dtype == np.uint8 and not fig.any()
    assert not draw_outline(fig, S).any()


def test_f15_a_uint8_mask_of_0_and_255_is_read_like_0_and_1():
    m = _block()
    a = smooth_mask(m, S, chin_y=120.0)
    b = smooth_mask((m * 255).astype(np.uint8), S, chin_y=120.0)
    np.testing.assert_array_equal(a, b)


def test_f15_without_stronger_body_smoothing_the_chin_changes_nothing():
    s = dict(S, body_smooth_px=9)
    m = _block()
    np.testing.assert_array_equal(smooth_mask(m, s, chin_y=100.0), smooth_mask(m, s))


def test_f15_check_master_passes_an_empty_master_and_names_no_problem():
    assert check_master(np.zeros((40, 40, 4), np.uint8), size=40) == []


def test_f15_check_master_reports_colour_and_corner_together():
    rgba = np.zeros((40, 40, 4), np.uint8)
    rgba[0, 0] = (10, 10, 10, 255)
    problems = check_master(rgba, size=40)
    assert len(problems) == 2
    assert any("white" in p for p in problems) and any("corner" in p for p in problems)


def test_f15_an_empty_cut_out_is_refused_without_dividing_by_zero():
    result = check_cutout_limits(np.zeros((100, 100), np.float32), face_box=[10, 10, 20, 20])
    assert result.ok is False
    assert result.failed == ["fill", "largest_piece", "face_box", "bottom_edge"]
    assert result.measures["largest_piece"] == 0.0


def test_f15_a_face_box_wholly_outside_the_square_measures_zero():
    m = np.zeros((100, 100), np.float32)
    m[40:, 20:80] = 1
    result = check_cutout_limits(m, face_box=[200, 200, 300, 300])
    assert result.measures["face_box"] == 0.0
    assert "face_box" in result.failed


def test_f15_the_fill_limits_are_inclusive():
    m = np.zeros((100, 100), np.float32)
    m[65:, :] = 1  # exactly 0.35
    assert "fill" not in check_cutout_limits(m).failed
    m = np.zeros((100, 100), np.float32)
    m[20:, :] = 1  # exactly 0.80
    assert "fill" not in check_cutout_limits(m).failed
