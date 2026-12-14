"""F-25's checks, part 2: turns on the worker card and pauses for calls (RUN-15).

Covers `worker_card_turn(ctx)` and `should_pause(ctx)` in `portraits.pipeline.turns`, and the run
waiting for a turn, giving up with "no turn tonight", and pausing while `call-on` exists. The
shapes are fixed in `test_f25_queue.py`'s docstring (markers hold a process id as text; the
marker folder and the call marker are `paths.busy_dir` and `paths.call_marker`; waiting uses
`ctx.clock.sleep`, so the fake clock's hooks see each wait; giving up raises an exception whose
message says "no turn tonight", and the command answers exit 75).
"""

from __future__ import annotations

import importlib.util
import os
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
ALICE, BERTRAM = h.ALICE, h.BERTRAM
HIGHER = ("sermon", "music", "library")


def _remove_after(world, path: Path, seconds: float, record: list):
    """A clock hook: once `seconds` have been slept, remove `path` and note when."""

    def hook(clock):
        if path.exists():
            # while another job holds the card, the run holds no marker of its own
            record.append((world.busy / "portraits").exists())
            if clock.slept >= seconds:
                path.unlink()
                record.append(clock.now())

    world.clock.hooks.append(hook)


def test_f25_worker_card_turn_holds_the_portraits_marker_with_its_process_id_and_removes_it(
    tmp_path, monkeypatch
):
    from portraits.pipeline.turns import worker_card_turn

    world = h.make_world(tmp_path, monkeypatch)
    marker = world.busy / "portraits"
    inside = []
    with worker_card_turn(world.ctx):
        inside.append(marker.read_text(encoding="utf-8").strip())
    assert inside == [str(os.getpid())]
    assert not marker.exists()
    assert world.clock.slept == 0


@pytest.mark.parametrize("name", HIGHER)
def test_f25_a_marker_whose_process_is_gone_is_ignored(tmp_path, monkeypatch, name):
    from portraits.pipeline.turns import worker_card_turn

    world = h.make_world(tmp_path, monkeypatch)
    h.write_marker(world.busy / name, h.dead_pid())
    ran = []
    with worker_card_turn(world.ctx):
        ran.append(world.clock.now())
    assert ran == [h.T0]  # no wait at all
    assert world.clock.slept == 0


@pytest.mark.parametrize("name", HIGHER)
def test_f25_a_live_higher_marker_makes_the_turn_wait_and_past_the_wait_limit_there_is_no_turn_tonight(  # noqa: E501
    tmp_path, monkeypatch, name
):
    from portraits.pipeline.turns import worker_card_turn

    world = h.make_world(tmp_path, monkeypatch)
    h.write_marker(world.busy / name, os.getpid())  # a live process: this one
    portraits_marker_seen = []
    world.clock.hooks.append(
        lambda clock: portraits_marker_seen.append((world.busy / "portraits").exists()))
    ran = []
    with pytest.raises(Exception, match="no turn tonight"):
        with worker_card_turn(world.ctx):
            ran.append(True)
    limit = world.ctx.settings.value("worker_card.max_wait_minutes") * 60
    assert ran == []
    assert world.clock.slept >= limit
    assert world.clock.now() - h.T0 >= timedelta(seconds=limit)
    assert portraits_marker_seen and not any(portraits_marker_seen)
    assert not (world.busy / "portraits").exists()
    assert (world.busy / name).exists()  # another job's marker is never touched


def test_f25_the_turn_is_taken_once_the_higher_marker_goes(tmp_path, monkeypatch):
    from portraits.pipeline.turns import worker_card_turn

    world = h.make_world(tmp_path, monkeypatch)
    sermon = h.write_marker(world.busy / "sermon", os.getpid())
    record: list = []
    _remove_after(world, sermon, 600, record)
    inside = []
    with worker_card_turn(world.ctx):
        inside.append((world.clock.now(), (world.busy / "portraits").read_text().strip()))
    gone_at = record[-1]
    assert inside and inside[0][0] >= gone_at >= h.T0 + timedelta(seconds=600)
    assert inside[0][1] == str(os.getpid())
    assert not any(x for x in record[:-1])  # no portraits marker while the sermon held it


