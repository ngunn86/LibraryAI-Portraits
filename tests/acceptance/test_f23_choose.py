"""F-23: choosing which photographs fill the open slots (PIP-16, PIP-01), as unit tests.

Covers the check "with none 10 years away, the one furthest from its nearest chosen year is
taken; with no dated ones left, the best undated one; with no P18, the best-quality one first",
and PIP-16's own Verify line (P18 is kept; of two similar photographs from the same years and one
from another decade, the other decade's wins). The main example's choice (P18 first, then the
best-quality dated one at least 10 years away) is in `test_f23_main.py`, end to end.

Shapes these tests fix (agreeing with `test_f23_main.py`):

Module `portraits.pipeline.choose`:
- `choose_photographs(photographs, open_slots, teacher) -> list`: the items chosen, a sublist
  of `photographs` (the same objects), in the order the slots take them, at most `open_slots`
  long. Pure: no database, no settings beyond the default `min_spread_years` (10, F-51's
  committed value; a builder may read it from `portraits.config.SETTINGS`).
  - Each item is read by attribute only: `photograph_id` (str), `best_known` (bool: Wikidata's
    P18 or a copy of it), `licence_tier` (int, 1 or 2, of the copy in use), `damage` (the
    pre-check's `"none"`, `"light"` or `"heavy"`), `pixels` (int: the copy's width x height from
    the source, 0 when unknown) and `approx_date` (the contract's dict `{"value": int | None,
    "precision", "from"}`; `value` None means undated). The tests pass `SimpleNamespace`s.
  - `teacher` is the teacher (an object with the `teachers` row's columns); the tests pass one,
    and nothing in the choice needs more than the items.
  - The rule (PIP-16, step by step): quality order is licence tier (1 first), then damage
    (none, light, heavy), then pixel count (largest first). The first slot takes the best-known
    item, or without one the best-quality item. Each further slot takes the best-quality dated
    item at least `min_spread_years` from every item already chosen; if none is that far, the
    dated item whose nearest chosen year is furthest away (ties to quality); with no dated item
    left, the best-quality undated one.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

TEACHER = SimpleNamespace(teacher_id="charles-fillmore", name="Charles Fillmore", born=1854,
                          died=1948, aliases=[], key_works=[], notes=None)


def P(pid, year=None, *, tier=1, damage="none", pixels=1_000_000, best_known=False):
    date = (
        {"value": year, "precision": "year", "from": "source"}
        if year is not None
        else {"value": None, "precision": "unknown", "from": "estimate"}
    )
    return SimpleNamespace(photograph_id=pid, best_known=best_known, licence_tier=tier,
                           damage=damage, pixels=pixels, approx_date=date)


def choose(items, slots=3):
    from portraits.pipeline.choose import choose_photographs

    out = choose_photographs(list(items), slots, TEACHER)
    for item in out:
        assert any(item is i for i in items), "choose_photographs must return the given objects"
    return [i.photograph_id for i in out]


def test_f23_p18_is_kept_and_the_other_decade_wins_over_two_similar_photographs():
    """PIP-16's Verify: P18 first; of two similar photographs from the same years and one from
    another decade, the other decade's wins, though it ranks lower on quality."""
    items = [
        P("same-a", 1901, pixels=4_000_000),
        P("p18", 1900, tier=2, pixels=500_000, best_known=True),
        P("same-b", 1902, pixels=3_000_000),
        P("other", 1925, tier=2, damage="light", pixels=600_000),
    ]
    assert choose(items, slots=2) == ["p18", "other"]


def test_f23_with_none_10_years_away_the_one_furthest_from_its_nearest_chosen_year_is_taken():
    """1906 is 6 years from P18's 1900 and 1903 only 3, so 1906 wins though 1903 is better;
    then 1903 (dated) beats the undated one."""
    items = [
        P("p18", 1900, best_known=True),
        P("y1903", 1903, tier=1, pixels=5_000_000),
        P("y1906", 1906, tier=2, pixels=400_000),
        P("undated", None, tier=1, pixels=9_000_000),
    ]
    assert choose(items) == ["p18", "y1906", "y1903"]


def test_f23_with_no_dated_ones_left_the_best_undated_one_is_taken():
    """Quality is tier, then damage, then pixels: the undated tier-1 copy with no damage beats a
    larger lightly damaged one, which beats a tier-2 one."""
    items = [
        P("u-tier2", None, tier=2, damage="none", pixels=9_000_000),
        P("u-light", None, tier=1, damage="light", pixels=8_000_000),
        P("p18", 1900, best_known=True),
        P("u-none", None, tier=1, damage="none", pixels=1_000_000),
    ]
    assert choose(items) == ["p18", "u-none", "u-light"]


def test_f23_with_no_p18_the_best_quality_one_is_taken_first():
    items = [
        P("big-tier2", 1890, tier=2, pixels=9_000_000),
        P("tier1-light", 1930, tier=1, damage="light", pixels=5_000_000),
        P("tier1-none", 1931, tier=1, damage="none", pixels=2_000_000),
    ]
    out = choose(items)
    assert out[0] == "tier1-none"
    # then spread: 1890 is 41 years away, 1930 only 1
    assert out == ["tier1-none", "big-tier2", "tier1-light"]


@pytest.mark.parametrize("slots", [0, 1, 2])
def test_f23_no_more_are_chosen_than_there_are_open_slots(slots):
    items = [P("p18", 1900, best_known=True), P("a", 1920, pixels=3_000_000),
             P("b", 1940, pixels=2_000_000), P("c", 1960, pixels=1_000_000)]
    assert choose(items, slots=slots) == ["p18", "a", "b"][:slots]
