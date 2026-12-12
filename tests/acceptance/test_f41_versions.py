"""F-41 acceptance, part 1: the black-and-white version and the 500 px copies (STY-08, STY-09).

What it covers, one test per card check (the whole recipe is in `test_f41_render.py`):
- `bw-1000` passes `check_bw`: visible pixels are grey, the corners are transparent, and it's
  opaque wherever the master shows; STY-08's layout (white dots inside the figure, black
  elsewhere, the gap and line black, transparent beyond the line's outer edge);
- a version with a coloured pixel or a hole is refused, naming it (the card's failure example),
  and the checker changes nothing;
- both 500 px copies pass their checkers, made by area averaging with premultiplied alpha.

Shapes fixed here (the card names the functions; where it's silent, the plainest form):

`src/portraits/imaging/versions.py` (the prototype's `bw_version`, `small` and `check_bw`, moved)
- `bw_version(layers, settings) -> ndarray`: N x N x 4 uint8 RGBA, option C (D-39).
  - `layers`: a Mapping with the master's four layers, as F-15's `Master.layers` (and the
    prototype's `info["layers"]`) give them: `dots`, `figure`, `ring` (N x N, 0..1) and `dist`
    (each pixel's distance outside the figure, px);
  - reads `settings["outline_gap_px"]`, `settings["outline_width_px"]` and `settings["bw_edge"]`;
  - equals the prototype's `bw_version` on the same layers within 1 level per channel.
- `small(rgba, settings) -> ndarray`: `settings["small_px"]` square, 8-bit RGBA, area averaging
  with premultiplied alpha; fully transparent pixels carry no colour (RGB 0).
- `check_bw(rgba, master=None) -> list[str]`: the problems found, empty when it passes; it changes
  nothing in its arguments. The tests fix these words in the problems: "grey" for a visible pixel
  that isn't grey (R = G = B), "corner" for a visible top corner, "opaque" for a pixel that isn't
  fully opaque where the master shows (given `master`; the prototype's measure: over 0.1% of the
  master's footprint, eroded by one pixel), "size" for an array that isn't square RGBA.
  (STY-08's *Verify* line says `check_bw` sits in `imaging/checks.py`; the card puts it in
  `imaging/versions.py`, F-41's own file, and the tests import it from there.)

`settings` is a Mapping of the recipe's snake_case names (F-51's recipe block), read with
`settings[...]`, as in F-13's, F-14's and F-15's tests: the tests pass a plain dict of recipe
0.5.0's values read from `prototype/recipe.py` in place; a changed value changes the result.

The white master's checker is F-15's `portraits.imaging.checks.check_master(rgba, size=1000)` as
F-15's locked tests fix it. The masters and layers these tests feed in are the prototype's own,
made from the examples' fixtures (`tests/fixtures/f41/f41_helpers.py`), so this file needs no other
card's code beyond `check_master`. Nothing is written; no network.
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


def _versions():
    from portraits.imaging import versions

    return versions


def _check_master(*args, **kwargs):
    from portraits.imaging.checks import check_master

    return check_master(*args, **kwargs)


def _bw(tid: str) -> tuple[np.ndarray, np.ndarray, dict]:
    """(bw-1000 by the package, the prototype's master, its layers) for one example."""
    master, layers = H.prototype_master(tid)
    bw = _versions().bw_version(layers, H.settings())
    return np.asarray(bw), master, layers


# ---------- bw-1000 passes check_bw ----------


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f41_bw_1000_passes_check_bw_grey_corners_transparent_opaque_where_the_master_shows(tid):
    bw, master, layers = _bw(tid)
    assert bw.shape == (N, N, 4) and bw.dtype == np.uint8
    assert _versions().check_bw(bw, master) == []

    visible = bw[..., 3] > 0
    rgb = bw[..., :3][visible].astype(int)
    assert (rgb[:, 0] == rgb[:, 1]).all() and (rgb[:, 1] == rgb[:, 2]).all()
    assert bw[0, 0, 3] == 0 and bw[0, N - 1, 3] == 0
    shows = H.master_shows(master)
    assert (bw[..., 3][shows] == 255).mean() >= 0.999


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f41_bw_version_is_option_c_made_from_the_masters_layers(tid):
    bw, _, layers = _bw(tid)
    s = H.settings()
    fig = np.asarray(layers["figure"], np.float64)
    dots = np.asarray(layers["dots"], np.float64)
    ring = np.asarray(layers["ring"], np.float64)
    dist = np.asarray(layers["dist"], np.float64)
    value = bw[..., 0].astype(np.float64) / 255
    alpha = bw[..., 3].astype(np.float64) / 255

    inside = fig > 0.99
    # inside the figure: white where the master has dots, black everywhere else
    np.testing.assert_allclose(value[inside], dots[inside], atol=1 / 255 + 1e-6)
    assert (alpha[inside] == 1).all()
    # the gap and the line are black and opaque (option C)
    edge = s["outline_gap_px"] + s["outline_width_px"]
    line = (ring > 0.99) & (fig == 0) & (dist <= edge - 0.5)  # not the soft outer half pixel
    assert line.any()
    assert (bw[..., :3][line] == 0).all() and (bw[..., 3][line] == 255).all()
    # transparent beyond the line's outer edge (gap 2 + width 6 px, plus the soft half pixel)
    beyond = dist > edge + 1.0
    assert (bw[..., 3][beyond] == 0).all()
    assert (bw[..., :3][bw[..., 3] == 0] == 0).all(), "a transparent pixel carries colour"

    # the prototype's bw_version on the same layers
    want = H.prototype().bw_version(layers, s)
    np.testing.assert_allclose(bw.astype(int), want.astype(int), atol=1)


def test_f41_bw_version_reads_its_settings():
    """`bw_edge` comes from settings: "white" keeps the line white (option A), as the prototype."""
    _, layers = H.prototype_master("ernest-holmes")
    s = H.settings(bw_edge="white")
    got = np.asarray(_versions().bw_version(layers, s))
    want = H.prototype().bw_version(layers, s)
    np.testing.assert_allclose(got.astype(int), want.astype(int), atol=1)
    line = (np.asarray(layers["ring"]) > 0.99) & (np.asarray(layers["figure"]) == 0)
    assert (got[..., 0][line] == 255).all()


# ---------- a coloured pixel or a hole is refused, naming it ----------


def test_f41_check_bw_refuses_a_coloured_pixel_naming_it():
    bw, master, _ = _bw("charles-fillmore")
    ys, xs = np.nonzero(bw[..., 3] == 255)
    i = len(ys) // 2
    bw[ys[i], xs[i], :3] = (255, 254, 255)
    before, master_before = bw.copy(), master.copy()

    problems = _versions().check_bw(bw, master)

    assert problems and any("grey" in p for p in problems), problems
    np.testing.assert_array_equal(bw, before)
    np.testing.assert_array_equal(master, master_before)


def test_f41_check_bw_refuses_a_hole_where_the_master_shows_naming_it():
    bw, master, _ = _bw("emilie-cady")
    shows = H.master_shows(master)
    ys, xs = np.nonzero(shows)
    cy, cx = int(np.median(ys)), int(np.median(xs))
    bw[cy - 40 : cy + 40, cx - 40 : cx + 40, 3] = 0  # transparent in the middle of the figure
    bw[bw[..., 3] == 0, :3] = 0
    assert shows[cy - 40 : cy + 40, cx - 40 : cx + 40].sum() > 0.001 * shows.sum()
    before = bw.copy()

    problems = _versions().check_bw(bw, master)

    assert problems and any("opaque" in p for p in problems), problems
    np.testing.assert_array_equal(bw, before)


def test_f41_check_bw_refuses_a_visible_top_corner_naming_it():
    for x in (0, N - 1):
        bw, master, _ = _bw("ernest-holmes")
        bw[0, x] = (0, 0, 0, 60)
        problems = _versions().check_bw(bw, master)
        assert problems and any("corner" in p for p in problems), (x, problems)


def test_f41_check_bw_refuses_an_array_that_isnt_square_rgba():
    bw, _, _ = _bw("charles-fillmore")
    for bad in (bw[:999], bw[..., :3]):
        problems = _versions().check_bw(bad)
        assert problems and any("size" in p for p in problems), (bad.shape, problems)


# ---------- the 500 px copies ----------


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f41_both_500_px_copies_pass_their_checkers_made_by_area_averaging_with_premultiplied_alpha(
    tid,
):
    bw, master, _ = _bw(tid)
    v = _versions()
    s = H.settings()
    master_before, bw_before = master.copy(), bw.copy()

    white_500 = np.asarray(v.small(master, s))
    bw_500 = np.asarray(v.small(bw, s))

    for im in (white_500, bw_500):
        assert im.shape == (SMALL, SMALL, 4) and im.dtype == np.uint8
    assert _check_master(white_500, size=SMALL) == []
    assert v.check_bw(bw_500, white_500) == []
    np.testing.assert_allclose(
        white_500.astype(int), H.premultiplied_area_small(master, SMALL).astype(int), atol=1
    )
    np.testing.assert_allclose(
        bw_500.astype(int), H.premultiplied_area_small(bw, SMALL).astype(int), atol=1
    )
    np.testing.assert_array_equal(master, master_before)
    np.testing.assert_array_equal(bw, bw_before)


def test_f41_small_premultiplies_so_transparent_pixels_dont_darken_white_edges():
    """Half the pixels opaque white, half transparent (carrying no colour, as in the master):
    averaged without premultiplying, the small copy would turn grey and fail STY-06."""
    rgba = np.zeros((N, N, 4), np.uint8)
    rgba[::2, :, :] = 255  # every other row opaque white
    rgba[0, :] = 0  # keep the top corners transparent
    rgba[1, :] = 0

    got = np.asarray(_versions().small(rgba, H.settings()))

    visible = got[..., 3] > 0
    assert visible.any()
    assert (got[..., :3][visible] == 255).all()
    assert np.abs(got[..., 3][2:].astype(int) - 128).max() <= 1
    assert _check_master(got, size=SMALL) == []


def test_f41_small_reads_its_size_from_settings():
    master, _ = H.prototype_master("emilie-cady")
    got = np.asarray(_versions().small(master, H.settings(small_px=250)))
    assert got.shape == (250, 250, 4)
    np.testing.assert_allclose(
        got.astype(int), H.premultiplied_area_small(master, 250).astype(int), atol=1
    )
