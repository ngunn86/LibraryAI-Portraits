"""F-25's checks, part 1: who is queued, the job registry, requests first, the dry run, the
run's own marker, and a stop by SIGTERM that resumes without paying twice (RUN-02, RUN-03,
RUN-08, RUN-15).

Shapes the F-25 tests fix (the card names the modules and functions; the rest is the test
author's plainest choice, fixed here for every `test_f25_*.py` file):

- **Who is due.** `portraits.pipeline.run.teachers_due(db, now, settings) -> list[str]`: the
  ids of the teachers on the list (`on_list = 1`) not searched in the last
  `schedule.search_interval_days` (30) before `now`, or never; a teacher whose slots are full
  (three portraits `waiting` or `approved`, none of them an offer with `replaces` set) only
  when `schedule.research_full_teachers` is on. A teacher counts as **searched** when a teacher
  job for them finished (the run marks it done), at the run's clock time (`ctx.clock`); a
  job stopped part-way (a stop, a cap, the time budget) doesn't count. The order isn't fixed.
- **The job registry** `portraits.pipeline.jobs` loads, when a run starts, every module found
  on the package's `__path__` (the request test replaces the `run` of F-45's kind `request`
  with a stand-in, looked up when a job runs; ruling 2026-12-12); each
  exports `KIND` and `run(ctx, job)`, `job` being F-04's `Job`. A job is claimed with F-04's
  `claim` (highest priority, then oldest), run by its kind's `run`, and marked done when it
  returns.
- **The teacher job** (`KIND = "teacher"`, params `{"teacher_id": ...}`, priority 0) calls the
  name `process_teacher` of its own module, `portraits.pipeline.jobs.teacher`, looked up when the
  job runs, as `process_teacher(ctx, teacher_id)` (F-23's signature). The tests replace that
  name with a stand-in (`FakeTeacher` in `tests/fixtures/f25/f25_helpers.py`) and give F-17's
  real model client over a fake HTTP port, so the model calls, the step cache and the ledgers
  are the product's.
- **What the run hands the teacher.** `process_teacher` takes no run, so the `ctx` the run passes
  carries it: every request made through that `ctx.models` reaches the model client with the
  run's `run_id` (when the request has none), and with the budget `first_pass` while the first
  pass is `active` (a request left at `regular`); and before each model call the run's checks
  apply: a stop asked by SIGTERM, `--until`, `--max-usd` (with the call's estimated maximum from
  `models.cloud.prices`, like a cap) and `call-on` (wait while it exists). A stopped call is
  never sent.
- **A teacher that stops.** When a model call in a teacher raises F-17's `CapReached` or
  `TimeBudgetReached`, or `process_teacher` raises `ModelUnavailable`, the run handles it whether
  `process_teacher` lets it out or catches it and returns (F-23's card says it returns, "the
  result says why"; the tests try both): a `night`, `month` or `first_pass` cap, or the time
  budget, ends the run cleanly; the `teacher_run` cap or `ModelUnavailable` skips only that
  teacher. The run reads what a teacher did from the database (portraits, `changes`, photographs
  set aside, `spend`, `worker_time`), never from `process_teacher`'s return value, which the
  tests stub.
- **The command** `portraits run` (F-01's frame; `main(["run", ..., "--json"],
  ctx_factory=lambda: ctx)` in this process):
  - plain `run` works the queue as it stands, queuing nothing; `--teachers A,B` first queues
    those teachers, in that order, whatever their last search; `--nightly` is `nightly(ctx)`;
    `--limit N` (at most N teachers this run), `--max-usd N`, `--until HH:MM` and `--dry-run`
    combine with either. `--until` is a UTC clock time (the tool keeps every time in UTC, as
    `schedule.hour`), the first such time after the run starts (claude);
  - the answer of a run is `{"ok": true, "command": "run", "result": <the run's report>}` with
    exit 0, also when a cap, the time budget, `--until`, `--max-usd` or SIGTERM stopped it (the
    report says which); with `--nightly` the result is `{"steps": [...], "report": {...}}`
    (`NightlyResult`: its steps by name, in order, each a name or a dict with `name`);
  - another run holding the lock: exit 75, `ok` false, the message saying one is running, and
    nothing written; the lock refuses a second run in the same process too (the tests start
    the second from inside the first), so it's taken on its own open file (`fcntl.flock`) in
    the work folder;
  - no turn on the worker card within `worker_card.max_wait_minutes`: exit 75, the message
    saying "no turn tonight", no model call, no ledger line;
  - a dry run (`--dry-run`) answers `{"teachers": [ids in the order they'd run],
    "estimated_cloud_usd": float, "estimated_worker_minutes": float}` (`RunPlan`'s fields) and
    reads the database only: no sync, no request, no model call, no row written, no marker.
- **The report** (OUT-06; `test_f25_report.py`) is the JSON object below, stored in its `runs`
  row's `report`, printed as the `--json` result, and written to
  `System/reports/run-<run_id>.json` and `run-<run_id>.txt` (plain words): `run_id`, `started`,
  `ended`, `teachers_done` (ids), `portraits` (ids published in the run), `spend_usd`
  (`{"total": float, "per_teacher": {id: float}}`, cloud dollars booked to the run),
  `worker_seconds` (worker-card time booked to the run: every backend but `cloud` and `cpu`),
  `set_aside` (dicts with `teacher_id`, `photograph_id`, `reason`), `skipped` (dicts with
  `teacher_id`, `reason`), `outbox_applied`, `requests_refused`, `packages` (lists, filled by
  F-45 and F-58), `row_problems` (IN-02, from the night's sync) and `suggestions` (IN-13) (lists),
  `errors` (a list) and `stopped_by`: None when the run ended by itself, else `night`, `month`,
  `first_pass`, `max_usd`, `time_budget`, `until`, `stop` (SIGTERM) or `no_turn`. The `runs` row
  gets `started` when it's inserted (ruling 2026-12-12), `ended`, and `stopped_by` the same.
- **SIGTERM**: the run installs its own handler while it runs and puts the previous one back when
  it ends.
- **Markers** (`paths.busy_dir`, `paths.call_marker`): a marker file holds a process id as text.
  `portraits.pipeline.turns.worker_card_turn(ctx)` waits (on `ctx.clock.sleep`) while
  `sermon`, `music` or `library` holds a live process id, ignoring one whose process is gone,
  then writes `portraits` with `os.getpid()` and removes it on leaving (a stale `portraits`
  marker of a gone process is replaced); past `worker_card.max_wait_minutes` it raises an
  exception whose message says "no turn tonight", never writing its marker.
  `should_pause(ctx) -> str | None`: a reason while `call-on` exists, else None.
- **The nightly** (`portraits.pipeline.nightly.nightly(ctx)`, `test_f25_nightly.py`): its steps
  include `sync`, `queue`, `run` and `backup`, in that order. The sync reads `authors.csv` with
  `ctx.http` and `GITHUB_TOKEN` from `ctx.env` (F-31's `fetch_authors_csv`, then
  `sync_teachers(..., enrich=True)`, ruling 2026-12-09); a teacher already queued isn't queued
  again; the backup is `System/portraits-<YYYY-MM-DD>.db` (the run's UTC date) under
  `ctx.paths.archive_root`, by SQLite's backup API, keeping the 14 newest such files.
- **The first pass** (`app_settings.first_pass_state`): the first `--nightly` sets `active`; it
  becomes `done` when a nightly's queue empties or once `first_pass` spend reaches
  `budgets.first_pass`; plain runs never change it.
- Every test has its own database file, archive, work folder and marker folder under
  `tmp_path`, a fake clock at 2026-12-09 02:00 UTC, and recorded GitHub and Wikidata answers
  (hand-made, `tests/fixtures/f25/README.md`).
"""

