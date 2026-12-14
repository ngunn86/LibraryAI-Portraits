"""F-59's checks, part 1: `control.status(ctx)`, what the nexus-ai app shows (RUN-14).

Checks covered here (one test each, named with the check's words), with the card's main example:
- `control.status()` on a fixture database answers every field and validates against
  `status.schema.json`; with nothing running and no runs yet, it answers an empty state;
- `status` makes no network call and writes nothing (it can run while a run holds the
  database, WAL);
- no secret, and no fake secret, appears in the status answer.

Shapes this file fixes (the card names `status(ctx) -> dict` in `src/portraits/control.py` and
its contents; the field names and forms are the test author's plainest choice):

`portraits.control.status(ctx) -> dict`, a JSON-ready dict (`json.dumps` needs no `default`),
the same object `portraits status --json` (F-22) prints as its `result`. Times are F-04's stored
text, as stored; "now" is `ctx.clock.now()`. Keys:
- `running`: None, or `{"run_id": int, "since": <the run's runs.started>, "teacher_id": <the
  teacher of the job running, or None>, "step": <that job's step, or None>, "marker": bool}`.
  **A run is going only while F-25's run lock is held** (its `fcntl.flock` file in the work
  folder, `ctx.paths.work_dir`); then `running` describes the newest `runs` row of kind `run`
  without `ended`. The lock is checked without blocking, without creating the lock file and
  without keeping it. A `runs` row a killed process left without `ended` (the lock free) is not
  a run going. `marker` is true while `busy.d/portraits` (`paths.busy_dir`) names a live process.
- `last_run`: None, or the newest `runs` row of kind `run` that has `ended`: `{"run_id",
  "started", "ended", "stopped_by", "summary"}`, `summary` being counts from its OUT-06 report:
  `teachers_done`, `portraits`, `set_aside`, `skipped`, `packages`, `errors` (ints, the lengths
  of the report's lists) and `spend_usd` (the report's `spend_usd.total`). Survey runs never
  count.
- `cloud`: `{"enabled": <models.cloud.enabled>}`.
- `spend`: `{"tonight": {"usd", "cap_usd"}, "month": {"usd", "cap_usd"}, "first_pass": {"usd",
  "cap_usd", "state"}}`, counted as F-17's ledger counts its caps: `tonight` the `regular` spend
  in the night window holding now (the 24 h from the latest `schedule.hour`:00 UTC), against
  `budgets.night`; `month` the `regular` spend in now's calendar month (UTC), against
  `budgets.month`; `first_pass` all `first_pass` spend, against `budgets.first_pass`, with
  `app_settings.first_pass_state`. Sub-budgets (`trial`, `trial_examples`, `side_by_side`)
  count in none of them.
- `worker_card`: `{"tonight_minutes": <worker_time seconds in tonight's window, every backend
  but cloud and cpu, / 60>, "budget_minutes": <worker_card.max_minutes_per_night>}`.
- `packages`: `{"made": <packages rows of kind package>, "answers": <of kind answer>,
  "not_shipped": <packages not yet recorded as shipped in the archive's Shipping/>}`. The ship
  job's record format is the workstation's (Q-30); without a `Shipping/` folder, every package
  counts as not shipped.
- `versions`: `{"recipe": config.RECIPE_VERSION, "code": portraits.__version__}`.
- `waiting` ("waiting for you"), each a list of dicts unless said:
  - `teachers_to_identify` (IN-13, IN-04): teachers on the list (`on_list = 1`) with a stored
    `suggestion`, or with no Wikidata id, no LoC name id and not both years: `teacher_id`,
    `name`, `suggestion` (the stored JSON, decoded, or None);
  - `held_originals` (SRC-02): `candidates` with `verdict = 'held'`: `candidate_id`,
    `teacher_id`, `source`, `licence`;
  - `row_problems` (IN-02): the `row_problems` of `last_run`'s report, as stored;
  - `stuck_jobs`: jobs `failed`, or `running` not heard from (`heartbeat_at`) for over 60
    minutes before now (a constant in `control.py`, claude): `job_id`, `kind`, `status`,
    `teacher_id` (from its params, or None); an `error`, if shown, with every secret masked;
  - `outbox` (IN-07, IN-08): the library's items that couldn't apply: `library_decisions` and
    `requests` rows whose `status` is `conflict` or `invalid`: `item_id`, `kind`, `status`;
  - `refused_requests` (IN-06): `requests` with `status = 'refused'`: `item_id`, `kind`,
    `refused_reason`;
  - `failed_portraits` (OUT-04): portraits with `status = 'failed'` (never `making` rows):
    `portrait_id`, `teacher_id`;
  - `packages_not_made` (OUT-15): the `changes` entries after `app_settings.deliver_cursor`:
    `change_id`, `kind`, `portrait_id`, `item_id`. F-58 keeps no record of a manifest the
    validator refused, but never passes its entry, so a refused package stays listed here until
    it's made;
  - `board` (TRI-05, AC-07): None, or the newest `trial_runs` row (by `started`, any kind):
    `{"trial_run_id", "kind", "started", "ended", "board_json", "result_json"}`, the last two the
    absolute paths (strings) of `<archive_root>/trial/<trial_run_id>/board.json` and
    `result.json` when the file exists, else None.

`src/portraits/cli/schemas/status.schema.json` (draft 2020-12) describes that dict and requires
every key above (nested ones too). It reads nothing but the database, settings, paths and the
files named above: no request through any port, no socket, no write.

The fixture database is built by `tests/fixtures/f59/f59_helpers.py`; the run going is F-25's
real run over its own world (`tests/fixtures/f25/`, read-only).
"""

