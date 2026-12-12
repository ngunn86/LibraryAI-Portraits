"""F-48: all slots full: a higher-ranked photograph offered in place of an approved portrait
(PIP-14, PIP-16, PIP-17, D-61): checks 5-7.

Shapes (beyond those fixed in `test_f48_better_copies.py`, which hold here too):

- On a later run, a teacher whose three slots are full gets `full_slots_offer`: code re-runs
  PIP-16's choice (F-23's `choose_photographs`) over the photographs of the teacher's three
  live portraits and the new one (dates from the sources, quality by licence tier, damage, then
  pixel count). When the new one is chosen and the one left out is `approved` and not `main`,
  `process_teacher` drafts the new one as a `waiting` portrait with `replaces` = the one left
  out (and `replaces_waiting` None); the one left out is untouched. Otherwise nothing is drafted,
  downloaded or published for it.
- **One open offer per teacher:** while a `waiting` portrait with `replaces` set exists for the
  teacher, no other such offer is made (and the new photograph's original isn't downloaded).
- **An open offer doesn't take a slot** (PIP-14): slots are counted over `waiting` and
  `approved` portraits without `replaces`; so with two such portraits and an open offer, a later
  run fills the third slot as usual (a portrait with neither `replaces` nor `replaces_waiting`),
  and the offer stays as it was.

The teacher: `harriet-cady` (1848-1941), every copy tier 1 with the same damage rating, so
quality is the pixel count. `hc-p18` (Wikidata's P18, 1890, 620 x 820), `hc-1910` (680 x 880),
`hc-1912` (640 x 840) are found from the start and fill the three slots. Later:
- `hc-1930` (720 x 920): PIP-16 over the four takes P18, then 1930 (the best quality), then 1910
  (better than 1912, both 10+ years from 1890 and 1930): 1912 is left out;
- `hc-1911` (632 x 832): PIP-16 takes P18, 1910, then 1912 (2 years from its nearest chosen
  year, against 1911's 1): the new one isn't chosen;
- `hc-1950` (744 x 944): the best of all, for the one-open-offer check.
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

TID = "harriet-cady"
P18, Y1910, Y1912 = "hc-p18", "hc-1910", "hc-1912"
Y1930, Y1911, Y1950 = "hc-1930", "hc-1911", "hc-1950"
LATER = (Y1930, Y1911, Y1950)


def _photo(key: str, date: str, size: tuple[int, int], **kw):
    return W.PhotoSpec(key, [W.CopySpec(key, date=date, **kw)], size=size)


def _teacher() -> list:
    return [
        W.TeacherSpec(
            TID,
            "Harriet Cady",
            1848,
            1941,
            wikidata_qid="Q9900004802",
            photos=[
                _photo(P18, "1890", (620, 820), source="commons", licence="public_domain",
                       matched_by="wikidata_p18"),
                _photo(Y1910, "1910", (680, 880)),
                _photo(Y1912, "1912", (640, 840)),
                _photo(Y1930, "1930", (720, 920)),
                _photo(Y1911, "1911", (632, 832)),
                _photo(Y1950, "1950", (744, 944)),
            ],
        )
    ]


def _full(tmp_path, monkeypatch):
    """After the first run: (world, {copy key: portrait id}) for the three first photographs."""
    from portraits.pipeline.teacher import process_teacher

    world = W.build(tmp_path, monkeypatch, _teacher())
    h.hide(world, *LATER)
    process_teacher(world.ctx, TID, run_id=W.RUN_ID)
    rows = h.all_portraits(world, TID)
    by_key = {world.key_of_candidate(r["candidate_id"]): r["portrait_id"] for r in rows}
    assert sorted(by_key) == sorted([P18, Y1910, Y1912]), "F-23's first run fills three slots"
    assert all(r["status"] == "waiting" for r in rows)
    return world, by_key


def _later_run(world, *reveal: str) -> list[dict]:
    from portraits.pipeline.teacher import process_teacher

    before = {r["portrait_id"] for r in h.all_portraits(world, TID)}
    if reveal:
        h.reveal(world, *reveal)
    h.later_run(world)
    process_teacher(world.ctx, TID, run_id=W.RUN_ID)
    return [r for r in h.all_portraits(world, TID) if r["portrait_id"] not in before]


def _snapshot(world, ids) -> dict:
    keys = ("status", "main", "replaces", "replaced_by", "replaces_waiting", "approx_date",
            "best_known", "candidate_id")
    return {pid: ({k: h.row(world, pid)[k] for k in keys}, h.portrait_files(world, pid))
            for pid in ids}


def _offers(world) -> list[dict]:
    return [r for r in h.all_portraits(world, TID)
            if r["status"] == "waiting" and r["replaces"] is not None]


def test_f48_with_all_slots_full_a_new_photograph_pip16_chooses_is_offered_in_place_of_the_approved_not_main_one_left_out(  # noqa: E501
    tmp_path, monkeypatch
):
    world, ids = _full(tmp_path, monkeypatch)
    for pid in ids.values():
        h.approve(world, pid)
    h.set_main(world, ids[P18])
    before = _snapshot(world, ids.values())

    new = _later_run(world, Y1930)

    assert len(new) == 1, new
    offer = new[0]
    assert world.key_of_candidate(offer["candidate_id"]) == Y1930
    assert offer["status"] == "waiting"
    assert offer["replaces"] == ids[Y1912]
    assert offer["replaces_waiting"] is None
    assert world.record(offer["portrait_id"])["portrait"]["replaces"] == ids[Y1912]
    assert _snapshot(world, ids.values()) == before  # the three, the one left out too, untouched


@pytest.mark.parametrize("case", ["left_out_is_waiting", "left_out_is_main", "new_not_chosen"])
def test_f48_when_the_one_left_out_is_waiting_or_main_nothing_is_offered_and_a_photograph_pip16_wouldnt_choose_isnt_offered(  # noqa: E501
    tmp_path, monkeypatch, case
):
    world, ids = _full(tmp_path, monkeypatch)
    if case == "left_out_is_waiting":
        h.approve(world, ids[P18])
        h.approve(world, ids[Y1910])
        h.set_main(world, ids[P18])
        newcomer = Y1930
    elif case == "left_out_is_main":
        for pid in ids.values():
            h.approve(world, pid)
        h.set_main(world, ids[Y1912])
        newcomer = Y1930
    else:
        for pid in ids.values():
            h.approve(world, pid)
        h.set_main(world, ids[P18])
        newcomer = Y1911
    before = _snapshot(world, ids.values())
    counts = world.counts()
    events = len(world.events)

    new = _later_run(world, newcomer)

    assert new == []
    assert world.counts()["portraits"] == counts["portraits"]
    assert world.counts()["changes"] == counts["changes"]
    assert world.counts()["files"] == counts["files"]
    assert ("download", newcomer) not in world.events[events:]
    assert ("draft_check", newcomer) not in world.events[events:]
    assert _snapshot(world, ids.values()) == before


def test_f48_only_one_offer_per_teacher_is_open_at_a_time_and_an_open_offer_doesnt_take_a_slot(
    tmp_path, monkeypatch
):
    world, ids = _full(tmp_path, monkeypatch)
    for pid in ids.values():
        h.approve(world, pid)
    h.set_main(world, ids[P18])
    first = _later_run(world, Y1930)
    assert len(first) == 1 and first[0]["replaces"] == ids[Y1912], first
    offer = first[0]["portrait_id"]
    offer_state = _snapshot(world, [offer])

    # a still better photograph turns up while the offer is open: no second offer
    events = len(world.events)
    counts = world.counts()
    assert _later_run(world, Y1950) == []
    assert world.counts()["portraits"] == counts["portraits"]
    assert ("download", Y1950) not in world.events[events:]
    assert [r["portrait_id"] for r in _offers(world)] == [offer]

    # 1910 is turned down: two slots are taken (the offer takes none), so the third is filled
    h.turn_down(world, ids[Y1910], "other")
    filled = _later_run(world)

    assert len(filled) == 1, filled
    slot = filled[0]
    assert slot["status"] == "waiting"
    assert world.key_of_candidate(slot["candidate_id"]) == Y1950
    assert slot["replaces"] is None and slot["replaces_waiting"] is None
    assert [r["portrait_id"] for r in _offers(world)] == [offer]
    assert _snapshot(world, [offer]) == offer_state