from __future__ import annotations

import importlib.util
import os
import signal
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
ALICE, BERTRAM, CORA, DOV = h.ALICE, h.BERTRAM, h.CORA, h.DOV


@pytest.fixture
def sigterm_guard():
    """A SIGTERM handler of the test's own, so a run that installs none can't kill pytest."""
    got: list[int] = []

    def guard(signum, frame):
        got.append(signum)

    old = signal.signal(signal.SIGTERM, guard)
    try:
        yield guard, got
    finally:
        signal.signal(signal.SIGTERM, old)


def _search_at(world, capsys, teacher_id, when):
    """Run `--teachers teacher_id` with the clock at `when`."""
    now = world.clock.now()
    assert when >= now
    world.clock.advance((when - now).total_seconds())
    code, answer = h.run_cli(world, capsys, "--teachers", teacher_id)
    assert code == 0, answer
    return answer


def test_f25_on_a_fake_clock_a_teacher_searched_10_days_ago_isnt_queued_and_one_searched_35_days_ago_is(  # noqa: E501
    tmp_path, monkeypatch, capsys
):
    from portraits.pipeline.run import teachers_due

    start = h.T0 - timedelta(days=35)
    world = h.make_world(tmp_path, monkeypatch, clock=h.hook_clock(start))
    h.add_teachers(world.ctx.db)
    h.install_teacher(monkeypatch, h.FakeTeacher())

    _search_at(world, capsys, ALICE, start)
    _search_at(world, capsys, BERTRAM, h.T0 - timedelta(days=10))
    world.clock.advance((h.T0 - world.clock.now()).total_seconds())
    assert world.clock.now() == h.T0

    due = teachers_due(world.ctx.db, h.T0, world.ctx.settings)
    assert set(due) == {ALICE, CORA}  # Cora: never searched; Dov is off the list
    assert len(due) == len(set(due))