from __future__ import annotations

import json
import socket
import sqlite3
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _helpers():
    import importlib.util
    import sys

    name = "f59_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "f59" / "f59_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()

TOP = ("running", "last_run", "cloud", "spend", "worker_card", "packages", "versions",
       "waiting")
WAITING = ("teachers_to_identify", "held_originals", "row_problems", "stuck_jobs", "outbox",
           "refused_requests", "failed_portraits", "packages_not_made", "board")


def _status(ctx) -> dict:
    from portraits.control import status

    answer = status(ctx)
    assert isinstance(answer, dict)
    assert json.loads(json.dumps(answer)) == answer, "the answer is JSON-ready"
    return answer


@pytest.fixture
def fixture_world(tmp_path, monkeypatch):
    f = h.folders(tmp_path)
    expected = h.make_fixture_db(f)
    conn = h.open_reader(f)
    ctx = h.status_ctx(tmp_path, monkeypatch, f, conn, cloud=True)
    yield f, expected, ctx
    conn.close()


def _ids(items, key):
    return {i[key] for i in items}


# --- Check 1, main example: every field on a fixture database ---------------------------------


def test_f59_control_status_on_a_fixture_database_answers_every_field_and_validates_against_status_schema(  # noqa: E501
    fixture_world,
):
    from portraits import __version__
    from portraits.config import RECIPE_VERSION

    f, x, ctx = fixture_world

    s = _status(ctx)

    assert set(TOP) <= set(s)
    assert h.errors("status.schema.json", s) == []

    # nothing running: run 3 was left without an end by a killed process; the lock is free
    assert s["running"] is None

    last = s["last_run"]
    assert last["run_id"] == 2
    assert last["started"] == h.at("2026-12-12T01:00")
    assert last["ended"] == h.at("2026-12-12T01:50")
    assert last["stopped_by"] == "time_budget"
    assert last["summary"] == {"teachers_done": 1, "portraits": 2, "set_aside": 1, "skipped": 1,
                               "packages": 1, "errors": 1, "spend_usd": pytest.approx(1.25)}

    assert s["cloud"]["enabled"] is True

    spend = s["spend"]
    assert spend["tonight"]["usd"] == pytest.approx(1.25)
    assert spend["tonight"]["cap_usd"] == pytest.approx(ctx.settings.value("budgets.night"))
    assert spend["month"]["usd"] == pytest.approx(3.75)
    assert spend["month"]["cap_usd"] == pytest.approx(ctx.settings.value("budgets.month"))
    assert spend["first_pass"]["usd"] == pytest.approx(3.50)
    assert spend["first_pass"]["cap_usd"] == pytest.approx(
        ctx.settings.value("budgets.first_pass"))
    assert spend["first_pass"]["state"] == "done"

    assert s["worker_card"]["tonight_minutes"] == pytest.approx(15.0)
    assert s["worker_card"]["budget_minutes"] == pytest.approx(
        ctx.settings.value("worker_card.max_minutes_per_night"))

    assert s["packages"] == {"made": 2, "answers": 1, "not_shipped": 2}
    assert s["versions"] == {"recipe": RECIPE_VERSION, "code": __version__}

    w = s["waiting"]
    assert set(WAITING) <= set(w)

    who = {t["teacher_id"]: t for t in w["teachers_to_identify"]}
    assert set(who) == h.TO_IDENTIFY
    assert who["bea-unknown"]["suggestion"] is None
    assert who["cy-suggested"]["suggestion"]["wikidata_qid"] == "Q9900005903"
    assert who["cy-suggested"]["name"] == "Cy Suggested"

    assert [(c["candidate_id"], c["teacher_id"], c["source"], c["licence"])
            for c in w["held_originals"]] == [
        ("commons:f59-held-1", "ada-identified", "commons", "CC BY-SA 1.0")]

    assert w["row_problems"] == h.ROW_PROBLEMS_NEW  # the last run's, never an older run's

    stuck = {j["job_id"]: j for j in w["stuck_jobs"]}
    # dot-years' failed job was resolved by a newer done job (Neon 5.14, ruling 2026-12-12)
    assert set(stuck) == {x.stale_job}
    assert stuck[x.stale_job]["status"] == "running"
    assert stuck[x.stale_job]["kind"] == "teacher"

    assert {(o["item_id"], o["kind"], o["status"]) for o in w["outbox"]} == {
        (x.item(1), "set_main", "conflict"),
        (x.item(2), "turn_down", "invalid"),
        (x.item(6), "try_again", "conflict"),
    }
    assert [(r["item_id"], r["kind"], r["refused_reason"]) for r in w["refused_requests"]] == [
        (x.item(5), "try_link", "bad_link")]

    assert [(p["portrait_id"], p["teacher_id"]) for p in w["failed_portraits"]] == [
        ("ada-identified-3", "ada-identified")]
    assert "ada-identified-4" not in json.dumps(s), "a `making` row is never shown"

    assert [(p["change_id"], p["kind"], p["portrait_id"]) for p in w["packages_not_made"]] == [
        (x.pending_change, "published", "ada-identified-2")]

    board = w["board"]
    assert board["trial_run_id"] == x.board_run and board["kind"] == "trial"
    assert board["started"] == h.at("2026-12-11T02:00")
    assert Path(board["board_json"]) == x.board_json
    assert Path(board["result_json"]) == x.result_json


