"""F-48: later runs: better copies, turn-downs, corrections (PIP-17, PIP-18, OUT-07).

Covers the card's main example (a 2x copy of an approved portrait's original becomes a new waiting
portrait with `replaces` set, the approved one untouched), its failure example (a photograph
turned down as `do_not_use` must never come back) and checks 1-4 and 8; checks 5-7 (all slots
full) are in `test_f48_full_slots.py`.

Shapes these tests fix (the card names the module and the two functions; where it's silent, the
plainest choice):

- `portraits.pipeline.offers`:
  - `better_copy_offers(ctx, teacher, photographs) -> list[Offer]` and
    `full_slots_offer(ctx, teacher, photographs) -> Offer | None`. `teacher` is the teacher as
    F-11 reads it (an object with the `teachers` row's columns; F-23's `teacher_row`), and
    `photographs` is what F-11's `gather_photographs(ctx, teacher)` returned this run. They only
    decide: they make no `portraits`, `files` or `changes` row and download no original (they may
    read the records, and may pre-check through `ctx.models`). Drafting an offer is
    `process_teacher`'s, on a later run.
  - `Offer` (a dataclass in the same module), at least: `teacher_id`, `photograph_id`, `copy`
    (F-11's `Copy`, the copy to draft), `replaces` (the approved portrait it's offered in place
    of, or None) and `replaces_waiting` (the waiting portrait it replaces at once, or None);
    never both set.
- `process_teacher(ctx, teacher_id, *, run_id=None)` (F-23; the tests pass `world.RUN_ID` on
  every run) on a later run calls them and drafts what they offer. F-23 says a photograph with a
  `waiting` or `approved` portrait is never drafted again; F-48 widens that to exactly these
  offers. Open slots (PIP-14) count `waiting` and `approved` portraits without `replaces`:
  an open offer takes no slot (`test_f48_full_slots.py`).
  - **a clearly better copy** (PIP-17: a face at least 1.5x larger in pixels, no lower licence
    tier) of an **approved** portrait's photograph: a new `waiting` portrait from that copy, with
    `replaces` = the approved one and `replaces_waiting` None; the approved one is untouched
    (status, `main`, `replaced_by` None, its files and `record.json`);
  - of a **waiting** portrait's photograph: a new `waiting` portrait with `replaces_waiting` = the
    old one and `replaces` None; the old one becomes `replaced`, `replaced_by` = the new one, keeps
    every file, gets a history event, and its `record.json` is rewritten (F-24's
    `write_record_json`) to say `replaced` and `replaced_by`;
  - of a photograph **turned down** for `quality` or `other`: once, as a new `waiting` portrait
    with neither `replaces` nor `replaces_waiting`; after that portrait is turned down too,
    never again, whatever copy turns up;
  - a photograph turned down as `not_this_teacher` or `do_not_use` never returns: no download,
    no draft, no portrait;
  - a turn-down's reason is the `reason` of its `library_decisions` row (kind `turn_down`); the
    photograph's `set_aside_reason` text isn't parsed.
- **The library's decisions** are written into the database by the tests, as F-45 will apply them
  (`tests/fixtures/f48/f48_helpers.py`: `approve`, `set_main`, `turn_down`, `correct`).
- **Corrections** (PIP-18): a portrait whose `approx_date` or `best_known` says `"from":
  "library"` keeps it through every later run (its row and its `record.json`), and a new
  portrait of the same photograph carries the library's values forward (the contract:
  `"from": "library"` is "the library's correction carried forward").
- Runs: each later run is the same world after the fake clock moves on 35 days, with the copies
  the test reveals added to what the fake sources find (`f48_helpers.hide` / `reveal`).

Fixtures: F-23's stub world (`tests/fixtures/f23/world.py`, read-only: fake sources, served
pictures, stand-ins for the chain's models and ComfyUI, the stub model client) and F-48's helpers;
see `tests/fixtures/f48/README.md`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f48"


def _load_helpers():
    name = "f48_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "f48_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _load_helpers()
W = h.load_world()

TID = "lowell-fillmore"
SMALL, TWICE, MORE = "lf-small", "lf-2x", "lf-more"


def _teacher(*, p18: bool = False) -> list:
    """One teacher with one photograph (760 x 1000) in three copies: `lf-small` (0.49x), `lf-2x`
    (1.0x: twice the small one, about 2.04x on each side) and `lf-more` (1.6x: 1.6x the 2x one).
    With `p18`, the small copy is Wikidata's main image (Commons, public domain)."""
    small = (
        W.CopySpec(SMALL, source="commons", licence="public_domain", matched_by="wikidata_p18",
                   scale=0.49, date="1925")
        if p18 else W.CopySpec(SMALL, scale=0.49, date="1925")
    )
    return [
        W.TeacherSpec(
            TID,
            "Lowell Fillmore",
            1882,
            1975,
            wikidata_qid="Q9900004801",
            photos=[
                W.PhotoSpec(
                    "lf",
                    [small, W.CopySpec(TWICE, scale=1.0, date="1925"),
                     W.CopySpec(MORE, scale=1.6, date="1925")],
                    size=(760, 1000),
                ),
            ],
        )
    ]


