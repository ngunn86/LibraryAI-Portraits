"""F-45 builder's unit test: a try_link naming a live portrait is a replacement, not a remake
(ruling 2026-12-12): the new portrait is a first draft (attempt 1, the first enhance route) and
carries `replaces_waiting` or `replaces`; a waiting old portrait is marked replaced."""

from __future__ import annotations

import importlib.util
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
QUIMBY = "phineas-quimby"


@pytest.fixture(autouse=True)
def _forget_fakes():
    yield
    H.forget_fakes()


def _world(tmp_path, monkeypatch):
    """Quimby with two photographs: `pq-first` (found by the search, drafted first) and
    `pq-link` (only reachable by the admin's pasted link)."""
    W = H.f23()
    copies = [W.CopySpec("pq-first", date="1860"), W.CopySpec("pq-link", date="1862")]
    teacher = W.TeacherSpec(QUIMBY, "Phineas Quimby", 1802, 1866, wikidata_qid="Q9900004501",
                            photos=[W.PhotoSpec(c.key, [c]) for c in copies])
    world = W.build(tmp_path, monkeypatch, [teacher])
    world.ctx.models = H.NoteModels(world.models)
    H.install_sources(monkeypatch, tmp_path / "f45_sources", ["commons", "loc", "wellcome"])
    link_id = world.copies["pq-link"].source_id
    for source, found in world.found[QUIMBY].items():
        world.found[QUIMBY][source] = [c for c in found if c.source_id != link_id]
    return world


@pytest.mark.parametrize("old_status", ["waiting", "approved"])
def test_f45_unit_a_try_link_naming_a_live_portrait_replaces_it_as_a_first_draft(
        tmp_path, monkeypatch, old_status):
    from portraits.delivery.outbox import apply_item
    from portraits.pipeline.requests import handle_request
    from portraits.pipeline.teacher import process_teacher

    world = _world(tmp_path, monkeypatch)
    ctx = world.ctx
    result = process_teacher(ctx, QUIMBY, run_id=H.f23().RUN_ID)
    assert len(result.published) == 1
    old = result.published[0]
    if old_status == "approved":
        from portraits.delivery.package import make_packages

        make_packages(ctx)
        assert apply_item(ctx, H.approve_item(80, old, QUIMBY)).outcome == "applied"
    H.LINKS.found[("loc", world.copies["pq-link"].source_id)] = H.linked_candidate(world,
                                                                                    "pq-link")
    the_item = H.item(81, "try_link", QUIMBY, old, link=H.link_to(world, "pq-link"))

    assert apply_item(ctx, the_item).outcome == "queued"
    handle_request(ctx, the_item["id"])

    row = H.request_row(ctx.db, the_item["id"])
    assert row["status"] == "done", row
    new = H.portrait(ctx.db, row["result_portrait_id"])
    assert new["attempt"] == 1, "a first draft, not a remake"
    record = H.record_json(ctx, QUIMBY, new["portrait_id"])
    assert record["portrait"]["made_with"]["enhance_route"] == "local_chain"
    o = H.portrait(ctx.db, old)
    if old_status == "waiting":
        assert new["replaces_waiting"] == old and new["replaces"] is None
        assert record["portrait"]["replaces_waiting"] == old
        assert o["status"] == "replaced" and o["replaced_by"] == new["portrait_id"]
    else:
        assert new["replaces"] == old and new["replaces_waiting"] is None
        assert record["portrait"]["replaces"] == old
        assert o["status"] == "approved" and o["replaced_by"] is None
