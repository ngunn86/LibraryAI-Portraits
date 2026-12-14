"""F-28's checks, part 1: the trial set (TRI-02) and the winner (TRI-04), both pure functions.

Shapes this file fixes (the card names the modules and functions; the rest is the test author's
plainest choice, said here so the builder and later cards meet them):

- `portraits.pipeline.trial_set`:
  - `CASES`: the TRI-02 cases a trial item can be, exactly `("screened", "tiny", "group",
    "engraving", "damaged", "copies", "sittings", "photograph", "example")`.
  - `Example` (frozen dataclass): `teacher_id`, `original` (Path), `target` (Path).
  - `load_examples(folder: Path | None = None) -> list[Example]`: the owner's three, read from
    the package's own `portraits.models` (`originals/` and `targets/`, through
    `importlib.resources`, when `folder` is None; ruling 2026-12-12, Neon 5.9):
    `originals/<teacher_id>.*` and `targets/<teacher_id>.png`, sorted by teacher id.
  - `TrialItem` (frozen dataclass): `label` (str, unique in a set), `case` (one of `CASES`),
    `teacher_id`, `source` and `source_id` (None for an example), `expected` (the curated
    expected outcome, or None), `is_example` (bool), `pair` (a str shared by exactly the two
    items of one curated pair, else None), `original` and `target` (Paths for an example, else
    None).
  - `pick_trial_set(survey_report, examples, *, size=20) -> list[TrialItem]`:
    - `survey_report` is a mapping: F-38's report as JSON (`dataclasses.asdict(SurveyReport)`,
      as kept in its `runs` row) plus an optional `"curation"` key, the trial set's curation
      (TRI-02: "a fixture file listing each item and its expected outcome"), made by hand from
      the survey's report (F-52 makes the real one). Its form:
      `{"items": [{"source", "source_id", "case", "expected"}],
        "pairs": [{"a": {"source", "source_id"}, "b": {...}, "expected": "same"|"different"}]}`;
    - only the report's candidates are picked (a found file whose `verdict` is `tier1` or
      `tier2`); a curated entry naming anything else (held, refused, not found) is left out;
    - every curated item that is a candidate becomes an item of its `case`, with its
      `expected`; every curated pair whose two files are candidates of one teacher becomes two
      items sharing a `pair`, of case `copies` (expected `same`) or `sittings` (expected
      `different`), each with that `expected`;
    - candidates nobody curated fill the set as case `photograph` until it holds `size` survey
      items (curated ones are always kept), never the same file twice;
    - then one item per example: case `example`, `is_example` True, `teacher_id` the example's,
      `original` and `target` its paths, `source` and `source_id` None;
    - the same report and examples always give the same list.
- `portraits.pipeline.trial.choose_winner(scores) -> Winner | None`: `scores` is a sequence of
  mappings with `route`, `blend`, `total_score`, `cost_usd` and `worker_seconds` (the entries of
  `result.json`'s `contenders`, fixed in test_f28_trial.py). `Winner` has the same five as
  attributes. The best `total_score` wins; among the contenders whose total is within 5% of the
  best (at least 0.95 of it), the cheaper wins: `local_chain` and `edit_fallback` are local and
  count as free whatever `cost_usd` says, `cloud_edit` costs its `cost_usd`; between equally
  cheap ones, less `worker_seconds` wins; then the higher total. None when no total is above 0.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "f28"
DESIGN = ROOT / "design" / "portraits"
EXAMPLE_IDS = ["charles-fillmore", "emilie-cady", "ernest-holmes"]
SURVEY_CASES = ("screened", "tiny", "group", "engraving", "damaged")


def _report() -> dict:
    return json.loads((FIXTURES / "survey_report.json").read_text(encoding="utf-8"))


def _candidates(report: dict) -> set[tuple[str, str]]:
    return {
        (f["source"], f["source_id"])
        for t in report["teachers"]
        for f in t["found"]
        if f["verdict"] in ("tier1", "tier2")
    }


def _pick(report=None, **kw):
    from portraits.pipeline.trial_set import load_examples, pick_trial_set

    return pick_trial_set(_report() if report is None else report, load_examples(), **kw)


# --- the trial set (TRI-02) -------------------------------------------------------------------


def test_f28_the_set_picked_from_a_fixture_survey_report_covers_every_case_in_tri_02():
    from portraits.pipeline.trial_set import CASES

    report = _report()
    items = _pick(report)
    by_case: dict[str, list] = {}
    for item in items:
        assert item.case in CASES
        by_case.setdefault(item.case, []).append(item)

    # dot-screened book prints, a tiny original, a group photo, an engraving, a damaged print
    curated = {(c["source"], c["source_id"]): c for c in report["curation"]["items"]}
    for case in SURVEY_CASES:
        assert by_case.get(case), f"no {case} item in the trial set"
        for item in by_case[case]:
            assert not item.is_example and item.pair is None
            mark = curated[(item.source, item.source_id)]
            assert mark["case"] == case
            assert item.expected == mark["expected"]  # the item's expected outcome (TRI-02)
    assert by_case["group"][0].expected == "refused at pre-check"

    # copies of one photograph and two sittings of one teacher, as pairs
    for case, expected in (("copies", "same"), ("sittings", "different")):
        pair_items = by_case.get(case, [])
        assert len(pair_items) == 2, f"{case}: one curated pair gives two items"
        a, b = pair_items
        assert a.pair is not None and a.pair == b.pair
        assert a.teacher_id == b.teacher_id
        assert a.expected == b.expected == expected
        assert {(a.source, a.source_id), (b.source, b.source_id)} <= _candidates(report)
    assert by_case["copies"][0].pair != by_case["sittings"][0].pair

    # the owner's three originals, test inputs only
    import importlib.resources  # ruling 2026-12-12 (Neon 5.9): the packaged examples

    packaged = Path(str(importlib.resources.files("portraits.models")))
    examples = by_case.get("example", [])
    assert sorted(i.teacher_id for i in examples) == EXAMPLE_IDS
    for item in examples:
        assert item.is_example is True
        assert item.source is None and item.source_id is None and item.pair is None
        assert item.original.parent == packaged / "originals"
        assert item.original.stem == item.teacher_id and item.original.is_file()
        assert item.target == packaged / "targets" / f"{item.teacher_id}.png"
    assert all(not i.is_example for i in items if i.case != "example")


def test_f28_the_set_holds_about_twenty_survey_originals_only_candidates_each_once():
    report = _report()
    items = _pick(report)
    survey = [i for i in items if not i.is_example]
    assert len(survey) == 20  # the fixture has more candidates than that
    keys = [(i.source, i.source_id) for i in survey]
    assert len(set(keys)) == len(keys), "a file was picked twice"
    assert set(keys) <= _candidates(report), "a held, refused or unknown file was picked"
    assert "f28w-fay-zeta-c" not in {i.source_id for i in survey}  # curated, but held
    assert "f28-not-found" not in {i.source_id for i in survey}  # curated, never found
    labels = [i.label for i in items]
    assert len(set(labels)) == len(labels)
    # each survey item belongs to the teacher whose search found it
    owner = {
        (f["source"], f["source_id"]): t["teacher_id"]
        for t in report["teachers"]
        for f in t["found"]
    }
    for item in survey:
        assert item.teacher_id == owner[(item.source, item.source_id)]
    # the fill is plain photographs, never curated
    plain = [i for i in survey if i.case == "photograph"]
    assert len(plain) == 20 - 5 - 4
    assert all(i.expected is None and i.pair is None for i in plain)


def test_f28_curated_items_are_kept_whatever_the_size_and_the_pick_is_repeatable():
    report = _report()
    small = _pick(report, size=6)
    survey = [i for i in small if not i.is_example]
    # the five curated cases and the two pairs are always kept, so nothing is filled in
    assert sorted(i.case for i in survey) == sorted(
        [*SURVEY_CASES, "copies", "copies", "sittings", "sittings"]
    )
    assert _pick(copy.deepcopy(report)) == _pick(copy.deepcopy(report))


def test_f28_a_report_without_curation_gives_plain_photographs_and_the_examples():
    report = _report()
    del report["curation"]
    items = _pick(report, size=8)
    assert sorted({i.case for i in items}) == ["example", "photograph"]
    assert len([i for i in items if not i.is_example]) == 8
    assert len([i for i in items if i.is_example]) == 3


def test_f28_load_examples_reads_the_owners_three_packaged_with_the_tool():
    """Ruling 2026-12-12 (Neon 5.9): the packaged copies of design/portraits/'s examples."""
    import importlib.resources

    from portraits.pipeline.trial_set import load_examples

    packaged = Path(str(importlib.resources.files("portraits.models")))
    examples = load_examples()
    assert [e.teacher_id for e in examples] == EXAMPLE_IDS
    for e in examples:
        assert e.original.is_file() and e.original.parent == packaged / "originals"
        assert e.original.read_bytes() == (DESIGN / "originals" / e.original.name).read_bytes()
        assert e.target.is_file() and e.target == packaged / "targets" / f"{e.teacher_id}.png"
        assert e.target.read_bytes() == (
            DESIGN / "targets" / f"{e.teacher_id}.png").read_bytes()


