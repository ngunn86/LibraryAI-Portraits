"""Review batch D3, Gemini Neon 5.7 (the run, the nightly and `turns.py`): taking turns on the
worker card (RUN-15, the workstation hand-off's list of jobs ahead of the tool).

The accepted fix (triage, D3), fixed here:
- `enlarge` is a higher job: `portraits.pipeline.turns.holder(ctx)` names it, and a live
  `busy.d/enlarge` makes the turn wait like `sermon`, `music` and `library`;
- `RunSession.checkpoint()` (before each job and each model call) gives the card back when a
  call is on (`call-on`) or a higher job holds it: `busy.d/portraits` is removed while it waits
  (`wait_for_turn`), and written again (our process id) before the next step; past
  `worker_card.max_wait_minutes` with a higher job still holding it, the run ends cleanly with
  `stopped_by == "no_turn"` (the job not begun stays queued; finished work stays);
- the nightly holds `busy.d/portraits` only for its `run` step: `sync`, `poll`, `queue`,
  `deliver`, `backup` and `rights_log` run without it, and `sync`, `poll`, `deliver`, `backup`
  and `rights_log` still run when there's no turn.

The nightly's steps are observed by wrapping each entry of `portraits.pipeline.nightly.STEPS`
(a list of `(name, function)` pairs, read when `nightly()` runs, as today). Exit codes of a run
that ended with no turn aren't fixed here; the stored run (`runs.stopped_by`, `runs.report`) is.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from datetime import timedelta
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "d3"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


d = _load("d3_helpers", FIXTURES / "d3_helpers.py")
h = d.h
ALICE, BERTRAM, CORA = h.ALICE, h.BERTRAM, h.CORA
HIGHER_NOW = ("sermon", "music", "library", "enlarge")
NOT_RUN = ("sync", "poll", "queue", "deliver", "backup", "rights_log")
STILL_RUN = ("sync", "poll", "deliver", "backup", "rights_log")


def _card_seen_at_each_post(world) -> list:
    """`busy.d/portraits`'s text at each model POST, in order."""
    seen: list = []
    world.http.on_post.append(lambda http, url, body: seen.append(d.marker_pid(world)))
    return seen


def _held_by_us(seen) -> bool:
    return bool(seen) and all(s == d.MY_PID for s in seen)


# --- enlarge ---------------------------------------------------------------------------------


def test_d3_enlarge_is_a_higher_job_on_the_worker_card(tmp_path, monkeypatch):
    """Neon 5.7: `enlarge` is ahead of the tool on the worker card (workstation hand-off)."""
    from portraits.pipeline.turns import holder, worker_card_turn

    world = h.make_world(tmp_path, monkeypatch)
    assert holder(world.ctx) is None
    h.write_marker(world.busy / "enlarge", os.getpid())
    assert holder(world.ctx) == "enlarge"

    ran = []
    with pytest.raises(Exception, match="no turn tonight"):
        with worker_card_turn(world.ctx):
            ran.append(True)
    assert ran == []
    assert world.clock.slept >= world.ctx.settings.value("worker_card.max_wait_minutes") * 60
    assert not (world.busy / "portraits").exists()
    assert (world.busy / "enlarge").exists()


def test_d3_a_live_enlarge_marker_keeps_a_run_off_the_worker_card(tmp_path, monkeypatch, capsys):
    """Neon 5.7: a run never starts its work while `enlarge` holds the card."""
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    h.write_marker(world.busy / "enlarge", os.getpid())
    fake = h.install_teacher(monkeypatch, d.D3Teacher({ALICE: [("model", "note_kind")]}))

    code, answer = h.run_cli(world, capsys, "--teachers", ALICE)

    assert code == 75, answer
    assert "no turn tonight" in answer["error"]["message"]
    assert fake.calls == []
    assert world.http.posts == []


# --- the run gives the card back mid-run -----------------------------------------------------


