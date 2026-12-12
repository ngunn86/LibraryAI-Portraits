"""F-58 acceptance, part 3: the answers to the library's outbox items (OUT-15, OUT-16, IN-06).

What it covers, the card's check: each answered outbox item gets
`Outgoing/_answers/<item_id>.json`, valid as "nexus portraits answer 1": `done` with
`result_portrait_id` (whose package carries the same `request_id`), `refused` with its code, or
`conflict`; an answer file is never rewritten.

The shapes are fixed in `test_f58_packages.py`'s docstring. Here also, since F-45 (which settles
the items) is built after this card, the records `write_answer` reads are fixed here, as F-04's
tables hold them:
- an item F-45 settled is a `changes` row of kind `answered` with its `item_id` (and the
  item's `teacher_id` and `portrait_id`), written after the settled record;
- a request (`try_again`, `another_original`, `try_link`) is its `requests` row
  (`request_id` = the item id): `status` is the outcome, `done`, `refused` or `conflict`, with
  `result_portrait_id` and `refused_reason`; `kind` is the item's kind;
- a decision that couldn't apply (`approve`, `turn_down`, `set_main`, `correct`) is its
  `library_decisions` row (`decision_id` = the item id) with `status` `conflict`.
- `write_answer(ctx, item_id) -> Path`: `<ctx.store.root>/Outgoing/_answers/<item_id>.json`,
  put through `ctx.store.put` at `files.answer_path(item_id)` once
  `check_against_contract("answer", ...)` passes: `contract` "nexus portraits answer 1",
  `item_id`, `item_kind`, `teacher_id`, `portrait_id`, `outcome`, `result_portrait_id`,
  `refused_reason`, `at` (an RFC 3339 time with its zone), and optionally `message` (plain
  words, not tested). Called again for an item whose answer exists, it returns the same path
  and writes nothing, whatever the records say now.
- Each answer written adds one `packages` row with `kind` `answer` and its `item_id`.

The rows standing for F-45's records are hand-made (`tests/fixtures/f58/README.md`); the
portraits are published with F-24 from its fixtures.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f58" / "f58_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f58_helpers_answers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()
TID = H.TID
DONE, REFUSED, CONFLICT = "lib-out-000188", "lib-out-000189", "lib-out-000190"


def _make(ctx):
    from portraits.delivery.package import make_packages

    return make_packages(ctx)


def _answer(ctx, item_id):
    from portraits.delivery.package import write_answer

    return write_answer(ctx, item_id)


def _check(kind, doc):
    from portraits.delivery.contract import check_against_contract

    return check_against_contract(kind, doc)


def _read(ctx, item_id):
    return json.loads(H.answer_file(ctx, item_id).read_text(encoding="utf-8"))


@pytest.fixture()
def ctx(tmp_path):
    c = H.make_ctx(tmp_path)
    H.add_teacher(c.db)
    return c


def test_f58_each_answered_item_gets_its_answer_file_and_it_is_never_rewritten(ctx):
    waiting = H.publish(ctx)
    # try_again on a waiting portrait: a remake that takes over from it, answering the request
    remake = H.publish(ctx, replaces_waiting=waiting, request_id=DONE, attempt=2)
    H.settle_request(ctx.db, DONE, "try_again", waiting, "done", result_portrait_id=remake,
                     note="Softer dots on the face, please.")
    H.settle_request(ctx.db, REFUSED, "try_again", waiting, "refused",
                     refused_reason="crop_note", note="Crop closer to the face.")
    H.settle_conflict(ctx.db, CONFLICT, "set_main", waiting)  # set_main on a waiting portrait

    report = _make(ctx)
    assert list(report.made) == [f"{waiting}-v1", f"{remake}-v1"]
    assert list(report.answers) == [DONE, REFUSED, CONFLICT]

    expected = {
        DONE: ("try_again", "done", remake, None),
        REFUSED: ("try_again", "refused", None, "crop_note"),
        CONFLICT: ("set_main", "conflict", None, None),
    }
    for item_id, (kind, outcome, result, reason) in expected.items():
        doc = _read(ctx, item_id)
        assert _check("answer", doc) == [], (item_id, doc)
        assert doc["contract"] == H.ANSWER_CONTRACT
        assert doc["item_id"] == item_id
        assert doc["item_kind"] == kind
        assert doc["teacher_id"] == TID
        assert doc["portrait_id"] == waiting
        assert doc["outcome"] == outcome
        assert doc["result_portrait_id"] == result
        assert doc["refused_reason"] == reason
        assert H.count(ctx.db, "SELECT count(*) FROM packages WHERE kind = 'answer' "
                               "AND item_id = ?", item_id) == 1

    # the done request's portrait comes as its own package, naming the same request
    m = H.manifest(ctx, f"{remake}-v1")
    assert m["request_id"] == DONE
    assert m["portrait"]["replaces_waiting"] == waiting
    assert H.manifest(ctx, f"{waiting}-v1")["request_id"] is None

    # never rewritten: not by deliver again, nor by write_answer, even if the records change
    before = H.snapshot(H.outgoing(ctx) / "_answers")
    rows = H.count(ctx.db, "SELECT count(*) FROM packages")
    again = _make(ctx)
    assert list(again.answers) == [] and list(again.made) == []
    with ctx.db:
        ctx.db.execute("UPDATE requests SET status = 'refused', refused_reason = 'cap_reached', "
                       "result_portrait_id = NULL WHERE request_id = ?", (DONE,))
    path = Path(_answer(ctx, DONE))
    assert path == H.answer_file(ctx, DONE)
    assert H.snapshot(H.outgoing(ctx) / "_answers") == before
    assert _read(ctx, DONE)["outcome"] == "done"
    assert H.count(ctx.db, "SELECT count(*) FROM packages") == rows
