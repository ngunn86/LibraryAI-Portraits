"""Review batch D4, Gemini Neon 5.7 (the trial part): the trial and the side-by-side take the run
lock, stop cleanly on SIGTERM, honour a call and higher jobs through the run's checkpoint, and
stop at the worker card's time for the night (RUN-15, TRI-07, F-52's "over more than one night").

The accepted fix (triage, D4), with the shapes fixed here (the plainest, matching the run's):
- `run_trial(ctx, opts)` and `run_side_by_side(ctx, opts)` take F-25's `run_lock(ctx)`
  (`portraits.pipeline.run`) before anything is written, sent or spent, and hold it to the end.
  With the lock held elsewhere they raise `portraits.pipeline.run.RunBusy`; `portraits trial
  [--side-by-side] --json` then exits 75 (`EXIT_BUSY`, as `app-calls.json` documents) with
  `ok` false and `error.code` `busy`. Nothing is written: no `trial_runs` row, no model call, no
  file, no `busy.d/portraits`.
- SIGTERM (`portraits-trial.service` stopped, the `trial-stop` call): each installs its own
  SIGTERM handler for its run (and puts the previous one back after), and stops cleanly at the
  next step: no model request is sent after the signal; `stopped_by` is `stop`, both in the
  returned result and in `result.json`; no winner (the trial) / every verdict None (the
  side-by-side); `result.json` and `board.json` are still written, every trial item is listed,
  `trial_runs.ended` is set and `busy.d/portraits` is gone.
- A call (`paths.call_marker` exists) or a live higher job's `busy.d/<job>` (`enlarge` included)
  appearing mid-trial is honoured at the run's checkpoint, before each model request and before
  the chain's worker-card steps (F-19's `need_card` calls `ctx.models.checkpoint()`): the trial
  removes `busy.d/portraits` while it waits on `ctx.clock` (its `sleep`), sends nothing, and
  writes the marker again (our process id) before the next request. A higher job still holding
  the card past `worker_card.max_wait_minutes` stops the trial cleanly with `stopped_by`
  `no_turn` (partial `result.json` and `board.json` written); another job's marker is never
  touched.
- `worker_card.max_minutes_per_night`: no local model request is sent once the worker-card
  seconds booked (`worker_time`, every backend but `cloud` and `cpu`) reach it, and the trial or
  side-by-side stops cleanly with `stopped_by` `time_budget` (partial files written).

Each test uses F-28's world (`tests/fixtures/f28/f28_helpers.py`, read-only, through
`tests/fixtures/d4/d4_helpers.py`), with the owner's three examples as its items.
"""

from __future__ import annotations

import importlib.util
import os
import signal
import sys
from datetime import timedelta
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "d4"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


d = _load("d4_helpers", FIXTURES / "d4_helpers.py")
h, W = d.h, d.W
MY_PID = str(os.getpid())


def _examples_world(tmp_path, monkeypatch, **kw):
    """F-28's world with no teachers: a trial or side-by-side of the owner's three examples."""
    world = h.trial_world(tmp_path, monkeypatch, [], **kw)
    h.add_survey_run(world.ctx.db, h.survey_report(world))
    return world


def _trial_runs(world) -> list[dict]:
    return h.rows(world.ctx.db, "SELECT trial_run_id, kind, ended FROM trial_runs")


def _assert_partial_files(world, result, stopped_by: str, *, items: int | None = None) -> dict:
    folder = h.trial_dir(world, result.trial_run_id)
    assert result.stopped_by == stopped_by
    res = h.read_json(folder / "result.json")
    assert res["stopped_by"] == stopped_by
    assert (folder / "board.json").is_file(), "no board.json for a stopped run"
    runs = [r for r in _trial_runs(world) if r["trial_run_id"] == result.trial_run_id]
    assert len(runs) == 1 and runs[0]["ended"] is not None, runs
    if items is not None:
        assert len(res["items"]) == items
    assert not (world.busy / "portraits").exists()
    return res


# --- the run lock ----------------------------------------------------------------------------


@pytest.mark.parametrize("side_by_side", [False, True], ids=["trial", "side_by_side"])
def test_d4_with_a_run_holding_the_lock_the_trial_exits_75_and_changes_nothing(
    tmp_path, monkeypatch, capsys, side_by_side,
):
    """Neon 5.7: the trial and the side-by-side take the run lock; busy -> RunBusy, exit 75."""
    from portraits.pipeline.run import RunBusy, run_lock
    from portraits.pipeline.side_by_side import run_side_by_side
    from portraits.pipeline.trial import TrialOptions, run_trial

    world = _examples_world(tmp_path, monkeypatch, cloud=side_by_side,
                            overrides={"budgets.side_by_side": 100.0})
    before = h.counts(world.ctx.db)
    files = h.archive_files(world)
    args = ("--side-by-side",) if side_by_side else ()
    try:
        with run_lock(world.ctx):
            code, answer = h.run_cli(world.ctx, capsys, *args)
            with pytest.raises(RunBusy):
                if side_by_side:
                    run_side_by_side(world.ctx, TrialOptions(side_by_side=True))
                else:
                    run_trial(world.ctx, TrialOptions())
    finally:
        W.forget_fakes()
    assert code == 75, answer
    assert answer["ok"] is False and answer["error"]["code"] == "busy", answer
    assert world.mserver.calls == []
    assert _trial_runs(world) == []
    assert world.ctx.db.execute("SELECT COUNT(*) FROM spend").fetchone()[0] == 0
    assert h.counts(world.ctx.db) == before and h.archive_files(world) == files
    assert not (world.busy / "portraits").exists()


