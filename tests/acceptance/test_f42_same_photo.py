"""F-42: same photograph or different (the code layers of PIP-20; PIP-15).

Covers the card's checks, one test each, plus its main example (the prototype's 30 doctored
copies are the same photograph) and its failure example (different photographs are never
merged by fingerprint).

Shapes fixed here (the card names the functions; where it is silent, the plainest choice):

Module `portraits.imaging.same_photo` (`prototype/same_photo.py`, moved; it imports nothing
from `prototype/`). An *image* is a NumPy `uint8` array, grey `(H, W)` or RGB `(H, W, 3)`,
possibly a non-contiguous view (a mirrored slice). RGB is turned to grey as the prototype's
`gray8` does: F-39's `grey` (L = 0.299 R + 0.587 G + 0.114 B on rgb / 255), clipped to 0..1,
times 255, truncated to uint8.

- `DEFAULT_SETTINGS`: a read-only Mapping with PIP-20's thresholds,
  `{"same_min_inliers": 40, "diff_max_inliers": 20, "fingerprint_max_bits": 2}`.
  Every `settings` argument below is a Mapping with these three keys (the tests pass
  `dict(DEFAULT_SETTINGS, **changes)`).
- `fingerprint(image) -> int`: F-39's 64-bit difference hash of the whole picture (grey,
  INTER_AREA to 9 x 8, bit = right pixel brighter than left, 64 bits row by row), as an int
  whose FIRST bit (row 0, column 0) is the MOST significant:
  `fingerprint(img) == int(<results.json's hash string>, 2)`.
- `feature_points(image) -> Features`: SIFT (2,000 features, the picture scaled to 600 px on
  its long side, INTER_AREA down, INTER_CUBIC up) for the picture and for its mirror image, as
  the prototype needs both. `Features` is the builder's type. Each call is one run in
  `same_photo_stats()`.
- `compare_photos(a, b, settings) -> Comparison`, with attributes `verdict` (`"same"`,
  `"different"` or `"unclear"`), `inliers` (`int`, or `None` when the fingerprint decided)
  and `bits` (`int`, the Hamming distance between the two fingerprints, always set).
  The rule, in order:
  1. `bits <= fingerprint_max_bits` -> `"same"`, decided by the fingerprint alone: no feature
     points are computed (no run counted) and `inliers` is `None`. A negative
     `fingerprint_max_bits` therefore switches the fingerprint layer off (`bits` is still
     reported);
  2. otherwise `inliers` is the prototype's count: ratio test 0.75 (BFMatcher L2, k = 2),
     `estimateAffinePartial2D` with RANSAC at 4 px, the best of `b` and `b` mirrored;
     `inliers >= same_min_inliers` -> `"same"`; `inliers <= diff_max_inliers` ->
     `"different"`; anything between -> `"unclear"`.
- `group_by_photograph(items, resolve_unclear, settings=None) -> list[PhotographGroup]`.
  `items` is a sequence of the caller's objects, each with an `image` attribute (an image as
  above); nothing else about them is read. `settings` defaults to `DEFAULT_SETTINGS`. Items
  are taken in order; each is compared with the representative of each existing group, in
  the order the groups were made, and joins the FIRST group whose comparison is `"same"`, or
  `"unclear"` with `resolve_unclear(item, representative)` returning `True` (the new item
  first, the group's representative second; the caller's own objects). Groups after the one
  it joins are not compared. An item no group takes starts a new group.
  `PhotographGroup` has `representative` (the group's first item) and `members` (a list of
  the caller's very same objects, in input order, representative first). Groups are returned
  in the order they were made. Each item's feature points are computed at most once per call,
  however many groups it is compared with.
- `same_photo_stats() -> dict`: `{"feature_point_runs": int, ...}`, a running count of
  feature-point computations since import (tests compare before and after; no reset).

Fixtures: `tests/fixtures/f42/doctored.py` (the prototype's generator, copied; the originals
read in place from `prototype/parity/inputs/`; the reference counts read in place from
`prototype/out/same-photo.json` and `prototype/parity/results.json`).
"""

from __future__ import annotations

import functools
import importlib.util
import io
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

_HELPER = Path(__file__).resolve().parents[1] / "fixtures" / "f42" / "doctored.py"
_spec = importlib.util.spec_from_file_location("f42_doctored", _HELPER)
doctored = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(doctored)


def _sp():
    from portraits.imaging import same_photo

    return same_photo


@functools.lru_cache(maxsize=1)
def _copies():
    return doctored.doctored_copies()


@dataclass(eq=False)
class Item:
    key: str
    image: np.ndarray


