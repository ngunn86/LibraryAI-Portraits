"""F-25's checks, part 4: the nightly run (RUN-08, RUN-16) and the first pass (RUN-04).

`portraits run --nightly` (F-25's `nightly(ctx)`) syncs the list (`authors_f25.csv`, through the
recorded GitHub and Wikidata answers), queues the teachers due, runs the queue and copies the
database into `System/`; a second run while one runs exits 75. The shapes are fixed in
`test_f25_queue.py`'s docstring: the result of `run --nightly --json` is `{"steps": [...],
"report": {...}}`; the copy is `System/portraits-<YYYY-MM-DD>.db`, the 14 newest kept; the first
pass's state is `app_settings.first_pass_state`.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from datetime import date, timedelta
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
SYNCED = {ALICE, BERTRAM, CORA}


def _rows(conn, table):
    return sorted((tuple(r) for r in conn.execute(f"SELECT * FROM {table}").fetchall()), key=repr)


def _copies(world) -> list[str]:
    folder = world.archive / "System"
    return sorted(p.name for p in folder.glob("portraits-*.db")) if folder.exists() else []


def test_f25_run_nightly_syncs_queues_the_teachers_due_runs_the_queue_and_copies_the_database_and_a_second_run_exits_75(  # noqa: E501
    tmp_path, monkeypatch, capsys
):
    from portraits.cli.__main__ import main

    world = h.make_world(tmp_path, monkeypatch)
    second: dict = {}

    def start_another(ctx, teacher_id):
        before = len(h.runs(ctx.db))
        jobs_before = h.jobs(ctx.db)
        second["code"] = main(["run", "--nightly", "--json"], ctx_factory=lambda: world.ctx)
        second["runs"] = (before, len(h.runs(ctx.db)))
        second["jobs"] = (jobs_before, h.jobs(ctx.db))

    fake = h.install_teacher(monkeypatch, h.FakeTeacher({ALICE: [start_another]}))

    code, answer = h.run_cli(world, capsys, "--nightly")

    assert code == 0, answer
    names = h.step_names(answer["result"]["steps"])
    order = [names.index(n) for n in ("sync", "queue", "run", "backup")]
    assert order == sorted(order)

    # synced from the list (the row with an unreadable date reported, IN-02)
    teachers = {r["teacher_id"] for r in world.ctx.db.execute(
        "SELECT teacher_id FROM teachers WHERE on_list = 1").fetchall()}
    assert teachers == SYNCED
    report = answer["result"]["report"]
    assert any(p.get("name") == "Bad Row" for p in report["row_problems"])

    # queued and run: every teacher, each once
    assert sorted(c[0] for c in fake.calls) == sorted(SYNCED)
    teacher_jobs = h.jobs(world.ctx.db, "teacher")
    assert sorted(j["params"]["teacher_id"] for j in teacher_jobs) == sorted(SYNCED)
    assert {j["status"] for j in teacher_jobs} == {"done"}
    assert set(report["teachers_done"]) == SYNCED

    # copied into System/ after the run, with the same records (RUN-16)
    assert _copies(world) == [f"portraits-{h.T0.date().isoformat()}.db"]
    copy = sqlite3.connect(world.archive / "System" / _copies(world)[0])
    try:
        assert _rows(copy, "teachers") == _rows(world.ctx.db, "teachers")
        assert _rows(copy, "jobs") == _rows(world.ctx.db, "jobs")
    finally:
        copy.close()

    # the second run, started while this one held the lock
    assert second["code"] == 75
    others = [a for a in h.answers_in(world.err) if a.get("command") == "run"]
    assert others and others[0]["ok"] is False
    assert "running" in others[0]["error"]["message"].lower()
    assert second["runs"][0] == second["runs"][1]  # it wrote no run
    assert second["jobs"][0] == second["jobs"][1]  # and queued nothing
    assert not (world.busy / "portraits").exists()


def test_f25_the_nightly_copy_keeps_the_last_14(tmp_path, monkeypatch, capsys):
    world = h.make_world(tmp_path, monkeypatch)
    system = world.archive / "System"
    system.mkdir()
    old = [date(2026, 11, d) for d in range(10, 25)]  # 15 older copies
    for day in old:
        (system / f"portraits-{day.isoformat()}.db").write_bytes(b"an older copy")
    (system / "rights-log.csv").write_text("kept\n", encoding="utf-8")
    h.install_teacher(monkeypatch, h.FakeTeacher())

    code, answer = h.run_cli(world, capsys, "--nightly")

    assert code == 0, answer
    expected = [f"portraits-{d.isoformat()}.db" for d in old[-13:]]
    expected.append(f"portraits-{h.T0.date().isoformat()}.db")
    assert _copies(world) == sorted(expected)
    assert (system / "rights-log.csv").read_text(encoding="utf-8") == "kept\n"
    copy = sqlite3.connect(system / f"portraits-{h.T0.date().isoformat()}.db")
    try:
        assert _rows(copy, "teachers") == _rows(world.ctx.db, "teachers")
    finally:
        copy.close()


def _budgets(world, run_id) -> list[str]:
    return [r["budget"] for r in h.spend_rows(world.ctx.db) if r["run_id"] == run_id]


def test_f25_the_first_nightly_starts_the_first_pass_whose_spend_skips_the_night_cap_and_it_ends_when_the_queue_first_empties(  # noqa: E501
    tmp_path, monkeypatch, capsys
):
    from portraits.models.ledger import record_spend

    world = h.make_world(tmp_path, monkeypatch, cloud=True)
    db = world.ctx.db
    # tonight's regular spend already at the night cap: first-pass calls go on regardless
    record_spend(db, run_id=None, teacher_id=None, step="precheck",
                 model="anthropic/claude-haiku-5.5", dollars=10.0, estimated=False,
                 budget="regular", at=h.T0 - timedelta(minutes=30))
    one_call = [("model", "precheck")]
    fake = h.install_teacher(monkeypatch, h.FakeTeacher(
        {ALICE: one_call, BERTRAM: one_call, CORA: one_call}))
    assert h.first_pass_state(db) == "not_started"

    code, answer = h.run_cli(world, capsys, "--nightly", "--limit", "1")

    assert code == 0, answer
    first = answer["result"]["report"]
    assert first["stopped_by"] is None
    assert h.first_pass_state(db) == "active"  # the queue isn't empty yet
    assert len(fake.calls) == 1
    assert _budgets(world, first["run_id"]) == ["first_pass"]
    queued = [j for j in h.jobs(db, "teacher") if j["status"] == "queued"]
    assert len(queued) == 2

    world.clock.advance(timedelta(days=1).total_seconds())
    code, answer = h.run_cli(world, capsys, "--nightly")

    assert code == 0, answer
    second = answer["result"]["report"]
    assert h.first_pass_state(db) == "done"  # the queue emptied
    assert _budgets(world, second["run_id"]) == ["first_pass", "first_pass"]
    teacher_jobs = h.jobs(db, "teacher")
    assert sorted(j["params"]["teacher_id"] for j in teacher_jobs) == sorted(SYNCED)  # no repeats
    assert {j["status"] for j in teacher_jobs} == {"done"}

    world.clock.advance(timedelta(days=1).total_seconds())
    fake.plans[ALICE] = [("advance", 0), ("model", "precheck")]  # a new step, not cached
    code, answer = h.run_cli(world, capsys, "--teachers", ALICE)

    assert code == 0, answer
    assert _budgets(world, answer["result"]["run_id"]) == ["regular"]
    assert h.first_pass_state(db) == "done"


def test_f25_the_first_pass_is_done_once_its_spend_reaches_its_cap_and_later_spend_is_regular(
    tmp_path, monkeypatch, capsys
):
    from datetime import UTC, datetime

    from portraits.models.ledger import record_spend

    world = h.make_world(tmp_path, monkeypatch, cloud=True)
    db = world.ctx.db
    h.set_first_pass_state(db, "active")
    cap = float(world.ctx.settings.value("budgets.first_pass"))
    record_spend(db, run_id=None, teacher_id=None, step="precheck",
                 model="anthropic/claude-haiku-5.5", dollars=cap, estimated=False,
                 budget="first_pass", at=datetime(2026, 12, 1, 3, 0, tzinfo=UTC))
    one_call = [("model", "precheck")]
    fake = h.install_teacher(monkeypatch, h.FakeTeacher(
        {ALICE: one_call, BERTRAM: one_call, CORA: one_call}))

    code, answer = h.run_cli(world, capsys, "--nightly")

    assert code == 0, answer
    assert h.first_pass_state(db) == "done"
    first_pass = [r for r in h.spend_rows(db) if r["budget"] == "first_pass"]
    assert sum(r["dollars"] for r in first_pass) == pytest.approx(cap)  # nothing past it

    world.clock.advance(timedelta(days=1).total_seconds())
    fake.plans[ALICE] = [("advance", 0), ("model", "precheck")]
    code, answer = h.run_cli(world, capsys, "--teachers", ALICE)

    assert code == 0, answer
    later = h.spend_rows(db)[1:]  # everything after the first pass's own $100
    assert later and {r["budget"] for r in later} == {"regular"}
    assert h.first_pass_state(db) == "done"
    assert json.loads(h.runs(db)[-1]["report"])["run_id"] == answer["result"]["run_id"]