def _first_run(tmp_path, monkeypatch, *, p18: bool = False):
    """The world with only the small copy found, after one run: (world, its one portrait's id)."""
    from portraits.pipeline.teacher import process_teacher

    world = W.build(tmp_path, monkeypatch, _teacher(p18=p18))
    h.hide(world, TWICE, MORE)
    process_teacher(world.ctx, TID, run_id=W.RUN_ID)
    rows = h.all_portraits(world, TID)
    assert [r["status"] for r in rows] == ["waiting"], "F-23's first run gives one portrait"
    assert world.key_of_candidate(rows[0]["candidate_id"]) == SMALL
    return world, rows[0]["portrait_id"]


def _later_run(world, *reveal: str) -> list[dict]:
    """Reveal copies, move the clock on, run the teacher again; the new portraits rows."""
    from portraits.pipeline.teacher import process_teacher

    before = {r["portrait_id"] for r in h.all_portraits(world, TID)}
    if reveal:
        h.reveal(world, *reveal)
    h.later_run(world)
    process_teacher(world.ctx, TID, run_id=W.RUN_ID)
    return [r for r in h.all_portraits(world, TID) if r["portrait_id"] not in before]


def _changes(world, portrait_id: str) -> list[str]:
    return [r["kind"] for r in world.rows(
        "SELECT kind FROM changes WHERE portrait_id = ? ORDER BY change_id", (portrait_id,))]


def test_f48_a_2x_better_copy_of_an_approved_portraits_original_becomes_a_new_waiting_portrait_with_replaces_set_and_the_approved_one_is_untouched(  # noqa: E501
    tmp_path, monkeypatch
):
    world, old = _first_run(tmp_path, monkeypatch)
    h.approve(world, old)
    old_row = h.row(world, old)
    old_files = h.portrait_files(world, old)
    old_record = world.record(old)

    new = _later_run(world, TWICE)

    assert len(new) == 1, new
    offer = new[0]
    assert offer["status"] == "waiting"
    assert world.key_of_candidate(offer["candidate_id"]) == TWICE
    assert offer["photograph_id"] == old_row["photograph_id"]
    assert offer["replaces"] == old
    assert offer["replaces_waiting"] is None
    assert world.record(offer["portrait_id"])["portrait"]["replaces"] == old
    assert _changes(world, offer["portrait_id"]) == ["published"]

    # the approved one is untouched
    after = h.row(world, old)
    for key in ("status", "main", "replaced_by", "replaces", "replaces_waiting", "candidate_id",
                "photograph_id", "approx_date", "best_known"):
        assert after[key] == old_row[key], key
    assert after["status"] == "approved" and after["replaced_by"] is None
    assert h.portrait_files(world, old) == old_files
    assert world.record(old) == old_record
    assert TWICE in world.of("download")


def test_f48_a_better_copy_of_a_waiting_portraits_original_replaces_it_the_old_one_becomes_replaced_with_replaced_by_set_keeping_its_files(  # noqa: E501
    tmp_path, monkeypatch
):
    world, old = _first_run(tmp_path, monkeypatch)
    old_files = h.portrait_files(world, old)
    events_before = len(world.rows(
        "SELECT * FROM portrait_events WHERE portrait_id = ?", (old,)))

    new = _later_run(world, TWICE)

    assert len(new) == 1, new
    fresh = new[0]
    assert fresh["status"] == "waiting"
    assert world.key_of_candidate(fresh["candidate_id"]) == TWICE
    assert fresh["replaces_waiting"] == old
    assert fresh["replaces"] is None
    assert world.record(fresh["portrait_id"])["portrait"]["replaces_waiting"] == old

    gone = h.row(world, old)
    assert gone["status"] == "replaced"
    assert gone["replaced_by"] == fresh["portrait_id"]
    kept = {k: v for k, v in h.portrait_files(world, old).items() if k != "record.json"}
    assert kept == {k: v for k, v in old_files.items() if k != "record.json"}  # unchanged
    record = world.record(old)
    assert record["status"] == "replaced"
    assert record["replaced_by"] == fresh["portrait_id"]
    assert len(world.rows(
        "SELECT * FROM portrait_events WHERE portrait_id = ?", (old,))) > events_before

    live = [r for r in h.all_portraits(world, TID) if r["status"] in ("waiting", "approved")]
    assert [r["portrait_id"] for r in live] == [fresh["portrait_id"]]


