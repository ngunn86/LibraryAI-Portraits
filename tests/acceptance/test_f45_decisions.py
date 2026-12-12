"""F-45 acceptance, part 1: the library's decisions, applied once (IN-07, IN-08, OUT-16).

What it covers, one test per card check (the poll is in `test_f45_poll.py`, the requests in
`test_f45_requests.py`):
- approve, turn_down (each reason), set_main and correct change the portrait as IN-07 says,
  appear in its history, and rewrite its `record.json` (the card's main example: an approve item
  makes the portrait `approved`, in its history);
- approving a portrait with `replaces` makes the old one `replaced`, with `replaced_by` set; when
  the replaced one was main, `main` passes to the new one;
- turning down the main portrait clears `main`, and the teacher has none;
- an item whose id was already applied changes nothing and counts as a duplicate (the card's
  failure example); a reused id with different content is answered `conflict` and not applied;
- an item naming an unknown teacher or portrait, set_main on a waiting portrait, and a decision
  that can't apply in the portrait's state (approve on a replaced portrait) are answered
  `conflict`, changing nothing.

Shapes fixed here for all of F-45's tests (the card names the functions; where it's silent, the
plainest form):

`src/portraits/delivery/outbox.py`
- `apply_item(ctx, item) -> ApplyResult`: `item` is one outbox item as a dict, in the outbox
  contract's form (`brain/contracts/portraits-outbox.schema.json#/$defs/item`). It checks the item
  against the contract, stores it under its id (decisions in F-04's `library_decisions`, keyed
  `decision_id` = the item's `id`; requests in `requests`, keyed `request_id` = the item's `id`),
  and acts on it, in one transaction. It makes no network request for a decision.
- `ApplyResult` has `outcome`, one of:
  - `applied`: a decision applied;
  - `queued`: a request stored as `queued`, with a `request` job queued (`test_f45_requests.py`);
  - `refused`: a request turned back at once (`bad_link`), with its answer;
  - `conflict`: nothing changed; the item is answered `conflict`;
  - `duplicate`: the id was applied before with the same content; nothing changed, no answer;
  - `invalid`: the item fails the contract (`test_f45_poll.py`).
- What a decision changes (F-04's tables; F-24's `portrait_record` reads them):
  - `approve`: `portraits.status` = `approved`; with `replaces` set on the approved portrait,
    the old one's `status` = `replaced` and `replaced_by` = the new one, and when the old one
    had `main` = 1 it passes to the new one;
  - `turn_down`: `status` = `turned_down`; the portrait's photograph is set aside
    (`photographs.set_aside_reason` not NULL); the stored `library_decisions` row keeps the
    `reason`; turning down the main portrait sets its `main` to 0;
  - `set_main`: `main` = 1 on that approved portrait, 0 on the teacher's others;
  - `correct`: `approx_date` becomes `{"value": <value>, "precision": ..., "from": "library"}`
    or `best_known` becomes `{"value": <value>, "from": "library"}` (the contract's shapes,
    stored as JSON text in those columns).
  - Each applied decision adds one `portrait_events` row to its portrait, with `event` = the
    item's `kind`, `actor` = `library`, and the item's id in `detail` (a turn-down's reason too);
    then `record.json` is rewritten (F-24's `write_record_json`).
- An answer (a conflict here; a request's `done` or `refused` in `test_f45_requests.py`) is one
  `changes` row of `kind` `answered` with the item's id in `item_id`, written in the item's
  transaction; F-58's `make_packages` turns it into `Outgoing/_answers/<item_id>.json`, valid as
  "nexus portraits answer 1", with `outcome` `conflict` and both `result_portrait_id` and
  `refused_reason` null. A decision that applies gets no answer. The records F-58 reads are
  fixed by its locked `test_f58_answers.py`: a decision that couldn't apply is its
  `library_decisions` row with `status` `conflict`; a request is its `requests` row, `status`
  `done`, `refused` or `conflict`, with `result_portrait_id` and `refused_reason`. (A reused id
  is therefore recorded as `conflict` on the row stored under that id; the portrait keeps what
  the first item did.)

Portraits are published by F-24's `publish_portrait` from F-24's fixtures (read only) and
packaged by F-58's `make_packages` before any decision, into a temporary store under `tmp_path`,
with an in-memory database, a fake clock and an `http` port that refuses every call.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f45" / "f45_helpers.py"


def _load_helpers():
    if "f45_helpers" in sys.modules:
        return sys.modules["f45_helpers"]
    spec = importlib.util.spec_from_file_location("f45_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["f45_helpers"] = module
    spec.loader.exec_module(module)
    return module


H = _load_helpers()
TID = H.TID


@pytest.fixture()
def ctx(tmp_path):
    # no http port: a decision never reaches the network (RefusingPort raises if it tries)
    return H.make_ctx(tmp_path, None, H.portraits_key())


def apply(ctx, item):
    from portraits.delivery.outbox import apply_item

    return apply_item(ctx, item)


def approve(ctx, n, pid):
    result = apply(ctx, H.approve_item(n, pid))
    assert result.outcome == "applied", result
    assert H.status(ctx.db, pid) == "approved"


def set_main(ctx, n, pid):
    result = apply(ctx, H.item(n, "set_main", TID, pid))
    assert result.outcome == "applied", result


def one_library_event(ctx, pid, kind, n):
    events = [e for e in H.library_events(ctx.db, pid) if e["event"] == kind]
    assert len(events) == 1, H.library_events(ctx.db, pid)
    assert H.item_id(n) in (events[0]["detail"] or ""), events[0]
    return events[0]


def test_f45_approve_makes_the_portrait_approved_in_its_history_and_record_json(ctx):
    pid = H.publish(ctx)
    assert H.record_json(ctx, TID, pid)["status"] == "waiting"

    result = apply(ctx, H.approve_item(11, pid))

    assert result.outcome == "applied"
    assert H.status(ctx.db, pid) == "approved"
    one_library_event(ctx, pid, "approve", 11)
    assert H.record_json(ctx, TID, pid)["status"] == "approved"
    stored = ctx.db.execute("SELECT kind FROM library_decisions WHERE decision_id = ?",
                            (H.item_id(11),)).fetchone()
    assert stored is not None and stored[0] == "approve"
    assert H.answered(ctx.db) == []  # a decision that applies needs no answer


@pytest.mark.parametrize("reason", ["not_this_teacher", "do_not_use", "quality", "other"])
def test_f45_turn_down_with_each_reason_turns_it_down_and_sets_its_photograph_aside(ctx, reason):
    pid = H.publish(ctx)
    photo = H.photograph_of(ctx.db, pid)

    result = apply(ctx, H.item(12, "turn_down", TID, pid, reason=reason,
                               note="Not the right man."))

    assert result.outcome == "applied"
    assert H.status(ctx.db, pid) == "turned_down"
    aside = ctx.db.execute("SELECT set_aside_reason FROM photographs WHERE photograph_id = ?",
                           (photo,)).fetchone()[0]
    assert aside, "the turned-down portrait's photograph is set aside (PIP-11)"
    kept = ctx.db.execute("SELECT reason FROM library_decisions WHERE decision_id = ?",
                          (H.item_id(12),)).fetchone()[0]
    assert kept == reason
    event = one_library_event(ctx, pid, "turn_down", 12)
    assert reason in event["detail"]
    assert H.record_json(ctx, TID, pid)["status"] == "turned_down"
    # a turned-down portrait's files remain (OUT-12)
    assert H.store_files(ctx), "the portrait's files are kept"


def test_f45_set_main_moves_main_between_approved_portraits(ctx):
    p1, p2 = H.publish(ctx), H.publish(ctx)
    approve(ctx, 1, p1)
    approve(ctx, 2, p2)

    set_main(ctx, 3, p1)
    assert H.mains(ctx.db) == [p1]
    one_library_event(ctx, p1, "set_main", 3)
    assert H.record_json(ctx, TID, p1)["main"] is True

    set_main(ctx, 4, p2)
    assert H.mains(ctx.db) == [p2], "the previous main is unset"
    one_library_event(ctx, p2, "set_main", 4)
    assert H.record_json(ctx, TID, p2)["main"] is True
    assert H.record_json(ctx, TID, p1)["main"] is False


@pytest.mark.parametrize(
    ("field", "value", "column"),
    [("approx_date", 1920, "approx_date"), ("approx_date", None, "approx_date"),
     ("best_known", False, "best_known")],
)
def test_f45_correct_replaces_the_date_or_best_known_flag_from_the_library(ctx, field, value,
                                                                             column):
    pid = H.publish(ctx)

    result = apply(ctx, H.item(13, "correct", TID, pid, field=field, value=value))

    assert result.outcome == "applied"
    stored = json.loads(H.portrait(ctx.db, pid)[column])
    assert stored["value"] == value
    assert stored["from"] == "library"
    one_library_event(ctx, pid, "correct", 13)
    portrait = H.record_json(ctx, TID, pid)["portrait"]
    assert portrait[column]["value"] == value
    assert portrait[column]["from"] == "library"
    assert H.status(ctx.db, pid) == "waiting", "a correction changes no status"


@pytest.mark.parametrize("old_was_main", [True, False])
def test_f45_approving_a_portrait_with_replaces_is_the_swap(ctx, old_was_main):
    old = H.publish(ctx)
    approve(ctx, 1, old)
    if old_was_main:
        set_main(ctx, 2, old)
    new = H.publish(ctx, candidate_id=H.candidate_of(ctx.db, old), replaces=old)
    assert H.status(ctx.db, old) == "approved", "an offer leaves the approved one in place"

    approve(ctx, 3, new)

    o = H.portrait(ctx.db, old)
    assert o["status"] == "replaced"
    assert o["replaced_by"] == new
    assert H.mains(ctx.db) == ([new] if old_was_main else [])
    assert H.record_json(ctx, TID, old)["status"] == "replaced"
    assert H.record_json(ctx, TID, old)["replaced_by"] == new
    assert H.record_json(ctx, TID, new)["main"] is old_was_main


def test_f45_turning_down_the_main_portrait_clears_main(ctx):
    p1, p2 = H.publish(ctx), H.publish(ctx)
    approve(ctx, 1, p1)
    approve(ctx, 2, p2)
    set_main(ctx, 3, p1)

    result = apply(ctx, H.item(4, "turn_down", TID, p1, reason="quality"))

    assert result.outcome == "applied"
    assert H.status(ctx.db, p1) == "turned_down"
    assert H.mains(ctx.db) == [], "the teacher has no main portrait until the library sets one"
    assert H.status(ctx.db, p2) == "approved"
    assert H.record_json(ctx, TID, p1)["main"] is False


def test_f45_an_item_applied_again_changes_nothing_and_counts_as_a_duplicate(ctx):
    pid = H.publish(ctx)
    first = H.approve_item(21, pid)
    assert apply(ctx, first).outcome == "applied"
    before, files = H.state(ctx.db), H.store_files(ctx)
    changes = ctx.db.execute("SELECT COUNT(*) FROM changes").fetchone()[0]

    again = apply(ctx, dict(first))

    assert again.outcome == "duplicate"
    assert H.state(ctx.db) == before
    assert H.store_files(ctx) == files
    assert ctx.db.execute("SELECT COUNT(*) FROM changes").fetchone()[0] == changes
    assert len(H.library_events(ctx.db, pid)) == 1


def test_f45_a_reused_id_with_different_content_is_answered_conflict_and_not_applied(ctx):
    pid = H.publish(ctx)
    assert apply(ctx, H.approve_item(22, pid)).outcome == "applied"
    before, files = H.state(ctx.db), H.store_files(ctx)

    reused = H.item(22, "turn_down", TID, pid, reason="do_not_use")
    result = apply(ctx, reused)

    assert result.outcome == "conflict"
    assert H.status(ctx.db, pid) == "approved"
    assert H.state(ctx.db) == before
    assert H.store_files(ctx) == files
    assert H.answered(ctx.db) == [H.item_id(22)]
    answer = H.answer_file(ctx, H.item_id(22))
    assert answer["outcome"] == "conflict"
    assert answer["result_portrait_id"] is None and answer["refused_reason"] is None


def conflict_cases(ctx):
    """(name, item) pairs that can't apply, over a world of: a waiting portrait, an approved
    one, and one replaced by an approved swap."""
    waiting = H.publish(ctx)
    old = H.publish(ctx)
    approve(ctx, 1, old)
    new = H.publish(ctx, candidate_id=H.candidate_of(ctx.db, old), replaces=old)
    approve(ctx, 2, new)
    assert H.status(ctx.db, old) == "replaced"
    return [
        ("unknown teacher", H.item(31, "approve", "nobody-here", "nobody-here-1",
                                   package="nobody-here-1-v1")),
        ("unknown portrait", H.item(32, "set_main", TID, f"{TID}-99")),
        ("set_main on a waiting portrait", H.item(33, "set_main", TID, waiting)),
        ("approve on a replaced portrait", H.approve_item(34, old)),
        ("turn_down on a replaced portrait", H.item(35, "turn_down", TID, old, reason="other")),
    ]


@pytest.mark.parametrize("case", range(5))
def test_f45_a_decision_that_cant_apply_is_answered_conflict_changing_nothing(ctx, case):
    name, the_item = conflict_cases(ctx)[case]
    before, files = H.state(ctx.db), H.store_files(ctx)

    result = apply(ctx, the_item)

    assert result.outcome == "conflict", name
    assert H.state(ctx.db) == before, f"{name}: nothing changes"
    assert H.store_files(ctx) == files, f"{name}: no file is rewritten"
    assert H.answered(ctx.db) == [the_item["id"]], name
    answer = H.answer_file(ctx, the_item["id"])
    assert answer["outcome"] == "conflict", name
    assert answer["item_id"] == the_item["id"]
    assert answer["item_kind"] == the_item["kind"]
    assert answer["result_portrait_id"] is None and answer["refused_reason"] is None
