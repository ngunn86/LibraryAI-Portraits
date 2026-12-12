"""F-59's checks, part 2: a schema for every command's `--json` output (RUN-05, RUN-14).

Check covered here: the `--json` output of `sync`, `survey`, `run`, `trial`, `deliver` and `poll`,
on fixtures, validates against its schema.

Shapes this file fixes (the card names the folder and the files; the split between the envelope
and the result is the test author's, so `control.status()` validates against `status.schema.json`
as the card says and `status --json` too):

- `src/portraits/cli/schemas/` (package data, found beside `portraits/cli/__init__.py`) holds,
  each a JSON Schema of draft 2020-12 (`"$schema": "https://json-schema.org/draft/2020-12/schema"`)
  whose top level is an object:
  - `answer.schema.json`: the envelope every command prints with `--json` (F-01's frame), one
    of `{"ok": true, "command": <name>, "result": <object>}` and `{"ok": false, "command": <name
    or null>, "error": {"code": <text>, "message": <text>, ...}}`; an ok answer without `result`,
    or a failed one without `error`, `error.code` or `error.message`, is refused;
  - `<command>.schema.json` for each of the eight commands (`sync`, `survey`, `run`, `trial`,
    `deliver`, `poll`, `status`, `doctor`): the command's `result`, requiring every field its
    card fixes (its locked tests' docstrings):
    - `sync` (F-31): `commit`, `added`, `renamed`, `updated`, `unchanged`, `left_list`,
      `row_problems`, `refused_ids`, `slug_clashes`, `eligibility`;
    - `survey` (F-38): `SurveyReport`'s `run_id`, `sources`, `teachers`, `counts`, `by_source`,
      `no_candidate`, `pairs`;
    - `run` (F-25), one of three forms: the run's report (OUT-06's fields, as
      `test_f25_queue.py` fixes them), the dry run's plan (`teachers`, `estimated_cloud_usd`,
      `estimated_worker_minutes`), and the nightly's `{"steps", "report"}`;
    - `trial` (F-28): `trial_run_id`, `kind`, `stopped_by`, `result_json`, `board_json`;
    - `deliver` (F-58): `made`, `answers`, `skipped`, `failed`, `changed`;
    - `poll` (F-45): `applied`, `duplicates`, `conflicts`, `invalid`, `cursor`, `error`;
    - `status`: `control.status()` (`test_f59_status.py`);
    - `doctor`: F-22's `doctor --json` result, which F-22 builds to (only its validity is
      checked here).
- "requires" is checked by removing each field from a real answer: the answer then fails.

The commands run in this process (`main([...], ctx_factory=lambda: ctx)`) on their own cards'
fixtures, read-only: F-31's (`tests/fixtures/f31/`), F-38's (`f38/`), F-25's (`f25/`), F-28's
(`f28/`, over F-23's world), F-58's (`f58/`) and F-45's (`f45/`, a fake outbox on loopback).
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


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


h = _load("f59_helpers", FIXTURES / "f59" / "f59_helpers.py")

DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
SYNC_KEYS = ("commit", "added", "renamed", "updated", "unchanged", "left_list", "row_problems",
             "refused_ids", "slug_clashes", "eligibility")
SURVEY_KEYS = ("run_id", "sources", "teachers", "counts", "by_source", "no_candidate", "pairs")
RUN_REPORT_KEYS = ("run_id", "started", "ended", "teachers_done", "portraits", "spend_usd",
                   "worker_seconds", "set_aside", "skipped", "outbox_applied",
                   "requests_refused", "packages", "row_problems", "suggestions", "errors",
                   "stopped_by")
PLAN_KEYS = ("teachers", "estimated_cloud_usd", "estimated_worker_minutes")
TRIAL_KEYS = ("trial_run_id", "kind", "stopped_by", "result_json", "board_json")
DELIVER_KEYS = ("made", "answers", "skipped", "failed", "changed")
POLL_KEYS = ("applied", "duplicates", "conflicts", "invalid", "cursor", "error")


def _answer(capsys) -> dict:
    out = capsys.readouterr().out.strip().splitlines()
    assert out, "the command printed no answer on stdout"
    return json.loads(out[-1])


def _main(capsys, ctx, *argv: str) -> tuple[int, dict]:
    from portraits.cli.__main__ import main

    capsys.readouterr()
    code = main([*argv, "--json"], ctx_factory=lambda: ctx)
    return code, _answer(capsys)


# --- the schemas themselves -----------------------------------------------------------------


@pytest.mark.parametrize("name", [f"{c}.schema.json" for c in h.COMMANDS] + ["answer.schema.json"])
def test_f59_each_schema_is_a_draft_2020_12_schema_of_an_object(name):
    import jsonschema

    path = h.schemas_dir() / name
    assert path.is_file(), f"missing {path}"
    schema = json.loads(path.read_text(encoding="utf-8"))
    assert schema.get("$schema") == DRAFT_2020_12
    jsonschema.Draft202012Validator.check_schema(schema)
    assert h.errors(name, "a string, not an object"), f"{name} accepts a non-object"


def test_f59_the_answer_schema_takes_both_forms_and_refuses_a_broken_envelope():
    ok = {"ok": True, "command": "deliver", "result": {}}
    failed = {"ok": False, "command": "run",
              "error": {"code": "busy", "message": "another run holds the lock"}}
    usage = {"ok": False, "command": None,
             "error": {"code": "usage", "message": "portraits: no command given"}}
    for good in (ok, failed, usage):
        assert h.errors("answer.schema.json", good) == [], good
    for bad in (
        {"ok": True, "command": "deliver"},
        {"ok": False, "command": "run"},
        {"ok": False, "command": "run", "error": {"message": "no code"}},
        {"ok": False, "command": "run", "error": {"code": "busy"}},
        {"command": "deliver", "result": {}},
    ):
        assert h.errors("answer.schema.json", bad), bad


# --- sync (F-31) ------------------------------------------------------------------------------


def test_f59_sync_json_output_validates_against_its_schema(tmp_path, monkeypatch, capsys):
    from portraits.context import FakeClock, make_test_ctx
    from portraits.db.store import open_test_db

    f31 = _load("f31_helpers", FIXTURES / "f31" / "f31_helpers.py")
    now = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)
    s = f31.settings()
    owner, repo = f31.pipeline_repo(s)
    transport = f31.Transport(github=f31.contents_response(f31.main_csv(), owner=owner,
                                                           repo=repo))
    client, s, env = f31.make_client(tmp_path, monkeypatch, transport, name="f59")
    ctx = make_test_ctx(db=open_test_db(tmp_path / "sync.db"), settings=s, env=env, http=client,
                        clock=FakeClock(now))

    code, answer = _main(capsys, ctx, "sync")

    assert code == 0, answer
    h.check_answer(answer, "sync")
    h.assert_schema_requires("sync.schema.json", answer["result"], SYNC_KEYS)

    # a failure (no GITHUB_TOKEN) is the envelope's other form
    other = tmp_path / "no-token"
    other.mkdir()
    client2, s2, env2 = f31.make_client(other, monkeypatch, f31.Transport(),
                                        with_token=False, name="f59-none")
    ctx2 = make_test_ctx(db=open_test_db(other / "sync.db"), settings=s2, env=env2,
                         http=client2, clock=FakeClock(now))
    code, answer = _main(capsys, ctx2, "sync")
    assert code == 1 and answer["ok"] is False
    h.check_answer(answer, "sync")


# --- survey (F-38) ----------------------------------------------------------------------------


def test_f59_survey_json_output_validates_against_its_schema(tmp_path, monkeypatch, capsys):
    import portraits.sources.registered as registered
    from portraits.config import load_settings, read_env
    from portraits.context import FakeClock, make_test_ctx
    from portraits.db.store import open_test_db
    from portraits.net.client import make_http_client

    f38 = FIXTURES / "f38"
    recorded = _load("f38_recorded_transport", f38 / "recorded_transport.py")
    stand_ins = ("f38_commons", "f38_standin")
    for name in stand_ins:
        sys.modules.pop(f"portraits.sources.registered.{name}", None)
    monkeypatch.setattr(registered, "__path__", [str(f38 / "registered")])

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f59-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    settings = load_settings()
    env = read_env(env_file)
    client = make_http_client(settings, env, mode="live",
                              transport=recorded.RecordedTransport(f38),
                              cache_dir=tmp_path / "http-cache")
    conn = open_test_db(tmp_path / "survey.db")
    conn.execute(
        "INSERT INTO teachers (teacher_id, name, aliases, born, died, wikidata_qid, lcnaf_id,"
        " ids_from, dates_from, key_works, suggestion, list_row, on_list, first_seen, last_seen)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 'list', 'list', '[]', '{}', ?, 1, ?, ?)",
        ("charles-fillmore", "Charles Fillmore", json.dumps(["Charles S. Fillmore"]), 1854,
         1948, "Q9900003801", "n80003801", json.dumps({"row": 2, "commit": "1" * 40}),
         "2026-12-08T03:00:00+00:00", "2026-12-09T03:00:00+00:00"))
    conn.commit()
    ctx = make_test_ctx(db=conn, settings=settings, env=env, http=client,
                        clock=FakeClock(datetime(2026, 12, 9, 4, 0, tzinfo=UTC)),
                        models=h.Spy("models"), store=h.Spy("store"))
    try:
        code, answer = _main(capsys, ctx, "survey", "--teacher", "charles-fillmore")
    finally:
        for name in stand_ins:
            sys.modules.pop(f"portraits.sources.registered.{name}", None)

    assert code == 0, answer
    h.check_answer(answer, "survey")
    h.assert_schema_requires("survey.schema.json", answer["result"], SURVEY_KEYS)


# --- run (F-25): the report, the dry run's plan and the nightly -------------------------------


def _f25():
    return _load("f25_helpers", FIXTURES / "f25" / "f25_helpers.py")


def test_f59_run_json_output_validates_against_its_schema(tmp_path, monkeypatch, capsys):
    f25 = _f25()
    world = f25.make_world(tmp_path, monkeypatch)
    f25.add_teachers(world.ctx.db)
    f25.install_teacher(monkeypatch, f25.FakeTeacher({
        f25.ALICE: [("model", "note_kind"), ("set_aside", "the draft failed its check twice"),
                    ("publish",)],
    }))

    code, answer = f25.run_cli(world, capsys, "--teachers", f25.ALICE)

    assert code == 0, answer
    h.check_answer(answer, "run")
    h.assert_schema_requires("run.schema.json", answer["result"], RUN_REPORT_KEYS)


def test_f59_run_dry_run_json_output_validates_against_its_schema(tmp_path, monkeypatch, capsys):
    f25 = _f25()
    world = f25.make_world(tmp_path, monkeypatch)
    f25.add_teachers(world.ctx.db)
    f25.install_teacher(monkeypatch, f25.FakeTeacher())

    code, answer = f25.run_cli(world, capsys, "--dry-run", "--teachers",
                               f"{f25.ALICE},{f25.CORA}")

    assert code == 0, answer
    h.check_answer(answer, "run")
    h.assert_schema_requires("run.schema.json", answer["result"], PLAN_KEYS)


def test_f59_run_nightly_json_output_validates_against_its_schema(tmp_path, monkeypatch, capsys):
    f25 = _f25()
    world = f25.make_world(tmp_path, monkeypatch)
    f25.install_teacher(monkeypatch, f25.FakeTeacher())

    code, answer = f25.run_cli(world, capsys, "--nightly")

    assert code == 0, answer
    h.check_answer(answer, "run")
    h.assert_schema_requires("run.schema.json", answer["result"], ("steps", "report"))
    h.assert_schema_requires("run.schema.json", answer["result"],
                             [("report", k) for k in ("run_id", "stopped_by", "row_problems")])


# --- trial (F-28) -----------------------------------------------------------------------------


def test_f59_trial_json_output_validates_against_its_schema(tmp_path, monkeypatch, capsys):
    f28 = _load("f28_helpers", FIXTURES / "f28" / "f28_helpers.py")
    group = ("gu-group", {"precheck": {"one_person": False, "verdict": "fail",
                                       "reasons": ["two people"]}})
    world = f28.trial_world(tmp_path, monkeypatch, [f28.teacher("gus-trial", group)])
    f28.add_survey_run(world.ctx.db, f28.survey_report(world))
    try:
        code, trial = f28.run_cli(world.ctx, capsys)
        code2, side = f28.run_cli(world.ctx, capsys, "--side-by-side")
    finally:
        f28.W.forget_fakes()

    assert code == 0, trial
    h.check_answer(trial, "trial")
    h.assert_schema_requires("trial.schema.json", trial["result"], TRIAL_KEYS)
    assert code2 == 0, side
    h.check_answer(side, "trial")
    assert side["result"]["kind"] == "side_by_side"


# --- deliver (F-58) ---------------------------------------------------------------------------


def test_f59_deliver_json_output_validates_against_its_schema(tmp_path, capsys):
    f58 = _load("f58_helpers", FIXTURES / "f58" / "f58_helpers.py")
    ctx = f58.make_ctx(tmp_path)
    f58.add_teacher(ctx.db)
    f58.publish(ctx)
    with ctx.db:  # the manifest's teacher block fails the validator (F-58's own failure case)
        ctx.db.execute("UPDATE teachers SET wikidata_qid = 'not-a-qid' WHERE teacher_id = ?",
                       (f58.TID,))

    code, refused = _main(capsys, ctx, "deliver")

    assert code == 0, refused
    h.check_answer(refused, "deliver")
    assert refused["result"]["failed"], "the fixture's manifest was refused"

    with ctx.db:
        ctx.db.execute("UPDATE teachers SET wikidata_qid = ? WHERE teacher_id = ?",
                       (f58.TEACHER["wikidata_qid"], f58.TID))
    code, made = _main(capsys, ctx, "deliver")

    assert code == 0, made
    h.check_answer(made, "deliver")
    assert made["result"]["made"]
    h.assert_schema_requires("deliver.schema.json", made["result"], DELIVER_KEYS)


# --- poll (F-45) ------------------------------------------------------------------------------


@pytest.mark.loopback
def test_f59_poll_json_output_validates_against_its_schema(tmp_path, capsys):
    f45 = _load("f45_helpers", FIXTURES / "f45" / "f45_helpers.py")
    world = f45.make_world(tmp_path)
    try:
        ctx = world.ctx
        pid = f45.publish(ctx)
        world.outbox.add(f45.approve_item(1, pid),
                         f45.item(2, "turn_down", f45.TID, pid))  # invalid: no reason

        code, answer = _main(capsys, ctx, "poll")

        assert code == 0, answer
        h.check_answer(answer, "poll")
        assert answer["result"]["invalid"], "the fixture's invalid item is listed"
        h.assert_schema_requires("poll.schema.json", answer["result"], POLL_KEYS)

        world.outbox.stop()  # the library not answering: still one answer, in a schema's form
        code, answer = _main(capsys, ctx, "poll")
        h.check_answer(answer, "poll")
    finally:
        world.close()
