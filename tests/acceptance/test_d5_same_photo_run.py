"""Batch D5, Neon 5.6: grouping copies asks `same_photo` with the run and the teacher (RUN-04,
RUN-15, PIP-20).

The accepted fix (`brain/reviews/phase-5-gemini-triage.md`): `gather_photographs(..., run_id=)`
passes the run and the teacher to F-43's `unclear_resolver`; `teacher.py` and `requests.py`
pass their run. Without it, a cloud-routed `same_photo` is refused ("a regular cloud call needs
its run_id") and a local one's time isn't booked to the run.

Shapes these tests fix:

- `portraits.sources.candidates.gather_photographs(ctx, teacher, *, run_id: int | None = None)`:
  every `same_photo` request it makes for an unclear pair carries `run_id` (the one given) and
  `teacher_id` (`teacher.teacher_id`).
- `process_teacher(ctx, teacher_id, run_id=N)` passes `N` to it; `handle_request(ctx, id)` for an
  `another_original` passes the run it reads from the context (`ctx.run_id`, as now).

How an unclear pair is made: `d5_helpers.force_unclear` makes F-42's pair comparison answer
"unclear" for every pair, so `group_by_photograph` asks the resolver; the stand-in model answers
"different" (`SamePhotoModels` or the stub client), so each picture stays its own photograph.
"""

from __future__ import annotations

import importlib.util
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


@pytest.fixture(autouse=True)
def _forget():
    yield
    D.forget_f11()
    D.forget_fakes()


def _two_photo_teacher():
    W = D.f23()
    return W.TeacherSpec(
        TID, "Charles Fillmore", 1854, 1948, wikidata_qid="Q9900002301",
        photos=[
            W.PhotoSpec("d5-sp-a", [W.CopySpec("d5-sp-a", date="1900")]),
            W.PhotoSpec("d5-sp-b", [W.CopySpec("d5-sp-b", date="1925")]),
        ],
    )


def test_d5_gather_photographs_passes_its_run_id_and_teacher_to_same_photo(tmp_path,
                                                                          monkeypatch):
    """Neon 5.6 (candidates part): an unclear pair's `same_photo` request carries the run and
    the teacher given to `gather_photographs`."""
    from portraits.sources.candidates import gather_photographs

    w = D.f11()
    ctx, server, stub, teacher = D.f11_rig(tmp_path, monkeypatch)
    pics = w.pictures()
    a = w.candidate("loc", "9990055001", width=3000, height=4200)
    b = w.candidate("wellcome", "d5w0002", width=2000, height=2800)
    w.WORLD.found.update({"loc": [a], "wellcome": [b]})
    server.serve(a.preview_url, w.jpeg(pics["charles-fillmore"]))
    server.serve(b.preview_url, w.jpeg(pics["emilie-cady"]))
    D.force_unclear(monkeypatch)

    photos = gather_photographs(ctx, teacher, run_id=7)

    asked = [r for r in stub.requests if r.step == "same_photo"]
    assert asked, "the unclear pair was put to same_photo"
    assert [(r.run_id, r.teacher_id) for r in asked] == [(7, TID)] * len(asked)
    assert len(photos) == 2, "the model said different: two photographs"


def test_d5_process_teacher_asks_same_photo_with_its_run_and_teacher(tmp_path, monkeypatch):
    """Neon 5.6 (teacher.py part): a teacher's run passes its `run_id` to the grouping, so a
    cloud `same_photo` isn't refused and local time is booked to the run."""
    from portraits.pipeline.teacher import process_teacher

    W = D.f23()
    world = D.request_world(tmp_path, monkeypatch, [_two_photo_teacher()])
    D.force_unclear(monkeypatch)

    result = process_teacher(world.ctx, TID, run_id=W.RUN_ID)

    asked = world.ctx.models.same
    assert asked, "the unclear pair was put to same_photo"
    assert [(r.run_id, r.teacher_id) for r in asked] == [(W.RUN_ID, TID)] * len(asked)
    assert result.stopped_by is None, result
    assert len(result.published) == 2, result


def test_d5_another_original_asks_same_photo_with_the_runs_id_and_teacher(tmp_path,
                                                                         monkeypatch):
    """Neon 5.6 (requests.py part): `another_original` gathers with the run it was handed
    (`ctx.run_id`), so its `same_photo` requests carry it and the teacher."""
    from portraits.delivery.outbox import apply_item
    from portraits.delivery.package import make_packages
    from portraits.pipeline.requests import handle_request
    from portraits.pipeline.teacher import process_teacher

    W = D.f23()
    H = D.f45()
    h = D.f48()
    world = D.request_world(tmp_path, monkeypatch, [_two_photo_teacher()])
    ctx = world.ctx
    h.hide(world, "d5-sp-b")
    first = process_teacher(ctx, TID, run_id=W.RUN_ID)
    assert len(first.published) == 1, first
    make_packages(ctx)
    the_item = H.item(501, "another_original", TID, first.published[0])
    assert apply_item(ctx, the_item).outcome == "queued"
    h.reveal(world, "d5-sp-b")
    h.later_run(world)
    D.force_unclear(monkeypatch)
    before = len(ctx.models.same)

    handle_request(ctx, the_item["id"])

    asked = ctx.models.same[before:]
    assert asked, "the unclear pair was put to same_photo"
    assert [(r.run_id, r.teacher_id) for r in asked] == [(W.RUN_ID, TID)] * len(asked)