# --- SIGTERM ---------------------------------------------------------------------------------


def _sigterm_at(world, n_call: int, probe: dict):
    """At model request `n_call`: see whether the run lock is held, then send SIGTERM."""
    from portraits.pipeline.run import RunBusy, run_lock

    def hook(n, url, body):
        if n != n_call:
            return
        try:
            with run_lock(world.ctx):
                probe["lock_held"] = False
        except RunBusy:
            probe["lock_held"] = True
        d.send_sigterm()

    d.on_model_call(world, hook)


def test_d4_sigterm_stops_the_trial_cleanly_with_a_partial_result_and_board(
    tmp_path, monkeypatch,
):
    """Neon 5.7: the trial holds the run lock, catches SIGTERM, sends nothing more, and writes a
    partial result.json and board.json with stopped_by "stop"."""
    from portraits.pipeline.trial import TrialOptions, run_trial

    world = _examples_world(tmp_path, monkeypatch)
    probe: dict = {}
    _sigterm_at(world, 2, probe)
    try:
        with d.SigtermGuard() as guard:
            result = run_trial(world.ctx, TrialOptions(examples=True))
            restored = signal.getsignal(signal.SIGTERM)
    finally:
        W.forget_fakes()
    assert guard.hits == [], "SIGTERM reached the previous handler: the trial installs none"
    assert restored == guard.handler, "the trial didn't put the previous SIGTERM handler back"
    assert probe.get("lock_held") is True, "the trial runs without the run lock"
    assert len(world.mserver.calls) == 2, "model requests were sent after SIGTERM"
    res = _assert_partial_files(world, result, "stop", items=3)
    assert result.winner is None and res["winner"] is None


def test_d4_sigterm_stops_the_side_by_side_cleanly_with_a_partial_result_and_board(
    tmp_path, monkeypatch,
):
    """Neon 5.7: the side-by-side holds the run lock, catches SIGTERM, sends nothing more, and
    writes a partial result.json and board.json with stopped_by "stop"."""
    from portraits.pipeline.side_by_side import run_side_by_side
    from portraits.pipeline.trial import TrialOptions

    world = _examples_world(tmp_path, monkeypatch, cloud=True,
                            overrides={"budgets.side_by_side": 100.0})
    probe: dict = {}
    _sigterm_at(world, 2, probe)
    try:
        with d.SigtermGuard() as guard:
            result = run_side_by_side(world.ctx, TrialOptions(side_by_side=True))
            restored = signal.getsignal(signal.SIGTERM)
    finally:
        W.forget_fakes()
    assert guard.hits == [], "SIGTERM reached the previous handler: the side-by-side installs none"
    assert restored == guard.handler
    assert probe.get("lock_held") is True, "the side-by-side runs without the run lock"
    assert len(world.mserver.calls) == 2, "model requests were sent after SIGTERM"
    res = _assert_partial_files(world, result, "stop")
    assert all(step["verdict"] is None for step in res["steps"].values())


# --- a call, and a higher job ----------------------------------------------------------------


def test_d4_a_call_mid_trial_gives_the_card_back_and_the_trial_goes_on_after_it(
    tmp_path, monkeypatch,
):
    """Neon 5.7: a call starting mid-trial pauses it at the run's checkpoint without holding
    busy.d/portraits; it takes the card again and finishes once the call ends."""
    from portraits.pipeline.trial import TrialOptions, run_trial

    world = _examples_world(tmp_path, monkeypatch)
    call_on = Path(world.ctx.settings.value("paths.call_marker"))
    started: list = []
    ended: list = []
    during_call: list = []

    def call_starts(n, url, body):
        if n == 1:
            call_on.parent.mkdir(parents=True, exist_ok=True)
            call_on.write_text("", encoding="utf-8")
            started.append(world.clock.now())

    def watch(clock):
        if started and call_on.exists():
            during_call.append(d.marker(world))
            if clock.now() - started[0] >= timedelta(minutes=5):
                call_on.unlink()
                ended.append(clock.now())

    d.on_model_call(world, call_starts)
    d.on_sleep(world, monkeypatch, watch)
    try:
        result = run_trial(world.ctx, TrialOptions(examples=True))
    finally:
        W.forget_fakes()
    assert ended, "the trial never waited for the call to end"
    assert during_call and all(m is None for m in during_call), \
        "busy.d/portraits was held during the call"
    later = world.call_times[1:]
    assert later and all(t >= ended[0] for t in later), "a model request was sent during the call"
    assert {c["marker"] for c in world.mserver.calls} == {MY_PID}
    assert result.stopped_by is None and result.winner is not None
    assert not (world.busy / "portraits").exists()