# --- the winner (TRI-04) ----------------------------------------------------------------------


def _score(route, blend, total, cost=0.0, seconds=100.0):
    return {"route": route, "blend": blend, "total_score": total, "cost_usd": cost,
            "worker_seconds": seconds}


def _winner(scores):
    from portraits.pipeline.trial import choose_winner

    return choose_winner(scores)


def test_f28_the_winner_follows_tri_04_the_best_total_score():
    w = _winner([
        _score("local_chain", 0.5, 80.0, seconds=300.0),
        _score("local_chain", 0.0, 70.0, seconds=300.0),
        _score("edit_fallback", 0.5, 100.0, seconds=900.0),
        _score("edit_fallback", 0.0, 90.0, seconds=900.0),
    ])
    assert (w.route, w.blend) == ("edit_fallback", 0.5)
    assert w.total_score == 100.0 and w.worker_seconds == 900.0 and w.cost_usd == 0.0


def test_f28_the_winner_follows_tri_04_within_5_percent_the_cheaper_local_counting_as_free():
    # the cloud route scores best, but a local route within 5% of it is free and wins
    w = _winner([
        _score("cloud_edit", 0.5, 100.0, cost=4.2, seconds=40.0),
        _score("local_chain", 0.5, 96.0, seconds=500.0),
        _score("local_chain", 0.0, 80.0, seconds=500.0),
    ])
    assert (w.route, w.blend) == ("local_chain", 0.5)
    # a local route's own cost line (if any) never counts against it
    w = _winner([
        _score("cloud_edit", 0.5, 100.0, cost=0.5, seconds=40.0),
        _score("edit_fallback", 0.5, 97.0, cost=3.0, seconds=800.0),
    ])
    assert w.route == "edit_fallback"
    # more than 5% below the best: the better cloud route wins
    w = _winner([
        _score("cloud_edit", 0.5, 100.0, cost=4.2, seconds=40.0),
        _score("local_chain", 0.5, 94.0, seconds=500.0),
    ])
    assert (w.route, w.blend) == ("cloud_edit", 0.5)


def test_f28_the_winner_follows_tri_04_between_local_routes_less_worker_card_time():
    w = _winner([
        _score("edit_fallback", 0.5, 100.0, seconds=1200.0),
        _score("local_chain", 0.5, 97.0, seconds=300.0),
    ])
    assert (w.route, w.blend) == ("local_chain", 0.5)
    # the same route with and without the blend costs the same: the higher total wins
    w = _winner([
        _score("local_chain", 0.0, 98.0, seconds=300.0),
        _score("local_chain", 0.5, 99.0, seconds=300.0),
    ])
    assert (w.route, w.blend) == ("local_chain", 0.5)


@pytest.mark.parametrize("scores", [[], [_score("local_chain", 0.5, 0.0)]])
def test_f28_no_winner_when_nothing_scored(scores):
    assert _winner(scores) is None
