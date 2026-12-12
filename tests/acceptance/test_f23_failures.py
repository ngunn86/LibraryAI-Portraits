"""F-23: the failure policy and the limits of one teacher's run (PIP-02, PIP-10, PIP-11, PIP-12,
PIP-14, PIP-19, PIP-21, PIP-24), each on a small world of its own.

Covers these checks, one test each (two for the remake, which has two halves, and three
parameters for the clean stop):
- a photograph whose best copy fails for damage tries its next copy;
- the remake asks F-19 for a fresh copy (attempt 1); when no fresh copy can be made, the original
  is set aside at once;
- a failure a new copy can't change (the crop, or a cut-out limit on the original used alone)
  sets the original aside at once;
- at most 6 originals are drafted and 12 pre-checked per teacher per run;
- a second run never tries a set-aside photograph again;
- an original failing its pre-check is set aside, and no further call is made for it;
- with no size from the source, the `min_face_px` check is repeated on the downloaded original
  before the copy is made, and a face too small sets it aside;
- `ModelUnavailable`, `CapReached` or `TimeBudgetReached` stops the teacher cleanly: finished
  portraits stay published, nothing is set aside for it, and the result says why.

The shapes (`process_teacher`, `TeacherRunResult`, set-asides, the chain's models built by
`make_copy`) are fixed in `test_f23_main.py`'s docstring. Also fixed here:
- **Damage:** a pre-check that fails with `damage == "heavy"` sends F-23 to the photograph's
  next copy (SRC-07's order); the copy that failed isn't drafted, and the photograph isn't set
  aside while a copy is left. Any other pre-check failure sets the photograph aside, its reason
  holding the pre-check's reasons.
- **The remake** is a second `make_copy` for the same original with F-19's
  `CopyOptions(attempt=1, previous_route=<the failed draft's route>)`; in the world the edit
  fallback is ComfyUI's stand-in, which counts each `/prompt` as a `("comfy", key)` event. With
  `restore.edit_fallback.enabled` off and the cloud off, `make_copy` answers "no fresh copy"
  (route `none`) and the original is set aside without a second draft check.
- **Set aside at once, with no remake:** a draft whose only failed draft-check criterion is
  `crop`; and a draft refused by PIP-19's cut-out limits when its copy wasn't used
  (`CopyOutcome.used` false). A cut-out refusal never reaches the draft check.
- **Counting (PIP-11):** an original "reaches drafting" when its full original is downloaded for
  a draft; pre-check failures don't count toward the 6.
- **The clean stop:** the stopping exception (from any model call) ends `process_teacher`
  without raising; `stopped_by` names it (`"model_unavailable"`, `"cap_reached"`,
  `"time_budget_reached"`), `stop_detail` holds its message, the original being drafted isn't
  set aside, and nothing more is drafted for the teacher in this run.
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
TID = "thomas-troward"


@pytest.fixture(autouse=True)
def _forget_fakes():
    yield
    W.forget_fakes()


def teacher(*photos, born=1847, died=1916):
    return W.TeacherSpec(TID, "Thomas Troward", born, died, photos=list(photos),
                         wikidata_qid="Q9900002304")


def photo(key, *, date=None, source="loc", licence="no_known_restrictions", p18=False, **kw):
    copy = W.CopySpec(key, source=source, licence=licence, date=date,
                      matched_by="wikidata_p18" if p18 else "name_dates", **kw)
    return W.PhotoSpec(key, [copy])


def run(world):
    from portraits.pipeline.teacher import process_teacher

    return process_teacher(world.ctx, TID, run_id=W.RUN_ID)


def no_work_on(world, key, kinds=("download", "upscale", "matte", "draft_check", "comfy")):
    for kind in kinds:
        assert key not in world.of(kind), f"{kind} was done for {key}"


# --- pre-check ---------------------------------------------------------------------------------


def test_f23_a_photograph_whose_best_copy_fails_for_damage_tries_its_next_copy(
    tmp_path, monkeypatch
):
    best = W.CopySpec("dm-best", source="loc", date="1900", matched_by="wikidata_p18",
                      precheck={"damage": "heavy"})
    other = W.CopySpec("dm-next", source="commons", licence="public_domain", date="1900",
                       scale=0.8)
    world = W.build(tmp_path, monkeypatch, [teacher(W.PhotoSpec("dm", [best, other]))])
    result = run(world)
    assert world.of("precheck") == ["dm-best", "dm-next"]
    no_work_on(world, "dm-best")
    assert world.portrait_keys(TID) == ["dm-next"]
    assert result.published and result.set_aside == []
    assert not world.is_photo_set_aside("dm-next")


def test_f23_an_original_failing_its_precheck_is_set_aside_and_no_further_call_is_made_for_it(
    tmp_path, monkeypatch
):
    fails = photo("pc-caption", date="1900", p18=True,
                  precheck={"caption_text": "Portrait of Someone Else",
                            "caption_names": "Someone Else"})
    world = W.build(tmp_path, monkeypatch, [teacher(fails, photo("pc-ok", date="1910"))])
    result = run(world)
    assert world.of("precheck").count("pc-caption") == 1
    no_work_on(world, "pc-caption")
    assert world.copies["pc-caption"].file_url not in world.server.requests
    pid = world.photograph_of("pc-caption")
    assert result.set_aside == [pid]
    reason = world.set_aside(TID)[pid]["set_aside_reason"]
    assert "Someone Else" in reason
    assert world.portrait_keys(TID) == ["pc-ok"]


def test_f23_with_no_size_the_face_is_checked_again_on_the_download_and_a_small_one_is_set_aside(
    tmp_path, monkeypatch
):
    """The source gives no width or height, so the pre-check can't size the face; the original
    downloaded is 250 x 330, its face about 69 px wide, under min_face_px (90)."""
    small = W.PhotoSpec("ns-small", [W.CopySpec("ns-small", date="1900",
                                                matched_by="wikidata_p18", sized=False)],
                        size=(250, 330))
    world = W.build(tmp_path, monkeypatch, [teacher(small, photo("ns-ok", date="1912"))])
    result = run(world)
    assert "ns-small" in world.of("precheck")
    assert "ns-small" in world.of("download")
    no_work_on(world, "ns-small", kinds=("upscale", "matte", "draft_check", "comfy"))
    pid = world.photograph_of("ns-small")
    assert pid in result.set_aside
    assert world.set_aside(TID)[pid]["set_aside_reason"].strip()
    assert world.portrait_keys(TID) == ["ns-ok"]


# --- the remake --------------------------------------------------------------------------------


def test_f23_the_remake_asks_for_a_fresh_copy_and_a_passing_remake_is_published(
    tmp_path, monkeypatch
):
    world = W.build(tmp_path, monkeypatch,
                    [teacher(photo("rm", date="1900", p18=True, drafts=[("likeness",), "pass"]))])
    result = run(world)
    kinds = [e[0] for e in world.events if e[1] == "rm"]
    first_check = kinds.index("draft_check")
    assert kinds.count("draft_check") == 2
    assert kinds.count("comfy") == 1
    assert first_check < kinds.index("comfy")  # the fresh copy is asked for after the failure
    assert world.portrait_keys(TID) == ["rm"]
    rec = world.record(result.published[0])
    assert rec["portrait"]["made_with"]["enhance_route"] == "edit_fallback"
    assert rec["portrait"]["attempt"] == 2
    assert result.set_aside == []


def test_f23_when_no_fresh_copy_can_be_made_the_original_is_set_aside_at_once(
    tmp_path, monkeypatch
):
    world = W.build(tmp_path, monkeypatch,
                    [teacher(photo("nf", date="1900", p18=True, drafts=[("likeness",), "pass"]))],
                    overrides={"restore.edit_fallback.enabled": False})
    result = run(world)
    assert world.of("draft_check").count("nf") == 1
    assert world.of("comfy") == []
    assert result.published == []
    assert result.set_aside == [world.photograph_of("nf")]
    assert world.portraits(TID) == []


# --- failures a new copy can't change ----------------------------------------------------------


def test_f23_a_crop_failure_sets_the_original_aside_at_once(tmp_path, monkeypatch):
    """The edit fallback is on and would make a passing remake; it is never asked."""
    world = W.build(tmp_path, monkeypatch,
                    [teacher(photo("cr", date="1900", p18=True, drafts=[("crop",), "pass"]))])
    result = run(world)
    assert world.of("draft_check").count("cr") == 1
    assert "cr" not in world.of("comfy")
    assert result.set_aside == [world.photograph_of("cr")]
    assert world.portraits(TID) == []


def test_f23_a_cutout_limit_on_the_original_used_alone_sets_it_aside_at_once(
    tmp_path, monkeypatch
):
    """The chain's copy can't be aligned (noise), so the original is used alone; its cut-out
    breaks PIP-19; the edit fallback, tried once inside make_copy, fails. No remake follows: one
    ComfyUI request in all, and no draft check."""
    world = W.build(tmp_path, monkeypatch,
                    [teacher(photo("co", date="1900", p18=True, upscale="noise", matte="bad",
                                   comfy="fail"))])
    result = run(world)
    assert world.of("comfy").count("co") == 1
    assert "co" not in world.of("draft_check")
    assert world.of("upscale").count("co") == 1
    assert result.set_aside == [world.photograph_of("co")]
    assert world.portraits(TID) == []


# --- the caps ----------------------------------------------------------------------------------


def test_f23_at_most_6_originals_are_drafted_and_12_prechecked_per_teacher_per_run(
    tmp_path, monkeypatch
):
    """Fourteen photographs pass the pre-check; every draft fails (no remake: the edit fallback
    is off), so each slot keeps asking for the next photograph."""
    photos = [photo(f"cap{i:02d}", date=str(1880 + 3 * i), drafts=[("likeness",)])
              for i in range(14)]
    world = W.build(tmp_path, monkeypatch, [teacher(*photos, died=1930)],
                    overrides={"restore.edit_fallback.enabled": False})
    result = run(world)
    prechecked = world.of("precheck")
    assert len(prechecked) == len(set(prechecked)) == 12
    drafted = world.of("draft_check")
    assert len(drafted) == len(set(drafted)) == 6
    assert len(world.of("download")) == 6
    assert set(world.of("download")) == set(drafted)
    assert len(result.set_aside) == 6
    assert result.published == [] and world.portraits(TID) == []


# --- the second run ----------------------------------------------------------------------------


def test_f23_a_second_run_never_tries_a_set_aside_photograph_again(tmp_path, monkeypatch):
    world = W.build(tmp_path, monkeypatch, [teacher(
        photo("sr-crop", date="1900", p18=True, drafts=[("crop",)]),
        photo("sr-ok", date="1915"),
    )])
    first = run(world)
    assert first.set_aside == [world.photograph_of("sr-crop")]
    assert world.portrait_keys(TID) == ["sr-ok"]
    mark = len(world.events)

    second = run(world)
    later = [e for e in world.events[mark:] if e[1] == "sr-crop"]
    assert [e for e in later if e[0] != "preview"] == []
    assert second.published == []
    assert world.portrait_keys(TID) == ["sr-ok"]  # nor is a photograph with a portrait redrafted
    assert world.is_photo_set_aside("sr-crop")


# --- stopping cleanly --------------------------------------------------------------------------


def _stops():
    from portraits.models.client import ModelUnavailable
    from portraits.models.ledger import CapReached, TimeBudgetReached

    return {
        "model_unavailable": ModelUnavailable("F-23 stub: the local server didn't answer"),
        "cap_reached": CapReached("night", "F-23 stub: the night's cap is reached"),
        "time_budget_reached": TimeBudgetReached("F-23 stub: the night's card time is used"),
    }


@pytest.mark.parametrize("stop", ["model_unavailable", "cap_reached", "time_budget_reached"])
def test_f23_a_model_stop_ends_the_teacher_cleanly_keeping_what_was_published(
    stop, tmp_path, monkeypatch
):
    """P18 (1900) is published; the next draft check (1930, the better of the two left) raises;
    1950 is never drafted."""
    exc = _stops()[stop]
    world = W.build(tmp_path, monkeypatch, [teacher(
        photo("st-p18", date="1900", p18=True),
        W.PhotoSpec("st-1930", [W.CopySpec("st-1930", date="1930", drafts=[exc])],
                    size=(538, 714)),
        photo("st-1950", date="1950", source="wellcome", licence="cc_by"),
    )])
    result = run(world)
    assert result.stopped_by == stop
    assert result.stop_detail and str(exc) in result.stop_detail
    assert len(result.published) == 1
    assert world.portrait_keys(TID) == ["st-p18"]
    assert world.portraits(TID)[0]["status"] == "waiting"
    assert result.set_aside == [] and world.set_aside(TID) == {}
    assert "st-1950" not in world.of("download")
    assert "st-1950" not in world.of("draft_check")
