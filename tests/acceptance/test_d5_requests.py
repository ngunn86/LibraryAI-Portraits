"""Batch D5, Neon 5.11 (teacher and requests parts) and 5.17: the library's requests (IN-06,
PIP-11, PIP-12, PIP-16, PIP-18, OUT-07).

The accepted fixes (`brain/reviews/phase-5-gemini-triage.md`; the package hold of 5.11 is batch
D2's):

- 5.11: `draft_original` honours a stored failed pre-check; a set-aside photograph can come back
  through `try_link` (PIP-12: "except ... through a library `try_link`"), still pre-checked and
  draft-checked; a `try_link` or `try_again` draft carries its replacement (`replaces` /
  `replaces_waiting`) and the library's corrections (`approx_date`, `best_known` with
  `"from": "library"`) into `publish_portrait`, so the portrait's row (what its first package
  reads) has them from the moment it's published. A `try_link`'s portrait stays a first draft
  (`attempt` 1), not a remake.
- 5.17: `another_original` joins set-aside matches (F-48's `join_set_aside_matches`, as
  `teacher.py` does), chooses the next photograph by `choose.py`'s date spread (the live
  portraits' dates counting), and tries the photograph's copies as `teacher.py` does: after the
  best copy fails its pre-check with heavy damage, the next copy is pre-checked.

Shapes these tests fix (F-23's and F-45's, unchanged; where the triage is silent, the plainest):

- `draft_original(ctx, teacher_id, copy, opts) -> DraftOutcome`: with a stored pre-check whose
  `passed` is false, `DraftOutcome(None, "pre-check: <its reasons>")`: no new pre-check, nothing
  downloaded, nothing published.
- `handle_request(ctx, request_id)` ends the request as F-45 fixed: `refused` with
  `precheck_failed` for a pasted link whose stored pre-check failed; `done` for a set-aside
  photograph's copy that now passes; for `another_original`, `refused` `no_candidates` when the
  only photograph left is a set-aside one seen again from another source.
- What `publish_portrait` was given is read through `d5_helpers.spy_publish`, which wraps F-24's
  `publish_portrait` wherever `portraits.pipeline.portrait`, `.teacher` or `.requests` hold it,
  and reads the new `portraits` row right after it returns.

Worlds: F-23's stub world with F-45's fake sources and note-kind stand-in
(`d5_helpers.request_world`), and F-48's `hide`/`reveal`/`later_run`.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "d5" / "d5_helpers.py"


def _load():
    if "d5_helpers" in sys.modules:
        return sys.modules["d5_helpers"]
    spec = importlib.util.spec_from_file_location("d5_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["d5_helpers"] = module
    spec.loader.exec_module(module)
    return module


D = _load()
TID = D.TID
SPARE = "d5-spare-teacher"
TWO_PEOPLE = {"verdict": "fail", "one_person": False, "reasons": ["two people"]}
HEAVY = {"verdict": "fail", "damage": "heavy", "reasons": ["heavy damage across the face"]}


@pytest.fixture(autouse=True)
def _forget():
    yield
    D.forget_fakes()


def teacher(*photos, tid=TID, name="Charles Fillmore", born=1854, died=1948):
    W = D.f23()
    qid = "Q9900002301" if tid == TID else "Q9900005501"
    return W.TeacherSpec(tid, name, born, died, wikidata_qid=qid, photos=list(photos))


def photo(key, *copies, size=None, **copy):
    W = D.f23()
    return W.PhotoSpec(key, list(copies) or [W.CopySpec(key, **copy)], size=size)


def copy_spec(key, **kw):
    return D.f23().CopySpec(key, **kw)


def run_teacher(world, tid=TID):
    from portraits.delivery.package import make_packages
    from portraits.pipeline.teacher import process_teacher

    result = process_teacher(world.ctx, tid, run_id=D.f23().RUN_ID)
    make_packages(world.ctx)
    return result


def link_item(world, n, key, portrait_id=None, tid=TID):
    H = D.f45()
    c = world.copies[key]
    H.LINKS.found[(c.spec.source, c.source_id)] = H.linked_candidate(world, key)
    return H.item(n, "try_link", tid, portrait_id, link=H.link_to(world, key))


def portrait_rows(world, tid=TID):
    return world.rows("SELECT * FROM portraits WHERE teacher_id = ? ORDER BY created, portrait_id",
                      (tid,))


# --- 5.11 --------------------------------------------------------------------------------------


def test_d5_draft_original_honours_a_stored_failed_precheck(tmp_path, monkeypatch):
    """Neon 5.11 (teacher.py): a copy whose stored pre-check failed isn't downloaded or
    drafted by `draft_original`."""
    from portraits.pipeline.teacher import DraftOptions, draft_original

    W = D.f23()
    world = D.request_world(tmp_path, monkeypatch,
                            [teacher(photo("d5-two", date="1900", precheck=TWO_PEOPLE))])
    first = run_teacher(world)
    assert first.published == [] and world.is_photo_set_aside("d5-two"), first
    stored = json.loads(world.rows("SELECT precheck FROM candidates WHERE candidate_id = ?",
                                   (world.copies["d5-two"].candidate_id,))[0]["precheck"])
    assert stored["passed"] is False
    prechecks = len(world.of("precheck"))

    outcome = draft_original(world.ctx, TID, D.make_copy(world, "d5-two"),
                             DraftOptions(run_id=W.RUN_ID))

    assert outcome.portrait_id is None
    assert (outcome.reason or "").startswith("pre-check:"), outcome
    assert "two people" in outcome.reason
    assert world.of("download") == [], "nothing downloaded"
    assert len(world.of("precheck")) == prechecks, "the stored verdict is used"
    assert portrait_rows(world) == []


def test_d5_a_try_link_to_a_copy_whose_stored_precheck_failed_is_refused_precheck_failed(
        tmp_path, monkeypatch):
    """Neon 5.11 (requests.py): a pasted link to a set-aside photograph is let through (PIP-12),
    and its stored failed pre-check refuses it `precheck_failed`; nothing is downloaded."""
    H = D.f45()
    world = D.request_world(tmp_path, monkeypatch,
                            [teacher(photo("d5-two", date="1900", precheck=TWO_PEOPLE))])
    run_teacher(world)
    prechecks = len(world.of("precheck"))
    the_item = link_item(world, 521, "d5-two")

    H.settle(world.ctx, the_item)

    row = H.request_row(world.ctx.db, the_item["id"])
    assert (row["status"], row["refused_reason"]) == ("refused", "precheck_failed"), row
    assert world.of("download") == []
    assert len(world.of("precheck")) == prechecks
    assert portrait_rows(world) == []


def test_d5_a_set_aside_photograph_comes_back_through_try_link(tmp_path, monkeypatch):
    """Neon 5.11 (requests.py), PIP-12: a photograph set aside after two failed drafts can be
    tried again through a library `try_link`; its draft passes now, so the request is done."""
    H = D.f45()
    drafts = [("likeness",), ("likeness",), "pass"]
    world = D.request_world(tmp_path, monkeypatch,
                            [teacher(photo("d5-back", date="1900", drafts=drafts))])
    first = run_teacher(world)
    assert first.published == [] and world.is_photo_set_aside("d5-back"), first
    the_item = link_item(world, 522, "d5-back")

    H.settle(world.ctx, the_item)

    row = H.request_row(world.ctx.db, the_item["id"])
    assert row["status"] == "done", row
    new = H.portrait(world.ctx.db, row["result_portrait_id"])
    assert new["candidate_id"] == world.copies["d5-back"].candidate_id
    assert new["request_id"] == the_item["id"] and new["status"] == "waiting"


def test_d5_a_try_link_draft_carries_its_replacement_into_publish_portrait(tmp_path,
                                                                          monkeypatch):
    """Neon 5.11 (requests.py): a `try_link` naming a waiting portrait publishes its new
    portrait with `replaces_waiting` already set (so a stop before settling can't seal a
    package without it), as a first draft (`attempt` 1)."""
    H = D.f45()
    world = D.request_world(tmp_path, monkeypatch, [
        teacher(photo("d5-old", date="1900")),
        teacher(photo("d5-link", date="1925"), tid=SPARE, name="D5 Spare", born=1850,
                died=1940),
    ])
    first = run_teacher(world)
    old = first.published[0]
    the_item = link_item(world, 523, "d5-link", portrait_id=old)
    calls = D.spy_publish(monkeypatch)

    H.settle(world.ctx, the_item)

    assert len(calls) == 1, calls
    at_publish = calls[0]["row"]
    assert at_publish["replaces_waiting"] == old, at_publish
    assert at_publish["replaces"] is None
    assert at_publish["attempt"] == 1, "a link's portrait is a first draft"
    assert at_publish["candidate_id"] == world.copies["d5-link"].candidate_id
    row = H.request_row(world.ctx.db, the_item["id"])
    assert row["status"] == "done" and row["result_portrait_id"] == calls[0]["portrait_id"]
    assert H.status(world.ctx.db, old) == "replaced"


def test_d5_a_try_again_draft_carries_the_librarys_corrections_into_publish_portrait(
        tmp_path, monkeypatch):
    """Neon 5.11 (teacher.py, requests.py), PIP-18: a `try_again` of a portrait the library
    corrected publishes its remake with the corrected date and best-known flag already on it."""
    from portraits.delivery.outbox import apply_item

    W = D.f23()
    H = D.f45()
    remake = ["pass", W.draft_answer(note_criterion=True)]
    world = D.request_world(tmp_path, monkeypatch,
                            [teacher(photo("d5-again", date="1900", drafts=remake))])
    ctx = world.ctx
    old = run_teacher(world).published[0]
    for n, (field, value) in enumerate((("approx_date", 1903), ("best_known", True))):
        assert apply_item(ctx, H.item(530 + n, "correct", TID, old, field=field,
                                      value=value)).outcome == "applied"
    the_item = H.item(533, "try_again", TID, old, note="The line cuts off the left ear.")
    calls = D.spy_publish(monkeypatch)

    H.settle(ctx, the_item)

    assert len(calls) == 1, calls
    at_publish = calls[0]["row"]
    date = json.loads(at_publish["approx_date"])
    known = json.loads(at_publish["best_known"])
    assert (date["value"], date["from"]) == (1903, "library"), date
    assert (known["value"], known["from"]) == (True, "library"), known
    assert at_publish["replaces_waiting"] == old
    row = H.request_row(ctx.db, the_item["id"])
    assert row["status"] == "done" and row["result_portrait_id"] == calls[0]["portrait_id"]


# --- 5.17 --------------------------------------------------------------------------------------


def _another_original(world, n, portrait_id):
    from portraits.delivery.outbox import apply_item

    H = D.f45()
    the_item = H.item(n, "another_original", TID, portrait_id)
    assert apply_item(world.ctx, the_item).outcome == "queued"
    return the_item


def _handle(world, the_item):
    from portraits.pipeline.requests import handle_request

    handle_request(world.ctx, the_item["id"])
    return D.f45().request_row(world.ctx.db, the_item["id"])


def test_d5_another_original_joins_a_set_aside_photograph_seen_again(tmp_path, monkeypatch):
    """Neon 5.17: the turned-down photograph, found again only as another source's copy, joins
    its set-aside self and isn't drafted again."""
    h = D.f48()
    world = D.request_world(tmp_path, monkeypatch, [teacher(
        photo("d5-a", copy_spec("d5-a1", date="1900"),
              copy_spec("d5-a2", source="wellcome", licence="cc_by", scale=1.3, date="1900")),
    )])
    h.hide(world, "d5-a2")
    old = run_teacher(world).published[0]
    the_item = _another_original(world, 541, old)
    h.hide(world, "d5-a1")
    h.reveal(world, "d5-a2")
    h.later_run(world)

    row = _handle(world, the_item)

    assert (row["status"], row["refused_reason"]) == ("refused", "no_candidates"), row
    assert "d5-a2" not in world.of("download"), "the turned-down photograph isn't drafted"
    assert "d5-a2" not in world.of("draft_check")
    assert world.photograph_of("d5-a2") == world.photograph_of("d5-a1"), "joined"
    assert [r["status"] for r in portrait_rows(world)] == ["turned_down"]