@pytest.mark.parametrize("name", HIGHER_NOW)
def test_d3_a_higher_job_starting_mid_run_gets_the_card_and_the_run_takes_it_back_after(
    tmp_path, monkeypatch, capsys, name
):
    """Neon 5.7: `checkpoint()` sees a higher job that arrived mid-run, removes
    `busy.d/portraits` and waits; once the higher marker goes it writes it again and goes on."""
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    two = [("model", "note_kind"), ("model", "note_kind"), ("publish",)]
    fake = h.install_teacher(monkeypatch, d.D3Teacher({ALICE: two, BERTRAM: two}))
    higher = world.busy / name
    appeared: list = []

    def higher_job_starts(http, url, body):
        if not appeared:
            h.write_marker(higher, os.getpid())  # a higher job starts during step 1
            appeared.append(http.clock.now())

    world.http.on_post.append(higher_job_starts)
    seen = _card_seen_at_each_post(world)
    while_waiting: list = []
    gone: list = []

    def hook(clock):
        if higher.exists():
            while_waiting.append(d.marker_pid(world))
            if clock.now() - appeared[0] >= timedelta(minutes=10):
                higher.unlink()
                gone.append(clock.now())

    world.clock.hooks.append(hook)

    code, answer = h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM}")

    assert code == 0, answer
    assert gone, f"the run never waited for the {name} job"
    assert while_waiting and all(p is None for p in while_waiting), \
        "busy.d/portraits was held while the higher job had the card"
    posts = world.http.posts
    assert len(posts) == 4
    assert all(p["at"] >= gone[0] for p in posts[1:])  # nothing sent while it held the card
    assert _held_by_us(seen)  # every model call was sent holding the card
    assert [c[0] for c in fake.calls] == [ALICE, BERTRAM]
    report = answer["result"]
    assert report["stopped_by"] is None
    assert report["teachers_done"] == [ALICE, BERTRAM]
    assert not (world.busy / "portraits").exists()


def test_d3_a_higher_job_holding_the_card_past_the_wait_limit_ends_the_run_with_no_turn(
    tmp_path, monkeypatch, capsys
):
    """Neon 5.7: past `worker_card.max_wait_minutes`, a mid-run wait ends the run cleanly
    (`no_turn`): finished work stays, the next teacher isn't begun and stays queued."""
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    enlarge = world.busy / "enlarge"
    appeared: list = []

    def enlarge_starts(ctx, teacher_id):
        h.write_marker(enlarge, os.getpid())
        appeared.append(ctx.clock.now())

    fake = h.install_teacher(monkeypatch, d.D3Teacher({
        ALICE: [("model", "note_kind"), ("publish",), enlarge_starts],
        BERTRAM: [("model", "note_kind"), ("publish",)],
        CORA: [("publish",)],
    }))
    while_waiting: list = []
    world.clock.hooks.append(lambda clock: while_waiting.append(d.marker_pid(world)))

    h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM},{CORA}")

    db = world.ctx.db
    limit = world.ctx.settings.value("worker_card.max_wait_minutes") * 60
    assert [c[0] for c in fake.calls] == [ALICE]
    assert len(world.http.posts) == 1  # Alice's; nothing after enlarge took the card
    run = h.runs(db)[-1]
    assert run["stopped_by"] == "no_turn" and run["ended"]
    report = d.last_report(db)
    assert report["stopped_by"] == "no_turn"
    assert report["teachers_done"] == [ALICE]
    assert db.execute("SELECT status FROM portraits WHERE portrait_id = ?",
                      (f"{ALICE}-1",)).fetchone()[0] == "waiting"
    statuses = {j["params"]["teacher_id"]: j["status"] for j in h.jobs(db, "teacher")}
    assert statuses[ALICE] == "done"
    assert statuses[BERTRAM] == "queued" and statuses[CORA] == "queued"
    assert world.clock.now() - appeared[0] >= timedelta(seconds=limit)
    assert while_waiting and all(p is None for p in while_waiting)
    assert not (world.busy / "portraits").exists()
    assert enlarge.exists()  # another job's marker is never touched


def test_d3_while_a_call_is_on_the_run_gives_the_card_back_and_takes_it_again_after(
    tmp_path, monkeypatch, capsys
):
    """Neon 5.7: a call pause in `checkpoint()` removes `busy.d/portraits` while it waits, and
    writes it again before the next model call."""
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    steps = [("model", "note_kind"), ("model", "note_kind"), ("publish",)]
    fake = h.install_teacher(monkeypatch, d.D3Teacher({ALICE: steps, BERTRAM: steps}))
    started: list = []

    def call_starts(http, url, body):
        if not started:
            world.call_on.write_text("", encoding="utf-8")  # a call starts during step 1
            started.append(http.clock.now())

    world.http.on_post.append(call_starts)
    seen = _card_seen_at_each_post(world)
    during_call: list = []
    ended: list = []

    def hook(clock):
        if world.call_on.exists():
            during_call.append(d.marker_pid(world))
            if clock.now() - started[0] >= timedelta(minutes=5):
                world.call_on.unlink()
                ended.append(clock.now())

    world.clock.hooks.append(hook)

    code, answer = h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM}")

    assert code == 0, answer
    assert ended, "the run never waited for the call to end"
    assert during_call and all(p is None for p in during_call), \
        "busy.d/portraits was held during the call"
    posts = world.http.posts
    assert len(posts) == 4
    assert all(p["at"] >= ended[0] for p in posts[1:])
    assert _held_by_us(seen)
    assert [c[0] for c in fake.calls] == [ALICE, BERTRAM]
    assert answer["result"]["stopped_by"] is None
    assert answer["result"]["paused"]
    assert not (world.busy / "portraits").exists()