def test_f25_should_pause_names_a_call_while_call_on_exists(tmp_path, monkeypatch):
    from portraits.pipeline.turns import should_pause

    world = h.make_world(tmp_path, monkeypatch)
    assert should_pause(world.ctx) is None
    world.call_on.write_text("", encoding="utf-8")
    reason = should_pause(world.ctx)
    assert isinstance(reason, str) and reason
    world.call_on.unlink()
    assert should_pause(world.ctx) is None


@pytest.mark.parametrize("name", HIGHER)
def test_f25_past_the_wait_limit_the_run_ends_with_no_turn_tonight_and_spends_nothing(
    tmp_path, monkeypatch, capsys, name
):
    world = h.make_world(tmp_path, monkeypatch, cloud=True)
    h.add_teachers(world.ctx.db)
    h.write_marker(world.busy / name, os.getpid())
    fake = h.install_teacher(monkeypatch, h.FakeTeacher(
        {ALICE: [("model", "precheck"), ("model", "note_kind"), ("publish",)]}))

    code, answer = h.run_cli(world, capsys, "--teachers", ALICE)

    assert code == 75, answer
    assert answer["ok"] is False
    assert "no turn tonight" in answer["error"]["message"]
    assert fake.calls == []
    assert world.http.posts == []
    assert h.spend_rows(world.ctx.db) == []
    assert world.ctx.db.execute("SELECT COUNT(*) FROM worker_time").fetchone()[0] == 0
    assert world.ctx.db.execute("SELECT COUNT(*) FROM portraits").fetchone()[0] == 0
    assert not (world.busy / "portraits").exists()


def test_f25_a_live_sermon_marker_makes_the_run_wait_before_using_the_worker_card(
    tmp_path, monkeypatch, capsys
):
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    sermon = h.write_marker(world.busy / "sermon", os.getpid())
    record: list = []
    _remove_after(world, sermon, 900, record)
    fake = h.install_teacher(monkeypatch, h.FakeTeacher({ALICE: [("model", "note_kind")]}))

    code, answer = h.run_cli(world, capsys, "--teachers", ALICE)

    assert code == 0, answer
    gone_at = record[-1]
    assert [c[0] for c in fake.calls] == [ALICE]
    assert gone_at >= h.T0 + timedelta(seconds=900)
    assert all(p["at"] >= gone_at for p in world.http.posts) and world.http.posts
    assert not any(x for x in record[:-1])


def test_f25_while_call_on_exists_the_run_pauses_before_its_next_step_and_goes_on_when_its_gone(  # noqa: E501
    tmp_path, monkeypatch, capsys
):
    world = h.make_world(tmp_path, monkeypatch)
    h.add_teachers(world.ctx.db)
    steps = [("model", "note_kind"), ("model", "note_kind"), ("publish",)]
    fake = h.install_teacher(monkeypatch, h.FakeTeacher({ALICE: steps, BERTRAM: steps}))
    calls: list = []

    def call_starts(http, url, body):
        if not calls:
            world.call_on.write_text("", encoding="utf-8")  # a call starts during step 1
            calls.append(http.clock.now())

    world.http.on_post.append(call_starts)
    record: list = []

    def hook(clock):
        if world.call_on.exists() and clock.now() - calls[0] >= timedelta(minutes=5):
            world.call_on.unlink()
            record.append(clock.now())

    world.clock.hooks.append(hook)

    code, answer = h.run_cli(world, capsys, "--teachers", f"{ALICE},{BERTRAM}")

    assert code == 0, answer
    assert record, "the run never waited for the call to end"
    ended = record[0]
    posts = world.http.posts
    assert len(posts) == 4
    assert posts[0]["at"] == calls[0]
    assert all(p["at"] >= ended for p in posts[1:])  # nothing sent while the call was on
    assert [c[0] for c in fake.calls] == [ALICE, BERTRAM]
    assert answer["result"]["stopped_by"] is None
