"""F-15 acceptance: the cut-out sanity limits (PIP-19).

Covers the card's third check (the three examples pass PIP-19's limits; fixtures with a floating
fragment, a figure cut off above the shoulders and a full square are each refused, naming the
limit), its fourth (the 98% piece share is measured on the raw cut-out before smoothing;
smoothing still keeps only the largest piece, and the fragment fixture is refused all the same)
and the card's failure example.

Shapes fixed here (the card names `check_cutout_limits(raw_mask) -> LimitResult`; the rest is the
plainest form that lets it measure PIP-19 as written):

- `portraits.imaging.checks.check_cutout_limits(raw_mask, *, figure=None, face_box=None)`
  `-> LimitResult`
  - `raw_mask`: the raw cut-out in the 1,000 px frame, before smoothing (H x W float or uint8;
    `> 0.5` is the figure). The largest-piece share is measured on it (8-connected pieces).
  - `figure`: the smoothed figure in the same frame (`smooth_mask`'s output, or a master's
    `layers["figure"]`; `> 0.5` is the figure). The other three limits are measured on it; when
    it's `None`, they are measured on `raw_mask` itself.
  - `face_box`: `[x0, y0, x1, y1]` in the frame's pixels, or `None` (the face-box limit is then
    not checked, and its measure is `None`).
  - It changes none of its inputs. It takes no settings: PIP-19's numbers are fixed limits, not
    recipe settings (F-51's recipe block holds only the prototype's `SETTINGS`).
- `LimitResult` (defined in `checks.py`, read by attribute):
  - `ok`: `True` when no limit is broken;
  - `failed`: list of the broken limits' names, in this order and spelling: `"fill"`,
    `"largest_piece"`, `"face_box"`, `"bottom_edge"`;
  - `measures`: dict with the same four keys:
    - `fill`: the figure's share of the square (limit: 0.35 to 0.80 inclusive);
    - `largest_piece`: the raw cut-out's largest piece's share of it (limit: at least 0.98);
    - `face_box`: the share of the face box (clipped to the square) inside the figure, or `None`
      (limit, proposed here since PIP-19 gives no number: at least 0.90; the examples measure
      0.96 to 0.98);
    - `bottom_edge`: the share of the bottom row inside the figure (limit: at least 0.40).

The examples are measured in the automatic crop, from the prototype's frame inputs (fills 0.48 to
0.63, bottom edges 0.65 to 0.94, largest pieces at least 0.995).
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


def _limits(*args, **kwargs):
    from portraits.imaging.checks import check_cutout_limits

    return check_cutout_limits(*args, **kwargs)


def _smooth(mask, chin_y=640.0):
    from portraits.imaging.mask import smooth_mask

    return np.asarray(smooth_mask(mask, H.settings(), chin_y=chin_y))


def _assert_refused(result, limit: str) -> None:
    assert result.ok is False
    assert list(result.failed) == [limit], result.failed


# ---------- the examples pass ----------


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f15_the_three_examples_pass_pip19s_limits(tid):
    f = H.example_frame(tid)
    figure = _smooth(f["mask"], chin_y=f["chin_y"])
    result = _limits(f["mask"], figure=figure, face_box=f["face_box"])
    assert result.ok is True, (result.failed, result.measures)
    assert list(result.failed) == []
    m = result.measures
    assert set(m) == set(H.LIMITS)
    assert 0.35 <= m["fill"] <= 0.80
    assert m["largest_piece"] >= 0.98
    assert m["face_box"] >= 0.90
    assert m["bottom_edge"] >= 0.40


def test_f15_the_synthetic_head_and_shoulders_passes():
    raw = H.head_and_shoulders()
    result = _limits(raw, figure=_smooth(raw), face_box=H.FACE_BOX)
    assert result.ok is True, (result.failed, result.measures)
    assert result.measures["largest_piece"] == pytest.approx(1.0)
    assert result.measures["face_box"] == pytest.approx(1.0)


# ---------- the refusals, each naming its limit ----------


def test_f15_a_mask_with_a_floating_fragment_is_refused_naming_the_largest_piece_limit():
    raw = H.with_fragment(H.head_and_shoulders())
    before = raw.copy()
    result = _limits(raw, face_box=H.FACE_BOX)
    _assert_refused(result, "largest_piece")
    assert result.measures["largest_piece"] < 0.98
    np.testing.assert_array_equal(raw, before)


def test_f15_a_figure_cut_off_above_the_shoulders_is_refused_naming_the_bottom_edge_limit():
    raw = H.head_only()
    result = _limits(raw, figure=_smooth(raw), face_box=[380.0, 300.0, 620.0, 600.0])
    _assert_refused(result, "bottom_edge")
    assert result.measures["bottom_edge"] == pytest.approx(0.0)


def test_f15_a_full_square_is_refused_naming_the_fill_limit():
    raw = H.full_square()
    result = _limits(raw, figure=raw.copy(), face_box=H.FACE_BOX)
    _assert_refused(result, "fill")
    assert result.measures["fill"] == pytest.approx(1.0)


def test_f15_a_face_box_mostly_outside_the_figure_is_refused_naming_the_face_box_limit():
    raw = H.head_and_shoulders()
    result = _limits(raw, figure=_smooth(raw), face_box=[0.0, 0.0, 300.0, 300.0])
    _assert_refused(result, "face_box")
    assert result.measures["face_box"] < 0.5


def test_f15_without_a_face_box_that_limit_is_not_checked():
    raw = H.head_and_shoulders()
    result = _limits(raw, figure=_smooth(raw))
    assert result.ok is True
    assert result.measures["face_box"] is None


@pytest.mark.parametrize(
    ("limit", "fails", "passes"),
    [
        # a 600 px wide block from row t to the bottom: fill = 0.6 * (1000 - t) / 1000
        ("fill", 433, 400),
        # a full-width band (rows 300..700) on a stem of the given width to the bottom
        ("bottom_edge", 380, 420),
        # a fragment of the given side beside a 600 x 600 block (360,000 px): share 0.972 / 0.990
        ("largest_piece", 103, 60),
    ],
)
def test_f15_each_limit_is_drawn_where_pip19_puts_it(limit, fails, passes):
    def shape(v):
        m = np.zeros((N, N), np.float32)
        if limit == "fill":
            m[v:, 200:800] = 1
        elif limit == "bottom_edge":
            m[300:700, :] = 1
            m[700:, 500 - v // 2 : 500 - v // 2 + v] = 1
        else:
            m[400:, 200:800] = 1
            m[10 : 10 + v, 10 : 10 + v] = 1
        return m

    bad, good = _limits(shape(fails)), _limits(shape(passes))
    assert limit in bad.failed, (bad.failed, bad.measures)
    assert limit not in good.failed, (good.failed, good.measures)


# ---------- the piece share is measured before smoothing ----------


def test_f15_the_98_percent_share_is_measured_on_the_raw_cut_out_before_smoothing():
    raw = H.with_fragment(H.head_and_shoulders())
    figure = _smooth(raw)

    # Smoothing still keeps only the largest piece: the fragment is gone from the figure...
    assert len(H.pieces(figure)) == 1
    assert not figure[30:200, 30:200].any()
    # ...so measured on the figure the share would be 1.0 and pass,
    assert _limits(figure, face_box=H.FACE_BOX).ok is True
    # but the fixture is refused all the same, on its raw cut-out.
    result = _limits(raw, figure=figure, face_box=H.FACE_BOX)
    _assert_refused(result, "largest_piece")
    assert result.measures["largest_piece"] < 0.98


def test_f15_the_other_limits_are_measured_on_the_smoothed_figure():
    raw = H.head_and_shoulders()
    # The same raw cut-out, judged against a figure that fills the square: the fill comes from
    # the figure, the piece share from the raw cut-out.
    result = _limits(raw, figure=H.full_square(), face_box=H.FACE_BOX)
    _assert_refused(result, "fill")
    assert result.measures["fill"] == pytest.approx(1.0)
    assert result.measures["largest_piece"] == pytest.approx(1.0)
