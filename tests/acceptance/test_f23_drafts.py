"""F-23: one draft at a time: `make_draft` (for the trial), `draft_original` (for the library's
requests) and the set-aside records (`failures.py`).

Covers these checks:
- `make_draft` writes no portrait, candidate or `changes` row (and nothing in the archive);
- `draft_original` drafts one given copy with a note and a fresh copy (the attempt counted up),
  and publishes it with `replaces` or `replaces_waiting` when given;
and fixes the shapes of `make_draft`'s options and failure, and of `record_failure` and
`is_set_aside` (PIP-12).

Shapes these tests fix (agreeing with `test_f23_main.py`, `test_f23_failures.py` and
`test_f23_choose.py`):

Module `portraits.pipeline.teacher`:
- `DraftOptions` (a dataclass, built with keywords, every field optional): `attempt: int = 0`
  (0-based, as F-19's `CopyOptions`: 0 the first draft, 1 a remake), `note: str | None = None`
  (a library `try_again` note: sent to `make_copy` and to F-21's draft check), `force_route:
  str | None = None` and `blend: bool = True` (the trial's: F-19's forced route; with `blend`
  false the copy is made and kept but not blended), `previous_route: str | None = None` (F-19's,
  on a remake), `replaces`, `replaces_waiting`, `request_id` (all `str | None = None`; only
  `draft_original` uses them).
- `make_draft(ctx, original, opts) -> Draft`:
  - `original` is read by attribute only: `data` (the original file's bytes, as downloaded),
    `teacher_id`, `candidate_id`, `face_box` (the pre-check's face box in the original's pixels,
    `[x0, y0, x1, y1]`, or None), `damage` (the pre-check's rating), `run_id` (or None),
    `approx_date` (the contract's dict) and `best_known` (bool). The tests pass a
    `SimpleNamespace`.
  - It finds the face (F-12's `find_face`, the pre-check's box as `pre_box`), makes the copy
    (F-19's `make_copy`, without `upscaler` or `matter`), renders (F-41's `render_portrait`),
    checks the cut-out limits and runs the draft check (F-21's `draft_check`).
  - A passing draft is returned as F-24's `portraits.pipeline.portrait.Draft`, ready for
    `publish_portrait`: `attempt` is `opts.attempt + 1` (F-24 counts from 1),
    `enhance_route` is the copy's route (`local_chain`, `edit_fallback`, `cloud_edit`, or `none`
    when no copy was made), `enhanced_used` is whether the copy was blended into the dots,
    `approx_date` and `best_known` are taken from `original` (best_known as
    `{"value": original.best_known, "from": "tool"}`).
  - A failing draft raises `DraftFailed` (in the same module), with `.kind`: `"face_too_small"`,
    `"no_copy"` (a remake with no fresh copy), `"cutout"` (PIP-19) or `"check"` (the draft
    check; `.verdict` is F-21's `DraftVerdict`, whose `failed` names the criteria); `.copy` is
    F-19's `CopyOutcome` when one was made.
  - It publishes nothing: no `portraits`, `candidates` or `changes` row, no file in the archive
    store (the step cache and the time ledger may gain rows).
- `draft_original(ctx, teacher_id, copy, opts) -> DraftOutcome`:
  - `copy` is F-11's `Copy` (from `gather_photographs`); its rights-log row holds its pre-check
    (`candidates.precheck`).
  - With `opts.replaces` or `opts.replaces_waiting` naming a portrait, the new draft's attempt
    is counted up from that portrait's (`make_copy` gets `attempt` = the old record's attempt,
    a remake, and `previous_route` = the old record's `made_with.enhance_route`), so the copy
    is a fresh one from the next route; `opts.note` goes to the copy and the draft check.
  - A passing draft is published (F-24) with `replaces`, `replaces_waiting` and `request_id`
    from `opts`.
  - `DraftOutcome`: `portrait_id` (the new portrait, or None when nothing was published) and
    `reason` (None when published, else why not).

Module `portraits.pipeline.failures`:
- `record_failure(ctx, photograph_id, candidate_id, reason, *, run_id=None) -> None`: sets the
  photograph aside: `photographs.set_aside_reason` (the reason), `set_aside_at` (`ctx.clock`'s
  now, as F-04's `utc_iso`), `set_aside_run_id`; and the copy's rights-log row:
  `candidates.outcome = 'set_aside'`, `outcome_reason` (the reason). One transaction.
- `is_set_aside(db, photograph_id) -> bool`.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f23"


def load_world():
    name = "f23_world"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "world.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


W = load_world()
TID = "thomas-troward"
NOTE = "Please keep more of the shoulders and lighten the background"


@pytest.fixture(autouse=True)
def _forget_fakes():
    yield
    W.forget_fakes()


def one_photo_world(tmp_path, monkeypatch, *, drafts=("pass",), overrides=None):
    spec = W.TeacherSpec(TID, "Thomas Troward", 1847, 1916, wikidata_qid="Q9900002304", photos=[
        W.PhotoSpec("dr", [W.CopySpec("dr", date="1900", matched_by="wikidata_p18",
                                      drafts=list(drafts))]),
    ])
    return W.build(tmp_path, monkeypatch, [spec], overrides=overrides)


def original_of(world, key="dr"):
    c = world.copies[key]
    return SimpleNamespace(
        data=c.original,
        teacher_id=c.teacher_id,
        candidate_id=c.candidate_id,
        face_box=list(c.box),
        damage="light",
        run_id=W.RUN_ID,
        approx_date={"value": 1900, "precision": "year", "from": "source"},
        best_known=True,
    )


def archive_files(world) -> list[Path]:
    root = world.store.root
    return sorted(p for p in root.rglob("*") if p.is_file() and "portraits" in p.parts)


def test_f23_make_draft_writes_no_portrait_candidate_or_changes_row(tmp_path, monkeypatch):
    from portraits.pipeline.portrait import Draft
    from portraits.pipeline.teacher import DraftOptions, make_draft

    world = one_photo_world(tmp_path, monkeypatch)
    before = world.counts()
    draft = make_draft(world.ctx, original_of(world), DraftOptions())
    assert isinstance(draft, Draft)
    assert set(draft.images) == {"white-1000", "white-500", "bw-1000", "bw-500"}
    assert draft.candidate_id == world.copies["dr"].candidate_id
    assert draft.attempt == 1
    assert draft.enhance_route == "local_chain"
    assert draft.best_known == {"value": True, "from": "tool"}
    assert world.of("draft_check") == ["dr"]
    assert world.counts() == before
    assert world.counts()["portraits"] == world.counts()["candidates"] == 0
    assert world.counts()["changes"] == 0
    assert archive_files(world) == []


def test_f23_a_failing_make_draft_raises_draft_failed_and_writes_nothing(tmp_path, monkeypatch):
    from portraits.pipeline.teacher import DraftFailed, DraftOptions, make_draft

    world = one_photo_world(tmp_path, monkeypatch, drafts=[("likeness",)])
    before = world.counts()
    with pytest.raises(DraftFailed) as caught:
        make_draft(world.ctx, original_of(world), DraftOptions())
    assert caught.value.kind == "check"
    assert caught.value.verdict.failed == ["likeness"]
    assert world.counts() == before
    assert archive_files(world) == []


def test_f23_make_draft_takes_the_trials_forced_route_and_blend(tmp_path, monkeypatch):
    from portraits.pipeline.teacher import DraftOptions, make_draft

    world = one_photo_world(tmp_path, monkeypatch)
    draft = make_draft(world.ctx, original_of(world),
                       DraftOptions(force_route="edit_fallback", blend=False))
    assert draft.enhance_route == "edit_fallback"
    assert draft.enhanced is not None
    assert draft.enhanced_used is False
    assert world.of("comfy") == ["dr"]
    assert world.of("upscale") == []  # the forced route alone: the chain isn't run


def _first_portrait(world):
    from portraits.pipeline.teacher import process_teacher

    result = process_teacher(world.ctx, TID, run_id=W.RUN_ID)
    assert len(result.published) == 1
    pid = result.published[0]
    assert world.record(pid)["portrait"]["made_with"]["enhance_route"] == "local_chain"
    return pid


def _copy(world, key="dr"):
    from portraits.sources.candidates import gather_photographs

    photos = gather_photographs(world.ctx, W.teacher_row(world, TID))
    return next(c for p in photos for c in p.copies if c.candidate_id ==
                world.copies[key].candidate_id)


@pytest.mark.parametrize("status, field", [("waiting", "replaces_waiting"),
                                           ("approved", "replaces")])
def test_f23_draft_original_drafts_a_fresh_copy_with_the_note_and_publishes_it_in_place(
    status, field, tmp_path, monkeypatch
):
    from portraits.pipeline.teacher import DraftOptions, draft_original

    world = one_photo_world(tmp_path, monkeypatch)
    old = _first_portrait(world)
    if status == "approved":
        world.ctx.db.execute("UPDATE portraits SET status = 'approved' WHERE portrait_id = ?",
                             (old,))
        world.ctx.db.commit()
    old_attempt = world.record(old)["portrait"]["attempt"]
    mark = len(world.models.requests)
    comfy_before = len(world.server.prompts)

    outcome = draft_original(world.ctx, TID, _copy(world),
                             DraftOptions(note=NOTE, request_id="req-f23-1", **{field: old}))
    assert outcome.reason is None
    assert outcome.portrait_id and outcome.portrait_id != old
    rec = world.record(outcome.portrait_id)
    other = "replaces" if field == "replaces_waiting" else "replaces_waiting"
    assert rec["portrait"][field] == old
    assert rec["portrait"][other] is None
    assert rec["request_id"] == "req-f23-1"
    assert rec["portrait"]["attempt"] == old_attempt + 1
    # a fresh copy from the next route, with the note
    assert rec["portrait"]["made_with"]["enhance_route"] == "edit_fallback"
    assert len(world.server.prompts) == comfy_before + 1
    assert NOTE in W.prompt_texts(world)[-1]
    checks = [r for r in world.models.requests[mark:] if r.step == "draft_check"]
    assert checks and all(r.note == NOTE for r in checks)
    assert json.loads(world.ctx.db.execute(
        "SELECT made_with FROM portraits WHERE portrait_id = ?", (outcome.portrait_id,)
    ).fetchone()[0])["enhance_route"] == "edit_fallback"
    # the old portrait is left as it was (the library decides on the new one)
    assert world.ctx.db.execute("SELECT status FROM portraits WHERE portrait_id = ?",
                                (old,)).fetchone()[0] == status


def test_f23_record_failure_sets_the_photograph_aside_with_its_reason_date_and_run():
    from portraits.context import FakeClock, make_test_ctx
    from portraits.db.store import open_test_db, utc_iso
    from portraits.pipeline.failures import is_set_aside, record_failure

    db = open_test_db()
    db.execute("INSERT INTO teachers (teacher_id, name) VALUES (?, ?)", (TID, "Thomas Troward"))
    db.execute("INSERT INTO photographs (photograph_id, teacher_id) VALUES (?, ?)",
               (f"{TID}-ph1", TID))
    db.execute("INSERT INTO photographs (photograph_id, teacher_id) VALUES (?, ?)",
               (f"{TID}-ph2", TID))
    db.execute("INSERT INTO candidates (candidate_id, teacher_id, photograph_id, source,"
               " source_id) VALUES (?, ?, ?, 'loc', 'f23-x')", ("loc:f23-x", TID, f"{TID}-ph1"))
    db.commit()
    clock = FakeClock()
    ctx = make_test_ctx(db=db, clock=clock)

    assert is_set_aside(db, f"{TID}-ph1") is False
    record_failure(ctx, f"{TID}-ph1", "loc:f23-x", "two failed drafts", run_id=7)
    assert is_set_aside(db, f"{TID}-ph1") is True
    assert is_set_aside(db, f"{TID}-ph2") is False
    row = db.execute("SELECT set_aside_reason, set_aside_at, set_aside_run_id FROM photographs"
                     " WHERE photograph_id = ?", (f"{TID}-ph1",)).fetchone()
    assert tuple(row) == ("two failed drafts", utc_iso(clock.now()), 7)
    cand = db.execute("SELECT outcome, outcome_reason FROM candidates"
                      " WHERE candidate_id = 'loc:f23-x'").fetchone()
    assert tuple(cand) == ("set_aside", "two failed drafts")