def test_f59_the_status_schema_requires_every_field_the_app_counts_on(fixture_world):
    _, _, ctx = fixture_world
    s = _status(ctx)

    h.assert_schema_requires("status.schema.json", s, [
        *TOP,
        ("last_run", "run_id"), ("last_run", "started"), ("last_run", "ended"),
        ("last_run", "stopped_by"), ("last_run", "summary"),
        ("cloud", "enabled"),
        ("spend", "tonight"), ("spend", "month"), ("spend", "first_pass"),
        ("spend", "tonight", "usd"), ("spend", "tonight", "cap_usd"),
        ("spend", "first_pass", "state"),
        ("worker_card", "tonight_minutes"), ("worker_card", "budget_minutes"),
        ("packages", "made"), ("packages", "answers"), ("packages", "not_shipped"),
        ("versions", "recipe"), ("versions", "code"),
        *(("waiting", k) for k in WAITING),
        ("waiting", "board", "board_json"), ("waiting", "board", "trial_run_id"),
    ])
    for key in TOP:
        broken = dict(s, **{key: "f59-not-a-valid-value"})
        assert h.errors("status.schema.json", broken), f"the schema accepts a string {key}"


# --- Check 1, second half: the empty state --------------------------------------------------


def test_f59_with_nothing_running_and_no_runs_yet_status_answers_an_empty_state(
    tmp_path, monkeypatch
):
    from portraits.db.store import open_test_db

    f = h.folders(tmp_path)
    f.db.parent.mkdir(parents=True)
    open_test_db(f.db).close()
    conn = h.open_reader(f)
    ctx = h.status_ctx(tmp_path, monkeypatch, f, conn, cloud=False)
    work_before, archive_before = h.file_tree(f.work), h.file_tree(f.archive)
    try:
        s = _status(ctx)
    finally:
        conn.close()

    assert h.errors("status.schema.json", s) == []
    assert s["running"] is None
    assert s["last_run"] is None
    assert s["cloud"]["enabled"] is False
    for cap in ("tonight", "month", "first_pass"):
        assert s["spend"][cap]["usd"] == 0
    assert s["spend"]["first_pass"]["state"] == "not_started"
    assert s["worker_card"]["tonight_minutes"] == 0
    assert s["packages"] == {"made": 0, "answers": 0, "not_shipped": 0}
    for key in WAITING:
        if key == "board":
            assert s["waiting"]["board"] is None
        else:
            assert s["waiting"][key] == [], key
    # no lock file, folder or anything else was made to answer
    assert h.file_tree(f.work) == work_before and h.folder_names(f.work) == []
    assert h.file_tree(f.archive) == archive_before


