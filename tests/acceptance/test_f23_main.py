"""F-23: one teacher end to end: the main example, the failure example, and the checks a normal
run shows (PIP-01, PIP-11, PIP-12, PIP-16, PIP-18, PIP-21).

Covers, on one run of the shared stub world (`tests/fixtures/f23/world.py`,
`standard_teachers()`, all three teachers, each processed once with `run_id=world.RUN_ID`):
- the main example: five different photographs give three portraits, the P18 one first, then
  the best-quality dated one at least 10 years from those chosen (`charles-fillmore`);
- the failure example: a draft failing twice sets its original aside, and the next photograph
  is tried (`ernest-holmes`);
- the best copies are pre-checked before any photograph is chosen;
- full originals are downloaded only for the photographs chosen;
- a source date beats an estimated one; an estimate uses the birth year (`emma-curtis-hopkins`).

Shapes these tests fix (the card names the functions and modules; where it is silent, the
plainest choice). The rest of F-23's shapes are fixed in `test_f23_failures.py`,
`test_f23_choose.py` and `test_f23_drafts.py`; all four files agree.

Module `portraits.pipeline.teacher`:
- `process_teacher(ctx, teacher_id, *, run_id=None) -> TeacherRunResult`.
  - `ctx` is F-04's `Ctx`; the teacher's `teachers` row is in `ctx.db`. `run_id` (keyword,
    optional) is the run's id (F-25 passes it); it goes into every model request, the time
    ledger and each set-aside's `set_aside_run_id`.
  - It follows PIP-21's steps: F-11's `gather_photographs(ctx, teacher)` (the teacher as an
    object with the `teachers` row's columns); F-18's `precheck` on each photograph's best copy
    (the preview, re-encoded as image bytes; the copy's width and height from the source;
    `teacher_id`; `run_id`), at most 12 per teacher per run; F-23's `choose_photographs` for the
    open slots; F-11's `download_original` only for a chosen copy; one draft (F-23's
    `make_draft`) and, if it fails, at most one remake; F-24's `publish_portrait` for a passed
    draft.
  - The pre-check's verdict is kept on the copy's rights-log row: `candidates.precheck` (JSON,
    F-18's `PrecheckVerdict.as_dict()`) and `candidates.medium`.
  - Open slots: 3 (PIP-14: `max_portraits_per_teacher`; the settings have no such key, so the 3,
    6 and 12 of PIP-11 and PIP-14 are constants in F-23's code) less the teacher's portraits
    whose status is `waiting` or `approved`. A photograph that already has a `waiting` or
    `approved` portrait is never drafted again by `process_teacher`.
  - The chain's two models: F-23 never builds them itself; it calls F-19's `make_copy` without
    `upscaler` or `matter`, so `make_copy` builds them from settings when it needs them. The
    tests replace `portraits.restore.upscale.Upscaler` and `portraits.restore.matte.Matter` with
    the world's stand-ins (monkeypatched module attributes).
- `TeacherRunResult` (read by attribute): `teacher_id` (str); `published` (list of the portrait
  ids published this run, in the order they were published); `set_aside` (list of the
  photograph ids set aside this run); `stopped_by` (None when the teacher's work finished, else
  `"model_unavailable"`, `"cap_reached"` or `"time_budget_reached"`); `stop_detail` (None, or the
  stopping exception's message).
- Portraits are F-24's: `portraits` rows (status `waiting` once published) and `record.json`
  in the archive store. The record's `portrait.approx_date` is the contract's
  `{"value", "precision", "from"}`: `from` is `"source"` for the source's own date and
  `"estimate"` for the pre-check's `estimated_age` plus the teacher's `born`.
  `portrait.best_known.value` is true for the P18 photograph's portrait.
- Set-asides (PIP-12): the photograph's `photographs` row gets `set_aside_reason` (non-empty
  text), `set_aside_at` and `set_aside_run_id`; F-11 then leaves it out of every later gather.

The world (see `tests/fixtures/f23/README.md`): fake sources registered as F-11's tests do, the
previews and originals and a ComfyUI stand-in served through F-06's client over an
`httpx.MockTransport`, the check model through F-17's `stub_model_client`, the chain's models
replaced by stand-ins. Each copy has its own pixel size, which is how every stand-in knows which
copy it was given; `world.events` lists what happened, in order.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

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


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    """The shared world, each teacher processed once: {"world", "results", "events"}."""
    from portraits.pipeline.teacher import process_teacher

    mp = pytest.MonkeyPatch()
    try:
        world = W.build(tmp_path_factory.mktemp("f23-shared"), mp, W.standard_teachers())
        results = {}
        for tid in ("charles-fillmore", "emma-curtis-hopkins", "ernest-holmes"):
            results[tid] = process_teacher(world.ctx, tid, run_id=W.RUN_ID)
        yield {"world": world, "results": results}
    finally:
        mp.undo()
        W.forget_fakes()


def _keys(world, teacher_prefix: str, kind: str) -> list[str]:
    return [k for k in world.of(kind) if k and k.startswith(teacher_prefix)]


def test_f23_five_different_photographs_give_three_portraits_p18_first_then_spread(shared):
    """Main example: P18 (1900) first, then 1920 (the largest, 1905, is only 5 years away),
    then 1935; the undated one waits."""
    world, result = shared["world"], shared["results"]["charles-fillmore"]
    assert result.stopped_by is None
    assert len(result.published) == 3
    keys = [world.key_of_portrait(pid) for pid in result.published]
    assert keys == ["cf-p18", "cf-1920", "cf-1935"]
    assert [r["portrait_id"] for r in world.portraits("charles-fillmore")] == sorted(
        result.published, key=lambda p: int(p.rsplit("-", 1)[1])
    )
    first = world.record(result.published[0])
    assert first["portrait"]["best_known"]["value"] is True
    assert all(world.record(p)["portrait"]["best_known"]["value"] is False
               for p in result.published[1:])
    assert result.set_aside == []


def test_f23_the_best_copies_are_prechecked_before_any_photograph_is_chosen(shared):
    world = shared["world"]
    events = [e for e in world.events if e[1] and e[1].startswith("cf-")]
    prechecks = [i for i, e in enumerate(events) if e[0] == "precheck"]
    downloads = [i for i, e in enumerate(events) if e[0] == "download"]
    drafts = [i for i, e in enumerate(events) if e[0] in ("upscale", "matte", "draft_check")]
    assert sorted(_keys(world, "cf-", "precheck")) == sorted(
        ["cf-p18", "cf-1905", "cf-1920", "cf-1935", "cf-undated"]
    )
    assert downloads and drafts
    assert max(prechecks) < min(downloads)
    assert max(prechecks) < min(drafts)
    # every pre-check was of the copy's preview, recorded on its rights-log row
    rows = world.rows("SELECT candidate_id, precheck, medium FROM candidates"
                      " WHERE teacher_id = 'charles-fillmore'")
    assert rows and all(r["precheck"] and r["medium"] == "photograph" for r in rows)


def test_f23_full_originals_are_downloaded_only_for_the_photographs_chosen(shared):
    world = shared["world"]
    assert sorted(_keys(world, "cf-", "download")) == ["cf-1920", "cf-1935", "cf-p18"]
    for key in ("cf-1905", "cf-undated"):
        assert world.copies[key].file_url not in world.server.requests
        assert key not in world.of("upscale") and key not in world.of("draft_check")


def test_f23_a_draft_failing_twice_sets_its_original_aside_and_the_next_photograph_is_tried(
    shared,
):
    """Failure example: 1940 fails its draft check, is remade once through the edit fallback
    (ComfyUI's stand-in), fails again and is set aside; 1912 takes the freed slot."""
    world, result = shared["world"], shared["results"]["ernest-holmes"]
    assert result.stopped_by is None
    assert world.of("draft_check").count("eo-1940") == 2
    assert world.of("comfy").count("eo-1940") == 1
    photo = world.photograph_of("eo-1940")
    assert result.set_aside == [photo]
    row = world.set_aside("ernest-holmes")[photo]
    assert row["set_aside_reason"].strip()
    assert row["set_aside_at"]
    assert row["set_aside_run_id"] == W.RUN_ID
    assert world.portrait_keys("ernest-holmes") == ["eo-p18", "eo-1950", "eo-1912"]
    assert len(result.published) == 3
    # nothing of the set-aside original was published
    candidate = world.copies["eo-1940"].candidate_id
    assert all(r["candidate_id"] != candidate
               for r in world.portraits("ernest-holmes", statuses=("waiting", "approved")))


def test_f23_a_source_date_beats_an_estimated_one_and_an_estimate_uses_the_birth_year(shared):
    world, result = shared["world"], shared["results"]["emma-curtis-hopkins"]
    assert result.stopped_by is None
    dates = {}
    for pid in result.published:
        dates[world.key_of_portrait(pid)] = world.record(pid)["portrait"]["approx_date"]
    # "c. 1890" from the source, though the pre-check estimated 60 (1849 + 60 = 1909)
    assert dates["eh-p18"]["value"] == 1890
    assert dates["eh-p18"]["from"] == "source"
    # no source date: the estimate, 50, plus the birth year 1849
    assert dates["eh-estimate"]["value"] == 1899
    assert dates["eh-estimate"]["from"] == "estimate"