def _settings(**changes):
    return dict(_sp().DEFAULT_SETTINGS, **changes)


def _runs() -> int:
    return _sp().same_photo_stats()["feature_point_runs"]


def _within_25_percent(got: int, ref: int) -> bool:
    return abs(got - ref) <= 0.25 * ref


def test_f42_default_settings_are_pip20_thresholds():
    sp = _sp()
    assert dict(sp.DEFAULT_SETTINGS) == {
        "same_min_inliers": 40,
        "diff_max_inliers": 20,
        "fingerprint_max_bits": 2,
    }


def test_f42_the_30_doctored_copies_are_judged_the_same_with_inlier_counts_within_25_percent():
    sp = _sp()
    originals, same, _ = _copies()
    ref = doctored.reference_counts()["same"]
    assert len(same) == 30
    no_fingerprint = _settings(fingerprint_max_bits=-1)
    off = []
    for name, (tid, copy) in same.items():
        c = sp.compare_photos(originals[tid], copy, no_fingerprint)
        assert c.inliers is not None, name
        if not (c.verdict == "same" and _within_25_percent(c.inliers, ref[name])):
            off.append((name, c.verdict, c.inliers, ref[name]))
        # With the fingerprint layer on, every copy is still the same photograph.
        assert sp.compare_photos(originals[tid], copy, sp.DEFAULT_SETTINGS).verdict == "same", name
    assert not off, f"copies not judged the same within 25% of the prototype: {off}"


def test_f42_the_different_photograph_pairs_score_at_or_below_diff_max_inliers():
    sp = _sp()
    originals, _, diff = _copies()
    assert len(diff) == 33
    off = []
    for name, (tid, other) in diff.items():
        c = sp.compare_photos(originals[tid], other, sp.DEFAULT_SETTINGS)
        if not (c.verdict == "different" and c.inliers is not None and c.inliers <= 20):
            off.append((name, c.verdict, c.inliers, c.bits))
    assert not off, f"different photographs not judged different: {off}"


def test_f42_fingerprint_is_f39s_dhash_of_the_whole_picture():
    sp = _sp()
    ref = doctored.reference_dhash()["values"]
    for tid in doctored.EXAMPLES:
        rgb = doctored.load_rgb_u8(tid)
        want = int(ref[tid]["hash"], 2)
        assert sp.fingerprint(rgb) == want, tid
        assert sp.fingerprint(doctored.gray8(rgb)) == want, tid