def test_f48_a_photograph_turned_down_for_quality_comes_back_once_as_a_2x_better_copy_and_not_a_second_time(  # noqa: E501
    tmp_path, monkeypatch
):
    world, first = _first_run(tmp_path, monkeypatch)
    h.turn_down(world, first, "quality")

    # run 2: the 2x copy turns up and comes back, once
    new = _later_run(world, TWICE)
    assert len(new) == 1, new
    back = new[0]
    assert back["status"] == "waiting"
    assert world.key_of_candidate(back["candidate_id"]) == TWICE
    assert back["photograph_id"] == h.row(world, first)["photograph_id"]
    assert back["replaces"] is None and back["replaces_waiting"] is None
    assert h.row(world, first)["status"] == "turned_down"

    # run 3: turned down again; a still better copy turns up, and nothing comes back
    h.turn_down(world, back["portrait_id"], "quality")
    counts = world.counts()
    events = len(world.events)
    again = _later_run(world, MORE)

    assert again == []
    assert world.counts()["portraits"] == counts["portraits"]
    assert world.counts()["changes"] == counts["changes"]
    later = world.events[events:]
    assert ("download", MORE) not in later
    assert ("draft_check", MORE) not in later


@pytest.mark.parametrize("reason", ["not_this_teacher", "do_not_use"])
def test_f48_a_photograph_turned_down_as_not_this_teacher_or_do_not_use_never_returns(
    tmp_path, monkeypatch, reason
):
    world, first = _first_run(tmp_path, monkeypatch)
    h.turn_down(world, first, reason)
    counts = world.counts()
    files = world.rows("SELECT portrait_id, kind, sha256 FROM files ORDER BY portrait_id, kind")

    new = _later_run(world, TWICE, MORE)
    new += _later_run(world)

    assert new == []
    assert world.counts()["portraits"] == counts["portraits"]
    assert world.counts()["changes"] == counts["changes"]
    assert world.rows(
        "SELECT portrait_id, kind, sha256 FROM files ORDER BY portrait_id, kind") == files
    for key in (TWICE, MORE):
        assert key not in world.of("download"), key
        assert key not in world.of("draft_check"), key
    assert world.is_photo_set_aside(SMALL)
    assert h.row(world, first)["status"] == "turned_down"


def test_f48_a_date_and_best_known_flag_corrected_by_the_library_survive_a_re_run(
    tmp_path, monkeypatch
):
    world, old = _first_run(tmp_path, monkeypatch, p18=True)
    h.approve(world, old)
    h.set_main(world, old)
    h.correct(world, old, "approx_date", 1931)
    h.correct(world, old, "best_known", False)
    date = {"value": 1931, "precision": "year", "from": "library"}
    known = {"value": False, "from": "library"}
    corrected = world.record(old)
    assert corrected["portrait"]["approx_date"] == date
    assert corrected["portrait"]["best_known"] == known

    # a re-run with nothing new, then one where a better copy of the same photograph turns up
    assert _later_run(world) == []
    new = _later_run(world, TWICE)

    import json

    row = h.row(world, old)
    assert json.loads(row["approx_date"]) == date
    assert json.loads(row["best_known"]) == known
    assert row["status"] == "approved" and row["main"] == 1
    assert world.record(old)["portrait"]["approx_date"] == date
    assert world.record(old)["portrait"]["best_known"] == known

    # the better copy's portrait carries the library's values forward
    assert len(new) == 1, new
    offer = new[0]
    assert offer["replaces"] == old
    assert json.loads(offer["approx_date"]) == date
    assert json.loads(offer["best_known"]) == known
    assert world.record(offer["portrait_id"])["portrait"]["approx_date"] == date


def test_f48_better_copy_offers_names_the_copy_and_the_portrait_it_would_replace_and_writes_nothing(  # noqa: E501
    tmp_path, monkeypatch
):
    from portraits.pipeline.offers import better_copy_offers, full_slots_offer
    from portraits.sources.candidates import gather_photographs

    world, old = _first_run(tmp_path, monkeypatch)
    h.approve(world, old)
    h.reveal(world, TWICE)
    h.later_run(world)
    teacher = W.teacher_row(world, TID)
    photographs = gather_photographs(world.ctx, teacher)
    counts = world.counts()
    events = len(world.events)

    offers = better_copy_offers(world.ctx, teacher, photographs)

    assert len(offers) == 1, offers
    offer = offers[0]
    assert offer.teacher_id == TID
    assert offer.photograph_id == h.row(world, old)["photograph_id"]
    assert offer.copy.candidate_id == world.copies[TWICE].candidate_id
    assert offer.replaces == old
    assert offer.replaces_waiting is None
    assert full_slots_offer(world.ctx, teacher, photographs) is None  # one slot of three used

    after = world.counts()
    for table in ("portraits", "files", "changes"):
        assert after[table] == counts[table], table
    assert ("download", TWICE) not in world.events[events:]