def test_d5_another_original_tries_the_next_copy_after_heavy_damage(tmp_path, monkeypatch):
    """Neon 5.17: when the next photograph's best copy fails its pre-check with heavy damage,
    its next copy is pre-checked and drafted (SRC-07, as `teacher.py` does)."""
    h = D.f48()
    world = D.request_world(tmp_path, monkeypatch, [teacher(
        photo("d5-first", date="1900"),
        photo("d5-d", copy_spec("d5-d1", date="1925", precheck=HEAVY),
              copy_spec("d5-d2", scale=0.8, date="1925")),
    )])
    h.hide(world, "d5-d1", "d5-d2")
    old = run_teacher(world).published[0]
    the_item = _another_original(world, 542, old)
    h.reveal(world, "d5-d1", "d5-d2")
    h.later_run(world)

    row = _handle(world, the_item)

    assert row["status"] == "done", row
    new = D.f45().portrait(world.ctx.db, row["result_portrait_id"])
    assert new["candidate_id"] == world.copies["d5-d2"].candidate_id
    assert world.of("precheck")[-2:] == ["d5-d1", "d5-d2"]
    assert not world.is_photo_set_aside("d5-d2")


def test_d5_another_original_chooses_the_next_photograph_by_the_date_spread(tmp_path,
                                                                           monkeypatch):
    """Neon 5.17, PIP-16: with live portraits from 1895 and 1898, the photograph from 1925 is
    chosen over a larger one from 1896."""
    h = D.f48()
    world = D.request_world(tmp_path, monkeypatch, [teacher(
        photo("d5-1895", date="1895"),
        photo("d5-1898", date="1898"),
        photo("d5-1900", date="1900"),
        photo("d5-1896", date="1896", size=(600, 800)),
        photo("d5-1925", date="1925"),
    )])
    h.hide(world, "d5-1896", "d5-1925")
    first = run_teacher(world)
    assert len(first.published) == 3, first
    by_key = {world.key_of_portrait(p): p for p in first.published}
    the_item = _another_original(world, 543, by_key["d5-1900"])
    h.reveal(world, "d5-1896", "d5-1925")
    h.later_run(world)

    row = _handle(world, the_item)

    assert row["status"] == "done", row
    assert world.key_of_portrait(row["result_portrait_id"]) == "d5-1925"
    assert "d5-1896" not in world.of("download")