def test_d4_a_higher_job_mid_trial_gets_the_card_and_past_the_wait_the_trial_stops_no_turn(
    tmp_path, monkeypatch,
):
    """Neon 5.7: `enlarge` starting mid-trial gets the card (busy.d/portraits removed while the
    trial waits); still there past max_wait_minutes, the trial stops cleanly with stopped_by
    "no_turn" and partial files; enlarge's marker is left alone."""
    from portraits.pipeline.trial import TrialOptions, run_trial

    world = _examples_world(tmp_path, monkeypatch)
    enlarge = world.busy / "enlarge"
    appeared: list = []
    while_waiting: list = []

    def enlarge_starts(n, url, body):
        if n == 2:
            h.write_marker(enlarge, os.getpid())  # a live process: this one
            appeared.append(world.clock.now())

    def watch(clock):
        if appeared and enlarge.exists():
            while_waiting.append(d.marker(world))

    d.on_model_call(world, enlarge_starts)
    d.on_sleep(world, monkeypatch, watch)
    try:
        result = run_trial(world.ctx, TrialOptions(examples=True))
    finally:
        W.forget_fakes()
    assert len(world.mserver.calls) == 2, "model requests were sent while enlarge held the card"
    assert while_waiting and all(m is None for m in while_waiting), \
        "busy.d/portraits was held while enlarge had the card"
    limit = float(world.ctx.settings.value("worker_card.max_wait_minutes")) * 60
    assert world.clock.now() - appeared[0] >= timedelta(seconds=limit)
    res = _assert_partial_files(world, result, "no_turn", items=3)
    assert res["winner"] is None
    assert enlarge.exists()


# --- the worker card's time for the night ----------------------------------------------------


def _record_card_time(world, seen: list):
    def hook(n, url, body):
        if not url.startswith("https://openrouter.ai/"):
            seen.append(d.card_seconds(world.ctx.db))

    d.on_model_call(world, hook)


def test_d4_the_trial_stops_at_the_worker_cards_time_for_the_night(tmp_path, monkeypatch):
    """Neon 5.7: the trial sends no local request once worker_card.max_minutes_per_night is
    used, and stops cleanly with stopped_by "time_budget" and partial files."""
    from portraits.pipeline.trial import TrialOptions, run_trial

    minutes = 1  # the smallest the settings allow; the full trial books about 180 s here
    monkeypatch.setattr(h, "LOCAL_SECONDS", 12.0)  # each local request takes 12 s
    world = _examples_world(tmp_path, monkeypatch,
                            overrides={"worker_card.max_minutes_per_night": minutes})
    seen: list = []
    _record_card_time(world, seen)
    try:
        result = run_trial(world.ctx, TrialOptions(examples=True))
    finally:
        W.forget_fakes()
    assert seen, "the trial sent nothing"
    assert all(s < minutes * 60 for s in seen), \
        f"local requests sent past the night's {minutes * 60:.0f} s: {seen}"
    res = _assert_partial_files(world, result, "time_budget", items=3)
    assert res["winner"] is None


def test_d4_the_side_by_side_stops_at_the_worker_cards_time_for_the_night(
    tmp_path, monkeypatch,
):
    """Neon 5.7: the side-by-side sends no local request once worker_card.max_minutes_per_night
    is used, and stops cleanly with stopped_by "time_budget" and partial files."""
    from portraits.pipeline.side_by_side import run_side_by_side
    from portraits.pipeline.trial import TrialOptions

    minutes = 1  # the smallest the settings allow; the full run books about 150 s here
    monkeypatch.setattr(h, "LOCAL_SECONDS", 12.0)  # each local request takes 12 s
    world = _examples_world(tmp_path, monkeypatch, cloud=True,
                            overrides={"worker_card.max_minutes_per_night": minutes,
                                       "budgets.side_by_side": 100.0})
    seen: list = []
    _record_card_time(world, seen)
    try:
        result = run_side_by_side(world.ctx, TrialOptions(side_by_side=True))
    finally:
        W.forget_fakes()
    assert seen, "the side-by-side sent nothing locally"
    assert all(s < minutes * 60 for s in seen), \
        f"local requests sent past the night's {minutes * 60:.0f} s: {seen}"
    res = _assert_partial_files(world, result, "time_budget")
    assert all(step["verdict"] is None for step in res["steps"].values())