# --- the nightly -----------------------------------------------------------------------------


def _watch_steps(monkeypatch, world) -> list[dict]:
    """Wrap each nightly step: record its name, `busy.d/portraits` before and after it, and
    whether it raised."""
    from portraits.pipeline import nightly as nightly_mod

    record: list[dict] = []

    def wrap(name, fn):
        def step(session):
            entry = {"name": name, "before": d.marker_pid(world), "error": None}
            record.append(entry)
            try:
                return fn(session)
            except Exception as e:
                entry["error"] = f"{type(e).__name__}: {e}"
                raise
            finally:
                entry["after"] = d.marker_pid(world)

        return step

    monkeypatch.setattr(nightly_mod, "STEPS",
                        [(name, wrap(name, fn)) for name, fn in nightly_mod.STEPS])
    return record


def test_d3_the_nightly_holds_the_worker_card_only_for_its_run_step(
    tmp_path, monkeypatch, capsys
):
    """Neon 5.7: sync, poll, queue, deliver, backup and the rights log run without
    `busy.d/portraits`; the run step's work holds it (our process id)."""
    world = h.make_world(tmp_path, monkeypatch)
    record = _watch_steps(monkeypatch, world)
    during_run: list = []
    fake = h.install_teacher(monkeypatch, d.D3Teacher({
        ALICE: [lambda ctx, tid: during_run.append(d.marker_pid(world)), ("publish",)]}))

    code, answer = h.run_cli(world, capsys, "--nightly")

    assert code == 0, answer
    assert ALICE in [c[0] for c in fake.calls]
    assert during_run == [d.MY_PID]
    by_name = {r["name"]: r for r in record}
    assert set(NOT_RUN) <= set(by_name)
    for name in NOT_RUN:
        assert by_name[name]["before"] is None, f"{name} started holding busy.d/portraits"
        assert by_name[name]["after"] is None, f"{name} ended holding busy.d/portraits"
    assert not (world.busy / "portraits").exists()


def test_d3_with_no_turn_tonight_the_nightly_still_syncs_polls_delivers_backs_up_and_writes_the_rights_log(  # noqa: E501
    tmp_path, monkeypatch, capsys
):
    """Neon 5.7: a higher job holding the card all night costs only the run step; the steps
    that don't use the card still run, and the run is stored as `no_turn`."""
    world = h.make_world(tmp_path, monkeypatch)
    sermon = h.write_marker(world.busy / "sermon", os.getpid())
    record = _watch_steps(monkeypatch, world)
    fake = h.install_teacher(monkeypatch, d.D3Teacher({ALICE: [("publish",)]}))

    h.run_cli(world, capsys, "--nightly")

    db = world.ctx.db
    assert fake.calls == []
    assert world.http.posts == []
    by_name = {r["name"]: r for r in record}
    for name in STILL_RUN:
        assert name in by_name, f"the {name} step didn't run"
        assert by_name[name]["error"] is None, by_name[name]["error"]
    synced = {r[0] for r in db.execute("SELECT teacher_id FROM teachers WHERE on_list = 1")}
    assert synced == {ALICE, BERTRAM, CORA}
    system = world.archive / "System"
    assert (system / f"portraits-{h.T0.date().isoformat()}.db").exists()
    assert (system / "rights-log.csv").exists()
    run = h.runs(db)[-1]
    assert run["kind"] == "nightly" and run["ended"]
    assert run["stopped_by"] == "no_turn"
    assert db.execute("SELECT COUNT(*) FROM portraits").fetchone()[0] == 0
    assert not (world.busy / "portraits").exists()
    assert sermon.exists()
