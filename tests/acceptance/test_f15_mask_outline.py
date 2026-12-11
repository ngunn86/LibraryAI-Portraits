"""F-15 acceptance: the figure mask and the code outline (STY-02, PIP-07).

Covers the card's first check (the line is one connected piece, 6 +/- 1 px wide, starting
2 +/- 1 px outside the figure, and runs off the bottom where the shoulders leave the square) and
the smoothing half of its fourth (smoothing keeps only the largest piece). Head and shoulders are
smoothed differently (PIP-07), and both functions match the prototype's on the examples.

Shapes fixed here (the card names the functions; where it's silent, the plainest form):

- `portraits.imaging.mask.smooth_mask(mask, settings, chin_y=None) -> ndarray`
  - `mask`: H x W float (or uint8), the cut-out in the frame; `> 0.5` is the figure. It is not
    changed.
  - `settings`: a Mapping of the recipe's snake_case names (F-51's recipe block); these tests pass
    a plain dict of recipe 0.5.0's values read from `prototype/recipe.py`, as F-14's do. Uses
    `mask_smooth_px`, `body_smooth_px` and `body_blend_px`.
  - `chin_y`: the chin's row in the frame, or `None` (head smoothing everywhere). Rows at or above
    `chin_y` get the head's smoothing; below it the shoulders' blends in over `body_blend_px`.
  - returns the smoothed figure, H x W, values 0 and 1 only (uint8 or bool): largest 8-connected
    piece only, holes filled, as the prototype's `smooth_mask`.
- `portraits.imaging.outline.draw_outline(mask, settings) -> ndarray`
  - `mask`: the smoothed figure (`smooth_mask`'s output), N x N, `> 0.5` is the figure;
  - returns the line's alpha, N x N float in 0..1, anti-aliased: the band more than
    `outline_gap_px` (2) and at most `outline_gap_px + outline_width_px` (8) px outside the
    figure, measured on the `supersample`d figure, as the `ring` layer of the prototype's
    `make_master`. It is not clipped to anything but the square, so where the figure leaves the
    square the line runs off with it.

How the line is measured: `d` is the distance of each pixel outside the figure to it at 1,000 px
(`cv2.distanceTransform`, DIST_L2, mask 5), about half a pixel more than the supersampled distance.
A line starting 2 +/- 1 px out and 6 +/- 1 px wide then covers every pixel with 3.5 <= d <= 6.5,
none with d <= 1.5 and none with d > 10.5.

Note on "one connected piece": the examples' figures run off the top of the automatic crop
(Fillmore, Holmes) and Holmes's off the left side, so their lines are cut there by the square's
edge. The tests check one piece on a synthetic figure that leaves the square only at the bottom,
and, on the examples, that the line breaks only at the square's edge (every piece reaches it).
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


def _smooth_mask(*args, **kwargs):
    from portraits.imaging.mask import smooth_mask

    return np.asarray(smooth_mask(*args, **kwargs))


def _draw_outline(*args, **kwargs):
    from portraits.imaging.outline import draw_outline

    return np.asarray(draw_outline(*args, **kwargs), np.float64)


def _assert_line_geometry(ring: np.ndarray, figure: np.ndarray) -> None:
    d = H.dist_outside(figure)
    on = ring > 0.5
    band = (d >= 3.5) & (d <= 6.5)
    assert band.any()
    assert on[band].mean() >= 0.995, f"the line misses {1 - on[band].mean():.2%} of 3.5..6.5 px out"
    gap = (d > 0) & (d <= 1.5)
    assert on[gap].mean() <= 0.005, "the line starts less than 1 px outside the figure"
    assert not on[d > 10.5].any(), "the line reaches more than 9 px outside the figure"
    assert not on[d == 0].any(), "the line is drawn inside the figure"
    assert ring.min() >= 0.0 and ring.max() <= 1.0


def _assert_runs_off_the_bottom(ring: np.ndarray, figure: np.ndarray) -> int:
    """Beside the figure's bottom run, the line meets the bottom edge; under it, no line."""
    fig_row = np.flatnonzero(np.asarray(figure)[-1] > 0.5)
    assert fig_row.size, "the figure doesn't reach the bottom edge"
    last = ring[-1]
    assert (last[fig_row] <= 0.5).all(), "the line closes along the bottom under the figure"
    a, b = int(fig_row[0]), int(fig_row[-1])
    sides = 0
    if a >= 9:
        assert (last[a - 6 : a - 3 + 1] > 0.5).all(), "the line stops short of the bottom (left)"
        sides += 1
    if b <= N - 10:
        assert (last[b + 3 : b + 6 + 1] > 0.5).all(), "the line stops short of the bottom (right)"
        sides += 1
    return sides