def test_f25_a_full_teacher_is_queued_monthly_and_not_with_research_full_teachers_off(
    tmp_path, monkeypatch, capsys
):
    from portraits.config import load_settings
    from portraits.pipeline.run import teachers_due

    start = h.T0 - timedelta(days=35)
    world = h.make_world(tmp_path, monkeypatch, clock=h.hook_clock(start))
    h.add_teachers(world.ctx.db)
    h.add_portraits(world.ctx.db, ALICE, ["approved", "approved", "waiting"])  # full
    h.add_portraits(world.ctx.db, BERTRAM, ["approved", "approved", "approved"])  # full
    h.add_portraits(world.ctx.db, CORA, ["approved", "approved", "turned_down"])  # a slot open
    h.install_teacher(monkeypatch, h.FakeTeacher())

    _search_at(world, capsys, ALICE, start)
    _search_at(world, capsys, CORA, start)
    _search_at(world, capsys, BERTRAM, h.T0 - timedelta(days=10))
    world.clock.advance((h.T0 - world.clock.now()).total_seconds())

    assert set(teachers_due(world.ctx.db, h.T0, world.ctx.settings)) == {ALICE, CORA}

    off = load_settings(overrides={"schedule.research_full_teachers": False})
    assert set(teachers_due(world.ctx.db, h.T0, off)) == {CORA}


def test_f25_a_queued_request_job_is_claimed_before_queued_teachers(
    tmp_path, monkeypatch, capsys
):
    from portraits.db.queue import enqueue

    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    h.add_standin_jobs(monkeypatch)
    fake = h.install_teacher(monkeypatch, h.FakeTeacher())
    enqueue(world.ctx.db, "teacher", {"teacher_id": ALICE})
    enqueue(world.ctx.db, "teacher", {"teacher_id": BERTRAM})
    enqueue(world.ctx.db, "request", {"request_id": "f25-request-1"}, priority=10)

    code, answer = h.run_cli(world, capsys)

    assert code == 0, answer
    assert [(e[0], e[1]) for e in h.EVENTS] == [
        ("request", "f25-request-1"), ("teacher", ALICE), ("teacher", BERTRAM)]
    assert [c[0] for c in fake.calls] == [ALICE, BERTRAM]
    assert [j["status"] for j in h.jobs(world.ctx.db)] == ["done", "done", "done"]


