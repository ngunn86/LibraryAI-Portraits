"""F-48 builder's edge tests: a set-aside photograph seen again under a new copy only, and a
better copy whose draft fails."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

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


def _world(tmp_path, monkeypatch, **twice):
    from portraits.pipeline.teacher import process_teacher

    world = W.build(tmp_path, monkeypatch, [W.TeacherSpec(
        TID, "Lowell Fillmore", 1882, 1975, wikidata_qid="Q9900004801",
        photos=[W.PhotoSpec("lf", [W.CopySpec("lf-small", scale=0.49, date="1925"),
                                   W.CopySpec("lf-2x", scale=1.0, date="1925", **twice)],
                            size=(760, 1000))],
    )])
    h.hide(world, "lf-2x")
    process_teacher(world.ctx, TID, run_id=W.RUN_ID)
    (old,) = h.all_portraits(world, TID)
    return world, old["portrait_id"]


def _run(world):
    from portraits.pipeline.teacher import process_teacher

    h.later_run(world)
    return process_teacher(world.ctx, TID, run_id=W.RUN_ID)


def test_f48_a_do_not_use_photograph_found_again_only_through_a_new_copy_never_returns(
    tmp_path, monkeypatch
):
    world, old = _world(tmp_path, monkeypatch)
    h.turn_down(world, old, "do_not_use")
    photograph = h.row(world, old)["photograph_id"]
    h.hide(world, "lf-small")  # the sources no longer list the turned-down copy
    h.reveal(world, "lf-2x")
    events = len(world.events)

    result = _run(world)

    assert result.published == []
    assert [r["portrait_id"] for r in h.all_portraits(world, TID)] == [old]
    assert world.photograph_of("lf-2x") == photograph  # joined the set-aside photograph
    later = world.events[events:]
    assert ("download", "lf-2x") not in later
    assert ("draft_check", "lf-2x") not in later


def test_f48_a_better_copy_whose_draft_fails_sets_aside_only_that_copy(tmp_path, monkeypatch):
    world, old = _world(tmp_path, monkeypatch, drafts=[("crop",)])
    h.approve(world, old)
    h.reveal(world, "lf-2x")

    result = _run(world)

    assert result.published == [] and result.set_aside == []
    assert not world.is_photo_set_aside("lf-small")
    assert h.row(world, old)["status"] == "approved"
    outcome = world.rows("SELECT outcome FROM candidates WHERE candidate_id = ?",
                         (world.copies["lf-2x"].candidate_id,))[0]["outcome"]
    assert outcome == "set_aside"

    events = len(world.events)
    _run(world)  # the failed copy isn't tried again
    assert ("download", "lf-2x") not in world.events[events:]


def _three(tmp_path, monkeypatch):
    """lf-small (0.49x) first, approved; lf-2x (1.0x), lf-12 (1.2x) and lf-more (1.6x) hidden."""
    from portraits.pipeline.teacher import process_teacher

    world = W.build(tmp_path, monkeypatch, [W.TeacherSpec(
        TID, "Lowell Fillmore", 1882, 1975, wikidata_qid="Q9900004801",
        photos=[W.PhotoSpec("lf", [W.CopySpec("lf-small", scale=0.49, date="1925"),
                                   W.CopySpec("lf-2x", scale=1.0, date="1925"),
                                   W.CopySpec("lf-12", scale=1.2, date="1925"),
                                   W.CopySpec("lf-more", scale=1.6, date="1925")],
                            size=(760, 1000))],
    )])
    h.hide(world, "lf-2x", "lf-12", "lf-more")
    process_teacher(world.ctx, TID, run_id=W.RUN_ID)
    (old,) = h.all_portraits(world, TID)
    h.approve(world, old["portrait_id"])
    h.reveal(world, "lf-2x")
    result = _run(world)
    (offer,) = result.published
    assert h.row(world, offer)["replaces"] == old["portrait_id"]
    return world, old["portrait_id"], offer


def test_f48_a_better_copy_offer_turned_down_as_do_not_use_is_never_offered_again(
    tmp_path, monkeypatch
):
    world, old, offer = _three(tmp_path, monkeypatch)
    h.turn_down(world, offer, "do_not_use")
    h.reveal(world, "lf-more")
    events = len(world.events)

    assert _run(world).published == []
    assert ("download", "lf-more") not in world.events[events:]
    assert h.row(world, old)["status"] == "approved"


def test_f48_after_an_offer_turned_down_for_quality_only_a_copy_clearly_better_than_it_comes_once(
    tmp_path, monkeypatch
):
    world, old, offer = _three(tmp_path, monkeypatch)
    h.turn_down(world, offer, "quality")
    h.reveal(world, "lf-12")  # 2.4x the approved copy, but only 1.2x the turned-down one
    events = len(world.events)
    assert _run(world).published == []
    assert ("download", "lf-12") not in world.events[events:]

    h.reveal(world, "lf-more")  # 1.6x the turned-down one: offered once
    (again,) = _run(world).published
    assert world.key_of_candidate(h.row(world, again)["candidate_id"]) == "lf-more"
    assert h.row(world, again)["replaces"] == old

    h.turn_down(world, again, "quality")
    assert _run(world).published == []  # two turn-downs: never again


def test_f48_offer_prechecks_count_toward_the_runs_twelve(tmp_path, monkeypatch):
    import portraits.pipeline.teacher as teacher

    world, old = _world(tmp_path, monkeypatch)
    h.approve(world, old)
    h.reveal(world, "lf-2x")
    monkeypatch.setattr(teacher, "MAX_PRECHECKED_PER_RUN", 0)
    events = len(world.events)

    result = _run(world)

    assert result.published == [] and result.prechecked == 0
    assert ("precheck", "lf-2x") not in world.events[events:]

    monkeypatch.setattr(teacher, "MAX_PRECHECKED_PER_RUN", 12)
    result = _run(world)
    assert result.prechecked == 1 and len(result.published) == 1
