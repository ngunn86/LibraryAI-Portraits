"""Batch D5, Neon 5.18: a portrait's `cost_usd` includes its cloud pre-check and draft-check
spend (OUT-04, RUN-04).

The accepted fix (`brain/reviews/phase-5-gemini-triage.md`): sum them. A portrait's
`made_with.cost_usd` (its `portraits.made_with` column and `record.json`) is the cloud spend of
the pre-check of the copy it was drafted from, of its enhanced copy (F-19's `copy.cost_usd`) and
of its draft check(s), not the copy's alone.

How the spend is made: `d5_helpers.CostModels` wraps F-23's stub client and prices `precheck` at
$0.03 and `draft_check` at $0.02 as a cloud call is priced: the answer's `cost_usd`, and a
`spend` row booked with F-17's `record_spend` (the request's `run_id` and `teacher_id`), so
either can be summed. F-23's local chain costs nothing, so the portrait's cost is $0.05.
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


@pytest.fixture(autouse=True)
def _forget():
    yield
    D.forget_fakes()


def test_d5_a_portraits_cost_usd_includes_its_cloud_precheck_and_draft_check_spend(
        tmp_path, monkeypatch):
    """Neon 5.18: enhance local ($0), pre-check $0.03 and draft check $0.02 in the cloud: the
    portrait records $0.05, in its row and its `record.json`."""
    from portraits.pipeline.teacher import process_teacher

    W = D.f23()
    teacher = W.TeacherSpec(TID, "Charles Fillmore", 1854, 1948, wikidata_qid="Q9900002301",
                            photos=[W.PhotoSpec("d5-cost", [W.CopySpec("d5-cost", date="1900")])])
    world = W.build(tmp_path, monkeypatch, [teacher])
    world.ctx.models = D.CostModels(world.ctx, world.models,
                                    {"precheck": 0.03, "draft_check": 0.02})

    result = process_teacher(world.ctx, TID, run_id=W.RUN_ID)

    assert len(result.published) == 1, result
    assert sorted(step for step, _ in world.ctx.models.booked) == ["draft_check", "precheck"]
    pid = result.published[0]
    made_with = json.loads(world.rows("SELECT made_with FROM portraits WHERE portrait_id = ?",
                                      (pid,))[0]["made_with"])
    assert made_with["cost_usd"] == pytest.approx(0.05, abs=1e-9), made_with
    record = world.record(pid)
    assert record["portrait"]["made_with"]["cost_usd"] == pytest.approx(0.05, abs=1e-9)
