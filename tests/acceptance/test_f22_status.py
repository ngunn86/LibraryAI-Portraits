"""F-22 acceptance, part 3: `portraits status [--json]`, and both commands' `--json` answers
against F-59's schemas (RUN-05, RUN-14).

Shapes (with `test_f22_doctor.py`'s):
- `src/portraits/cli/commands/status.py`: F-01's `COMMAND` named `status`, run as
  `main(["status", "--json"], ctx_factory=lambda: ctx)`; exit 0 and `{"ok": true, "command":
  "status", "result": control.status(ctx)}`, the dict F-59's `control.status(ctx)` gives (as
  JSON: F-01's `emit` writes it with `default=str`). `status` adds nothing of its own, reads only
  the database and the paths, makes no request and no model call, and writes nothing.
- The fixture database (`fill_status_db` in `tests/fixtures/f22/f22_helpers.py`; F-59's fixture
  database didn't exist when these tests were written): two runs, the last (4242) tonight,
  stopped by the night cap; a queued teacher job and a done one; $1.25 of cloud spend and 600 s
  of worker-card time tonight; a held original (CC BY-SA 1.0, SRC-02) of `f22-held-teacher`; a
  teacher to identify (IN-13: no ids or dates, a suggestion) `f22-to-identify`; a trial run.
  What status shows of it is F-59's; here: the last run's id, tonight's $1.25, and both waiting
  teachers' ids appear in the answer.
- F-59's schemas: `src/portraits/cli/schemas/doctor.schema.json` and `status.schema.json`.
  F-59's card names `status.schema.json` both as the `status` command's schema and as
  `control.status`'s; the helper `validate_answer` checks the whole answer against
  `answer.schema.json` when F-59 keeps F-01's envelope there, then the answer against a command
  schema that describes it whole (one naming `ok`), else the answer's `result`.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f22" / "f22_helpers.py"


def _load():
    if "f22_helpers" in sys.modules:
        return sys.modules["f22_helpers"]
    spec = importlib.util.spec_from_file_location("f22_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["f22_helpers"] = module
    spec.loader.exec_module(module)
    return module


H = _load()


@pytest.fixture()
def status_ctx(tmp_path, monkeypatch):
    """F-04's test context on a fixture database file, with fake secrets and spies."""
    from portraits.config import Env, Paths, load_settings
    from portraits.context import FakeClock, SilentLog, make_test_ctx
    from portraits.db.store import migrate, open_db

    for name in ("db", "work", "archive", "busy.d"):
        (tmp_path / name).mkdir()
    db_path = tmp_path / "db" / "portraits.db"
    monkeypatch.setenv("PORTRAITS_DB", str(db_path))
    monkeypatch.setenv("PORTRAITS_ARCHIVE", str(tmp_path / "archive"))
    monkeypatch.setenv("PORTRAITS_WORK", str(tmp_path / "work"))
    settings = load_settings(overrides={
        "paths.db": str(db_path),
        "paths.archive_root": str(tmp_path / "archive"),
        "paths.work_dir": str(tmp_path / "work"),
        "paths.busy_dir": str(tmp_path / "busy.d"),
        "paths.call_marker": str(tmp_path / "call-on"),
    })
    conn = open_db(db_path, check_same_thread=False)
    migrate(conn)
    H.fill_status_db(conn)
    env = Env({"USER_AGENT_CONTACT": H.CONTACT, **H.fake_secrets()})
    ctx = make_test_ctx(
        db=conn, env=env, settings=settings,
        paths=Paths(db=db_path, archive_root=tmp_path / "archive", work_dir=tmp_path / "work"),
        clock=FakeClock(H.NOW), log=SilentLog(),
        http=H.Spy("http"), models=H.Spy("models"), store=H.Spy("store"),
    )
    yield ctx
    conn.close()


def test_f22_status_shows_the_queue_recent_runs_spend_and_whats_waiting_from_a_fixture_database(
    status_ctx, capsys, tmp_path
):
    from portraits.control import status

    dump = H.db_dump(status_ctx.paths.db)
    files = H.files_snapshot(tmp_path)

    answer = H.run_command(capsys, ["status", "--json"], lambda: status_ctx)
    assert answer.code == 0, answer.out + answer.err
    out = answer.json
    assert out["ok"] is True and out["command"] == "status"
    direct = json.loads(json.dumps(status(status_ctx), ensure_ascii=False, default=str))
    assert out["result"] == direct, "status prints control.status() as it is"

    values = H.find_values(out["result"])
    assert H.LAST_RUN_ID in values or str(H.LAST_RUN_ID) in values, "the last run isn't shown"
    assert any(isinstance(v, (int, float)) and not isinstance(v, bool)
               and abs(v - H.TONIGHT_USD) < 1e-9 for v in values), "tonight's spend isn't shown"
    text = json.dumps(out["result"])
    assert H.HELD_TEACHER in text, "the held original isn't among the waiting items"
    assert H.TO_IDENTIFY in text, "the teacher to identify isn't among the waiting items"

    # read only: no request, no model call, nothing written
    assert status_ctx.http.calls == [] and status_ctx.models.calls == []
    assert status_ctx.store.calls == []
    assert H.db_dump(status_ctx.paths.db) == dump
    assert H.files_snapshot(tmp_path) == files
    for value in H.secret_values():
        assert value not in answer.out + answer.err


def test_f22_status_without_json_prints_the_status_and_exits_zero(status_ctx, capsys):
    answer = H.run_command(capsys, ["status"], lambda: status_ctx)
    assert answer.code == 0, answer.err
    assert answer.out.strip(), "plain status printed nothing"
    assert str(H.LAST_RUN_ID) in answer.out


@pytest.mark.loopback
def test_f22_doctor_json_and_status_json_validate_against_f59s_schemas(
    status_ctx, tmp_path, monkeypatch, capsys
):
    answer = H.run_command(capsys, ["status", "--json"], lambda: status_ctx)
    assert answer.code == 0
    H.validate_answer("status", answer.json)

    inst = H.make_install(tmp_path / "install", monkeypatch)
    try:
        good = H.run_command(capsys, ["doctor", "--network", "--json"], lambda: inst.ctx)
        assert good.code == 0, good.out
        H.validate_answer("doctor", good.json)

        inst.llama.set_mode("drop")
        bad = H.run_command(capsys, ["doctor", "--json"], lambda: inst.ctx)
        assert bad.code == 1
        H.validate_answer("doctor", bad.json)
    finally:
        inst.close()