# ---------- the line (STY-02, PIP-07) ----------


def test_f15_the_line_is_one_connected_piece_6_px_wide_2_px_outside_and_runs_off_the_bottom():
    s = H.settings()
    fig = _smooth_mask(H.head_and_shoulders(), s, chin_y=640.0)
    ring = _draw_outline(fig, s)
    assert ring.shape == (N, N)

    parts = H.pieces(ring > 0.5)
    assert len(parts) == 1, f"the line is in {len(parts)} pieces"
    _assert_line_geometry(ring, fig)
    assert _assert_runs_off_the_bottom(ring, fig) == 2


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f15_on_the_examples_the_line_keeps_its_width_and_gap_and_breaks_only_at_the_edge(tid):
    s = H.settings()
    fig = H.prototype_smooth(tid)
    ring = _draw_outline(fig, s)

    _assert_line_geometry(ring, fig)
    assert _assert_runs_off_the_bottom(ring, fig) >= 1
    parts = H.pieces(ring > 0.5)
    assert parts
    floating = [p for p in parts if not H.touches_border(p["box"])]
    assert not floating, f"pieces of the line that don't reach the square's edge: {floating}"


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f15_draw_outline_matches_the_prototypes_line(tid):
    s = H.settings()
    _, layers = H.prototype_master(tid)
    fig = H.prototype_smooth(tid)
    ring = _draw_outline(fig, s)
    diff = np.abs(ring - layers["ring"])
    assert diff.mean() <= 0.002
    assert ((ring > 0.5) != (layers["ring"] > 0.5)).mean() <= 0.0005


def test_f15_the_line_follows_the_gap_and_width_settings():
    s = H.settings(outline_gap_px=5, outline_width_px=10)
    fig = _smooth_mask(H.head_and_shoulders(), s, chin_y=640.0)
    ring = _draw_outline(fig, s)
    d = H.dist_outside(fig)
    on = ring > 0.5
    assert on[(d >= 6.5) & (d <= 14.5)].mean() >= 0.995
    assert on[(d > 0) & (d <= 4.5)].mean() <= 0.005
    assert not on[d > 16.5].any()


# ---------- the mask (PIP-07) ----------


def test_f15_smoothing_keeps_only_the_largest_piece_and_fills_holes():
    s = H.settings()
    raw = H.with_fragment(H.head_and_shoulders())
    raw[700:740, 480:520] = 0.0  # a hole in the neck
    before = raw.copy()

    fig = _smooth_mask(raw, s, chin_y=640.0)

    np.testing.assert_array_equal(raw, before)  # the input is not changed
    assert fig.shape == (N, N)
    assert set(np.unique(fig.astype(np.uint8))) <= {0, 1}
    assert len(H.pieces(fig)) == 1
    assert not fig[30:200, 30:200].any(), "the floating fragment survived smoothing"
    assert fig[700:740, 480:520].all(), "the hole wasn't filled"


def test_f15_the_head_is_smoothed_gently_and_the_shoulders_harder():
    s = H.settings()
    chin = 600.0
    raw = H.bumpy(H.head_and_shoulders(), period=40)

    head_only = _smooth_mask(raw, s, chin_y=None)
    both = _smooth_mask(raw, s, chin_y=chin)

    # At and above the chin, the head's smoothing alone.
    np.testing.assert_array_equal(both[: int(chin)], head_only[: int(chin)])
    # The head keeps some of its ragged outline (the hair's overall shape)...
    head_ripple = H.left_edge_ripple(both, 200, 520, 40)
    assert head_ripple >= 0.3 * H.left_edge_ripple(raw, 200, 520, 40)
    # ...while below the chin's blend the shoulders become a clean curve.
    shoulders = H.left_edge_ripple(both, 760, 980, 40)
    assert shoulders <= 0.3 * H.left_edge_ripple(head_only, 760, 980, 40)
    assert shoulders <= 0.25 * head_ripple


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f15_smooth_mask_matches_the_prototype_on_the_examples(tid):
    s = H.settings()
    f = H.example_frame(tid)
    ours = _smooth_mask(f["mask"], s, chin_y=f["chin_y"]).astype(bool)
    ref = H.prototype_smooth(tid).astype(bool)
    assert (ours != ref).mean() <= 0.0005