# --- Check 1: running (the run, the teacher in progress, since when, the marker) -------------


def test_f59_while_a_run_goes_status_names_the_run_the_teacher_since_when_and_the_marker(
    tmp_path, monkeypatch, capsys
):
    from portraits.context import make_test_ctx
    from portraits.db.store import open_db

    f25 = h.load("f25_helpers", FIXTURES / "f25" / "f25_helpers.py")
    world = f25.make_world(tmp_path, monkeypatch)
    f25.add_teachers(world.ctx.db)
    reader = open_db(world.db_path)
    app_ctx = make_test_ctx(db=reader, settings=world.ctx.settings, paths=world.ctx.paths,
                            env=world.ctx.env, clock=world.clock,
                            store=h.ReadOnlyStore(world.archive))
    seen: dict = {}

    def look(ctx, teacher_id):
        row = world.ctx.db.execute(
            "SELECT run_id, started FROM runs WHERE kind = 'run' AND ended IS NULL"
            " ORDER BY run_id DESC").fetchone()
        seen["run"] = (row["run_id"], row["started"])
        seen["marker"] = (world.busy / "portraits").exists()
        seen["status"] = _status(app_ctx)

    f25.install_teacher(monkeypatch, f25.FakeTeacher({f25.ALICE: [look]}))
    try:
        code, answer = f25.run_cli(world, capsys, "--teachers", f25.ALICE)
        after = _status(app_ctx)
    finally:
        reader.close()

    assert code == 0, answer
    during = seen["status"]
    assert h.errors("status.schema.json", during) == []
    running = during["running"]
    assert running is not None, "a run holding its lock is going"
    assert running["run_id"] == seen["run"][0]
    assert running["since"] == seen["run"][1]
    assert running["teacher_id"] == f25.ALICE
    assert running["marker"] is seen["marker"]
    h.assert_schema_requires("status.schema.json", during, [
        ("running", "run_id"), ("running", "since"), ("running", "teacher_id"),
        ("running", "step"), ("running", "marker"),
    ])

    assert after["running"] is None
    assert after["last_run"]["run_id"] == answer["result"]["run_id"] == seen["run"][0]