def test_f25_run_dry_run_shows_the_plan_and_its_estimates_and_queues_nothing(
    tmp_path, monkeypatch, capsys
):
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    fake = h.install_teacher(monkeypatch, h.FakeTeacher())
    before = h.snapshot(world.ctx.db)

    code, answer = h.run_cli(world, capsys, "--dry-run", "--teachers", f"{BERTRAM},{ALICE}")
    assert code == 0, answer
    plan = answer["result"]
    assert plan["teachers"] == [BERTRAM, ALICE]
    assert plan["estimated_cloud_usd"] == 0  # the cloud is off
    assert isinstance(plan["estimated_worker_minutes"], (int, float))
    assert plan["estimated_worker_minutes"] >= 0

    code, answer = h.run_cli(world, capsys, "--nightly", "--dry-run")
    assert code == 0, answer
    assert set(answer["result"]["teachers"]) == {ALICE, BERTRAM, CORA}  # never searched

    assert h.snapshot(world.ctx.db) == before
    assert fake.calls == []
    assert world.http.gets == [] and world.http.posts == []
    assert list(world.busy.iterdir()) == []


def test_f25_the_run_writes_busy_d_portraits_with_its_process_id_while_it_works_and_removes_it_on_exit(  # noqa: E501
    tmp_path, monkeypatch, capsys
):
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    marker = world.busy / "portraits"
    h.write_marker(marker, h.dead_pid())  # left by a run that no longer exists
    seen = []

    def look(ctx, teacher_id):
        seen.append(marker.read_text(encoding="utf-8").strip() if marker.exists() else None)

    h.install_teacher(monkeypatch, h.FakeTeacher({ALICE: [look], BERTRAM: [look]}))

    code, answer = h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM}")

    assert code == 0, answer
    assert seen == [str(os.getpid()), str(os.getpid())]
    assert not marker.exists()


def test_f25_sigterm_mid_teacher_ends_the_run_cleanly_after_the_current_step_and_restarting_resumes_with_no_repeated_model_call(  # noqa: E501
    tmp_path, monkeypatch, capsys, sigterm_guard
):
    guard, got = sigterm_guard
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    steps = [("model", "note_kind"), ("model", "note_kind"), ("model", "note_kind")]
    fake = h.install_teacher(monkeypatch, h.FakeTeacher({ALICE: [*steps, ("publish",)]}))
    sent = []

    def stop_once(http, url, body):
        if not sent:
            sent.append(url)
            os.kill(os.getpid(), signal.SIGTERM)  # as `systemctl stop` or a UPS stop sends

    world.http.on_post.append(stop_once)

    code, answer = h.run_cli(world, capsys, "--teachers", ALICE)

    assert code == 0, answer
    assert answer["result"]["stopped_by"] == "stop"
    assert len(world.http.posts) == 1  # the step in progress finished; no other was sent
    assert len(fake.answers) == 1
    assert got == []  # the run's own handler took the signal
    assert signal.getsignal(signal.SIGTERM) is guard  # and put the previous one back
    assert not (world.busy / "portraits").exists()
    last = h.runs(world.ctx.db)[-1]
    assert last["stopped_by"] == "stop" and last["ended"]
    assert [j["status"] for j in h.jobs(world.ctx.db, "teacher")] != ["done"]
    assert world.ctx.db.execute("SELECT COUNT(*) FROM portraits").fetchone()[0] == 0

    code, answer = h.run_cli(world, capsys)  # the next run resumes the queue

    assert code == 0, answer
    assert answer["result"]["stopped_by"] is None
    assert len(world.http.posts) == 3  # step 1 came from the cache: no call made twice
    assert [j["status"] for j in h.jobs(world.ctx.db, "teacher")] == ["done"]
    assert world.ctx.db.execute(
        "SELECT status FROM portraits WHERE portrait_id = ?", (f"{ALICE}-1",)
    ).fetchone()[0] == "waiting"
    assert got == []
