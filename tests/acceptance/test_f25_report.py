"""F-25's checks, part 5: the run report (OUT-06).

A fixture run of three teachers: Alice makes a cloud call and a local one, sets a photograph
aside and publishes a portrait; Bertram's model server doesn't answer (`ModelUnavailable`), so
he's skipped and waits for the next run; Cora publishes one. The report's fields are fixed in
`test_f25_queue.py`'s docstring; it's stored in its `runs` row, printed by `--json`, and written
to `System/reports/run-<run_id>.json` and `run-<run_id>.txt`.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f25"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _load("f25_helpers", FIXTURES / "f25_helpers.py")
ALICE, BERTRAM, CORA = h.ALICE, h.BERTRAM, h.CORA

OUT06_FIELDS = {
    "run_id", "started", "ended",
    "teachers_done", "portraits",  # what was done
    "spend_usd", "worker_seconds",  # cloud spend, in total and per teacher; card time
    "set_aside",  # what was set aside, and why
    "skipped",  # which teachers were skipped, and why
    "outbox_applied", "requests_refused",  # the library's items and requests
    "packages",  # packages made
    "row_problems",  # authors-list rows reported (IN-02)
    "suggestions",  # ids and dates suggested for authors.csv (IN-13)
    "errors",
    "stopped_by",  # a cap, the time budget, or giving way
}


def test_f25_a_snapshot_of_the_fixture_runs_report_covers_every_field_of_out06_stored_in_runs_and_printed_by_json(  # noqa: E501
    tmp_path, monkeypatch, capsys
):
    from portraits.models.client import ModelUnavailable
    from portraits.pipeline.run import teachers_due

    world = h.make_world(tmp_path, monkeypatch, cloud=True)
    h.add_teachers(world.ctx.db)
    h.install_teacher(monkeypatch, h.FakeTeacher({
        ALICE: [("model", "precheck"), ("model", "note_kind"),
                ("set_aside", "the draft failed its check twice"), ("publish",)],
        BERTRAM: [("raise", ModelUnavailable("the local model server did not answer"))],
        CORA: [("publish",)],
    }))

    code, answer = h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM},{CORA}")

    assert code == 0, answer
    assert answer["ok"] is True and answer["command"] == "run"
    report = answer["result"]
    assert OUT06_FIELDS <= set(report)

    row = h.runs(world.ctx.db)[-1]
    assert row["run_id"] == report["run_id"]
    assert json.loads(row["report"]) == report
    assert row["started"] and row["ended"] and row["stopped_by"] is None
    assert report["started"] and report["ended"]

    assert set(report["teachers_done"]) == {ALICE, CORA}
    assert set(report["portraits"]) == {f"{ALICE}-1", f"{CORA}-1"}
    assert report["spend_usd"]["total"] == pytest.approx(h.CLOUD_COST)
    per_teacher = {k: v for k, v in report["spend_usd"]["per_teacher"].items() if v}
    assert per_teacher == {ALICE: pytest.approx(h.CLOUD_COST)}
    assert report["worker_seconds"] == pytest.approx(h.LOCAL_SECONDS, abs=1)
    assert [(s["teacher_id"], s["photograph_id"]) for s in report["set_aside"]] == [
        (ALICE, f"{ALICE}-ph1")]
    assert "failed its check twice" in report["set_aside"][0]["reason"]
    assert [s["teacher_id"] for s in report["skipped"]] == [BERTRAM]
    assert "did not answer" in report["skipped"][0]["reason"]
    for name in ("outbox_applied", "requests_refused", "packages", "row_problems",
                 "suggestions"):
        assert report[name] == [], name  # filled by F-45, F-58 and the nightly's sync
    assert isinstance(report["errors"], list)
    assert report["stopped_by"] is None

    reports = world.archive / "System" / "reports"
    run_id = report["run_id"]
    assert json.loads((reports / f"run-{run_id}.json").read_text(encoding="utf-8")) == report
    text = (reports / f"run-{run_id}.txt").read_text(encoding="utf-8")
    for words in (ALICE, BERTRAM, CORA, "did not answer", "failed its check twice"):
        assert words in text

    # Bertram waits for the next run; the others were searched
    assert set(teachers_due(world.ctx.db, h.T0 + timedelta(days=1), world.ctx.settings)) == {
        BERTRAM}