# --- Check 2: no network call, nothing written, while a run holds the database ----------------

_WRITES = {
    getattr(sqlite3, name) for name in (
        "SQLITE_INSERT", "SQLITE_UPDATE", "SQLITE_DELETE", "SQLITE_CREATE_TABLE",
        "SQLITE_CREATE_INDEX", "SQLITE_CREATE_VIEW", "SQLITE_CREATE_TRIGGER", "SQLITE_DROP_TABLE",
        "SQLITE_DROP_INDEX", "SQLITE_DROP_VIEW", "SQLITE_DROP_TRIGGER", "SQLITE_ALTER_TABLE",
    )
}


def test_f59_status_makes_no_network_call_and_writes_nothing_while_a_run_holds_the_database(
    tmp_path, monkeypatch
):
    f = h.folders(tmp_path)
    h.make_fixture_db(f)

    sockets: list[str] = []

    def refuse(name, real):
        def call(*args, **kwargs):
            sockets.append(name)
            return real(*args, **kwargs)
        return call

    for name in ("connect", "connect_ex", "sendto", "bind"):
        monkeypatch.setattr(socket.socket, name, refuse(name, getattr(socket.socket, name)))
    for name in ("create_connection", "getaddrinfo", "gethostbyname"):
        monkeypatch.setattr(socket, name, refuse(name, getattr(socket, name)))

    conn = h.open_reader(f)
    conn.execute("PRAGMA busy_timeout = 200")  # a write would fail fast, not wait
    denied: list = []

    def authorizer(action, arg1, arg2, db_name, source):
        if action in _WRITES and db_name == "main":
            denied.append((action, arg1))
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    conn.set_authorizer(authorizer)
    http, models = h.Spy("http"), h.Spy("models")
    store = h.ReadOnlyStore(f.archive)
    ctx = h.status_ctx(tmp_path, monkeypatch, f, conn, cloud=True, http=http, models=models,
                       store=store)
    before = h.snapshot(conn)
    files_before = h.file_tree(tmp_path)
    folders_before = h.folder_names(tmp_path)
    changes_before = conn.total_changes

    # a run holds the database: an open write transaction on its own connection (WAL)
    writer = h.open_reader(f)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("INSERT INTO app_settings (key, value) VALUES ('f59_run_writing', 'yes')")
    try:
        s = _status(ctx)
    finally:
        writer.rollback()
        writer.close()

    assert h.errors("status.schema.json", s) == []
    assert s["last_run"]["run_id"] == 2, "it answered from the records"
    assert sockets == [], "status opened a socket or looked up a name"
    assert http.calls == [] and models.calls == []
    assert store.writes == []
    assert denied == [], "status tried to write to the database"
    assert conn.total_changes == changes_before
    assert h.file_tree(tmp_path) == files_before
    assert h.folder_names(tmp_path) == folders_before
    conn.set_authorizer(None)
    assert h.snapshot(conn) == before
    conn.close()


# --- Check 3: no secret -----------------------------------------------------------------------


def test_f59_no_secret_and_no_fake_secret_appears_in_the_status_answer(fixture_world):
    _, x, ctx = fixture_world
    secrets = h.fake_secrets()
    assert all(ctx.env.has(name) for name in secrets), "every secret is present for this test"

    s = _status(ctx)
    text = json.dumps(s)

    for name, value in secrets.items():
        assert value not in text, f"the status answer holds {name}'s value"
    # the job whose error quoted a key was resolved by a newer done job, so it isn't shown
    # (Neon 5.14, ruling 2026-12-12)
    assert x.failed_job not in {j["job_id"] for j in s["waiting"]["stuck_jobs"]}