def test_f42_exact_duplicates_and_resized_or_reencoded_copies_are_caught_by_the_fingerprint_alone():
    sp = _sp()
    for tid in doctored.EXAMPLES:
        rgb = doctored.load_rgb_u8(tid)
        g = doctored.gray8(rgb)
        h, w = g.shape
        ok, jpg = cv2.imencode(".jpg", g, [cv2.IMWRITE_JPEG_QUALITY, 60])
        assert ok
        buf = io.BytesIO()
        Image.fromarray(rgb, "RGB").save(buf, format="PNG")
        copies = {
            "exact duplicate": rgb.copy(),
            "half size": cv2.resize(g, (w // 2, h // 2), interpolation=cv2.INTER_AREA),
            "jpeg q60": cv2.imdecode(jpg, 0),
            "png re-encoded": np.asarray(Image.open(io.BytesIO(buf.getvalue())).convert("RGB")),
        }
        for name, copy in copies.items():
            before = _runs()
            c = sp.compare_photos(rgb, copy, sp.DEFAULT_SETTINGS)
            assert c.verdict == "same", (tid, name)
            assert c.bits <= 2, (tid, name, c.bits)
            assert c.inliers is None, (tid, name)
            assert _runs() == before, f"{tid} / {name}: feature points computed"


def test_f42_two_different_frontal_sittings_are_never_caught_by_the_fingerprint():
    sp = _sp()
    between = doctored.reference_dhash()["values"]["between examples"]
    pics = {t: doctored.load_rgb_u8(t) for t in doctored.EXAMPLES}
    for pair, ref_bits in between.items():
        a, b = pair.split(" vs ")
        c = sp.compare_photos(pics[a], pics[b], sp.DEFAULT_SETTINGS)
        assert c.bits == ref_bits, pair
        assert c.bits > 2 and c.inliers is not None, pair
        assert c.verdict == "different", pair
        # Same frame size does not make the fingerprints meet either.
        hb, wb = pics[b].shape[:2]
        a_sized = cv2.resize(pics[a], (wb, hb), interpolation=cv2.INTER_AREA)
        assert (sp.fingerprint(a_sized) ^ sp.fingerprint(pics[b])).bit_count() > 2, pair


def test_f42_feature_points_are_one_run_per_call():
    sp = _sp()
    g = doctored.gray8(doctored.load_rgb_u8("ernest-holmes"))
    before = _runs()
    sp.feature_points(g)
    assert _runs() == before + 1


def _family():
    """Six items: four copies of Fillmore's photograph, Cady's and Holmes's."""
    originals, same, _ = _copies()
    return [
        Item("f-orig", originals["charles-fillmore"]),
        Item("f-rot", same["charles-fillmore / rotated 4\u00b0"][1]),
        Item("f-half", same["charles-fillmore / half size"][1]),
        Item("c-orig", originals["emilie-cady"]),
        Item("h-orig", originals["ernest-holmes"]),
        Item("f-crop", same["charles-fillmore / crop 80%"][1]),
    ]


# Every pair is "unclear" and nothing is decided by fingerprint,
# so each comparison reaches the resolver.
_ALL_UNCLEAR = {"same_min_inliers": 10**9, "diff_max_inliers": -1, "fingerprint_max_bits": -1}


def test_f42_group_by_photograph_compares_a_new_item_with_one_representative_per_group():
    sp = _sp()
    items = _family()
    calls = []

    def resolve(a, b):
        calls.append((a.key, b.key))
        return a.key[0] == b.key[0]

    groups = sp.group_by_photograph(items, resolve, settings=_settings(**_ALL_UNCLEAR))
    assert [[m.key for m in g.members] for g in groups] == [
        ["f-orig", "f-rot", "f-half", "f-crop"],
        ["c-orig"],
        ["h-orig"],
    ]
    assert [g.representative.key for g in groups] == ["f-orig", "c-orig", "h-orig"]
    assert groups[0].members[1] is items[1]
    # Only representatives are compared with, never the other copies; first taker wins.
    assert calls == [
        ("f-rot", "f-orig"),
        ("f-half", "f-orig"),
        ("c-orig", "f-orig"),
        ("h-orig", "f-orig"),
        ("h-orig", "c-orig"),
        ("f-crop", "f-orig"),
    ]


def test_f42_each_pictures_feature_points_are_computed_once_while_grouping():
    sp = _sp()
    items = _family()
    before = _runs()
    sp.group_by_photograph(items, lambda a, b: a.key[0] == b.key[0],
                           settings=_settings(**_ALL_UNCLEAR))
    # Six comparisons over six pictures: computing per comparison would take twelve runs or more.
    assert _runs() - before <= len(items)


def test_f42_originals_and_their_30_copies_make_three_groups_without_the_resolver():
    sp = _sp()
    originals, same, _ = _copies()
    items = [Item(t, g) for t, g in originals.items()]
    items += [Item(name, copy) for name, (_t, copy) in same.items()]

    def never(a, b):
        pytest.fail(f"clear pair sent to the resolver: {a.key} / {b.key}")

    before = _runs()
    groups = sp.group_by_photograph(items, never)
    assert _runs() - before <= len(items)
    assert [g.representative.key for g in groups] == doctored.EXAMPLES
    for g in groups:
        tid = g.representative.key
        assert sorted(m.key for m in g.members) == sorted(
            [tid] + [n for n in same if n.startswith(f"{tid} / ")])


def test_f42_a_pair_between_the_thresholds_comes_back_unclear_and_goes_to_resolve_unclear():
    sp = _sp()
    originals, same, _ = _copies()
    holmes = originals["ernest-holmes"]
    blurred = same["ernest-holmes / blurred"][1]  # 56 inliers in the prototype
    middle = _settings(same_min_inliers=100, diff_max_inliers=20, fingerprint_max_bits=-1)

    c = sp.compare_photos(holmes, blurred, middle)
    assert c.verdict == "unclear"
    assert _within_25_percent(c.inliers, 56)

    a, b = Item("h", holmes), Item("h-blur", blurred)
    for answer, want in ((True, [["h", "h-blur"]]), (False, [["h"], ["h-blur"]])):
        calls = []

        def resolve(x, y, answer=answer, calls=calls):
            calls.append((x, y))
            return answer

        groups = sp.group_by_photograph([a, b], resolve, settings=middle)
        assert [[m.key for m in g.members] for g in groups] == want
        assert len(calls) == 1 and calls[0][0] is b and calls[0][1] is a

    # A clear pair under the default thresholds never reaches the resolver.
    calls = []
    groups = sp.group_by_photograph(
        [Item("h", holmes), Item("c", originals["emilie-cady"])],
        lambda x, y: calls.append((x, y)) or True,
    )
    assert calls == []
    assert len(groups) == 2
