"""Helpers for F-59's acceptance tests: the fixture database, the status context, read-only and
spying ports, the command schemas, and loading other cards' fixture helpers by file path.

Every name these helpers take from other cards is here, so a ruling that renames one changes one
place: F-04's `open_test_db`, `open_db`, `utc_iso`, `make_test_ctx`, `FakeClock` and the tables of
`0001_init.sql` (with F-17's `worker_time`, F-31's `teachers.notes`, F-32's two candidate columns
and F-58's package columns); F-51's `load_settings(overrides=...)`, `Env.for_tests`, `Paths`; F-37's
`ArchiveStore`.

The fixture database is made by hand here, row by row, as the cards that own each table write
them (their locked tests fix the forms: F-25's run report, F-31's teachers, F-32's held
originals, F-45's decisions and requests, F-58's packages and `deliver_cursor`, F-28's trial runs).
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parent
REPO = HERE.parents[2]

# 04:00 UTC on 2026-12-12: three hours into the night that starts at `schedule.hour` (1) UTC.
NOW = datetime(2026, 12, 12, 4, 0, 0, tzinfo=UTC)

COMMANDS = ("sync", "survey", "run", "trial", "deliver", "poll", "status", "doctor")


def iso(when: datetime) -> str:
    """F-04's fixed-width UTC text (`...SS.ffffffZ`)."""
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def at(text: str) -> str:
    """`"2026-12-12T01:30"` as F-04's stored time text."""
    return iso(datetime.fromisoformat(text).replace(tzinfo=UTC))


def load(name: str, path: Path):
    """Load a fixture helper module by file path, once per process."""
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


# --- fake secrets (built at run time, never written whole in a file) ------------------------


def fake_secret(name: str) -> str:
    return "-".join(["f59", "fake", name.lower().replace("_", ""), "value", "4h7p"])


SECRET_NAMES = ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY")


def fake_secrets() -> dict[str, str]:
    return {name: fake_secret(name) for name in SECRET_NAMES}


def write_env_file(tmp_path: Path, monkeypatch, values: dict[str, str]) -> Path:
    """A secrets file (0600) holding `values`, named by PORTRAITS_ENV_FILE for this test."""
    env_file = tmp_path / "secrets.env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    os.chmod(env_file, 0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    return env_file


# --- ports ----------------------------------------------------------------------------------


class Spy:
    """A port that records every call made through it and fails it."""

    def __init__(self, what: str) -> None:
        self.what = what
        self.calls: list[str] = []

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)

        def call(*args, **kwargs):
            self.calls.append(name)
            raise AssertionError(f"status called {self.what}.{name}")

        return call


class ReadOnlyStore:
    """F-37's store for reading only: `root`, `path`, `exists` and `get` work; `put` and
    `check` (which writes) are recorded and refused."""

    def __init__(self, root: Path) -> None:
        from portraits.files import ArchiveStore

        self._inner = ArchiveStore(root)
        self.writes: list[str] = []

    @property
    def root(self) -> Path:
        return self._inner.root

    def path(self, rel_path: str) -> Path:
        return self._inner.path(rel_path)

    def exists(self, rel_path: str) -> bool:
        return self._inner.exists(rel_path)

    def get(self, rel_path: str) -> bytes:
        return self._inner.get(rel_path)

    def put(self, rel_path: str, data: bytes):
        self.writes.append(rel_path)
        raise AssertionError(f"status wrote {rel_path}")

    def check(self):
        self.writes.append("check")
        raise AssertionError("status called store.check(), which writes")


# --- the folders and the context ------------------------------------------------------------


def folders(tmp_path: Path) -> SimpleNamespace:
    """The test's own archive root, work folder, marker folder and database path."""
    archive = tmp_path / "archive"
    work = tmp_path / "work"
    busy = tmp_path / "run" / "busy.d"
    for folder in (archive, work, busy):
        folder.mkdir(parents=True, exist_ok=True)
    return SimpleNamespace(archive=archive, work=work, busy=busy,
                           call_on=tmp_path / "run" / "call-on",
                           db=tmp_path / "db" / "portraits.db")


def settings_for(f: SimpleNamespace, *, cloud: bool = False, overrides: dict | None = None):
    from portraits.config import load_settings

    ov = {
        "paths.busy_dir": str(f.busy),
        "paths.call_marker": str(f.call_on),
        "paths.db": str(f.db),
        "paths.archive_root": str(f.archive),
        "paths.work_dir": str(f.work),
        "models.cloud.enabled": cloud,
    }
    ov.update(overrides or {})
    return load_settings(overrides=ov)


def status_ctx(tmp_path: Path, monkeypatch, f: SimpleNamespace, conn, *, cloud: bool = False,
               secrets: bool = True, store=None, http=None, models=None, clock=None):
    """F-04's context for `control.status`: the given connection, the test's paths, the fake
    clock at `NOW`, every secret present (fake values) when `secrets`, and ports that refuse
    and record any call (`ctx.http`, `ctx.models`), with a read-only store."""
    from portraits.config import Env, Paths
    from portraits.context import FakeClock, make_test_ctx

    values = dict(fake_secrets()) if secrets else {}
    if cloud and "OPENROUTER_API_KEY" not in values:
        values["OPENROUTER_API_KEY"] = fake_secret("OPENROUTER_API_KEY")
    write_env_file(tmp_path, monkeypatch, values)
    settings = settings_for(f, cloud=cloud)
    return make_test_ctx(
        db=conn,
        settings=settings,
        env=Env.for_tests(**values),
        paths=Paths(db=f.db, archive_root=f.archive, work_dir=f.work),
        clock=clock or FakeClock(NOW),
        http=http if http is not None else Spy("http"),
        models=models if models is not None else Spy("models"),
        store=store if store is not None else ReadOnlyStore(f.archive),
    )


# --- the fixture database -------------------------------------------------------------------

TEACHERS = [
    # teacher_id, name, born, died, qid, lcnaf, ids_from, dates_from, suggestion, on_list
    ("ada-identified", "Ada Identified", 1850, 1920, "Q9900005901", None, "list", "list", None, 1),
    ("bea-unknown", "Bea Unknown", None, None, None, None, "none", "none", None, 1),
    ("cy-suggested", "Cy Suggested", 1861, None, None, None, "none", "list",
     {"name": "Cy Suggested", "aliases": [], "dates": "1861-1933",
      "wikidata_qid": "Q9900005903", "lcnaf_id": None,
      "evidence": ["one Wikidata match; no LoC name record links to it"],
      "skipped": False, "to_add": []}, 1),
    ("dot-years", "Dot Years", 1870, 1940, None, None, "none", "list", None, 1),
    ("eve-gone", "Eve Gone", None, None, None, None, "none", "none", None, 0),
]
TO_IDENTIFY = {"bea-unknown", "cy-suggested"}

ROW_PROBLEMS_OLD = [{"row": 9, "name": "Old Row", "reason": "missing_name"}]
ROW_PROBLEMS_NEW = [{"row": 7, "name": "Bad Row", "reason": "unreadable_date"}]


def _report(run_id: int, started: str, ended: str, stopped_by, **fields) -> dict:
    """F-25's run report (OUT-06's fields, as `test_f25_queue.py`'s docstring fixes them)."""
    report = {
        "run_id": run_id, "started": started, "ended": ended,
        "teachers_done": [], "portraits": [],
        "spend_usd": {"total": 0.0, "per_teacher": {}}, "worker_seconds": 0.0,
        "set_aside": [], "skipped": [], "outbox_applied": [], "requests_refused": [],
        "packages": [], "row_problems": [], "suggestions": [], "errors": [],
        "stopped_by": stopped_by,
    }
    report.update(fields)
    return report


def _insert(conn, table: str, **values: Any) -> int:
    names = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    cur = conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(values.values()))
    return cur.lastrowid


def fill_fixture_db(conn, f: SimpleNamespace) -> SimpleNamespace:
    """Every kind of record `status` reads, with what it should and shouldn't show. Returns
    the expected values. Files: the trial board's and results under `f.archive`."""
    for (tid, name, born, died, qid, lcnaf, ids_from, dates_from, suggestion,
         on_list) in TEACHERS:
        _insert(conn, "teachers", teacher_id=tid, name=name, aliases="[]", born=born, died=died,
                wikidata_qid=qid, lcnaf_id=lcnaf, ids_from=ids_from, dates_from=dates_from,
                key_works="[]",
                suggestion=json.dumps(suggestion) if suggestion is not None else None,
                list_row=json.dumps({"row": 2, "commit": "5" * 40}), on_list=on_list,
                first_seen=at("2026-12-01T01:00"), last_seen=at("2026-12-12T01:05"))

    # runs: an older finished run, the last finished run, a run a killed process left without
    # an end, and a newer survey (never the "last run")
    r1 = _report(1, at("2026-12-11T01:00"), at("2026-12-11T01:40"), None,
                 row_problems=ROW_PROBLEMS_OLD)
    r2 = _report(
        2, at("2026-12-12T01:00"), at("2026-12-12T01:50"), "time_budget",
        teachers_done=["ada-identified"],
        portraits=["ada-identified-1", "ada-identified-2"],
        spend_usd={"total": 1.25, "per_teacher": {"ada-identified": 1.25}},
        worker_seconds=900.0,
        set_aside=[{"teacher_id": "ada-identified", "photograph_id": "ada-identified-ph1",
                    "reason": "the draft failed its check twice"}],
        skipped=[{"teacher_id": "bea-unknown", "reason": "no Wikidata id, LoC id or years"}],
        packages=["ada-identified-1-v1"],
        row_problems=ROW_PROBLEMS_NEW,
        errors=["the library did not answer the poll"],
    )
    for run_id, report in ((1, r1), (2, r2)):
        _insert(conn, "runs", run_id=run_id, kind="run", started_by="nightly",
                started=report["started"], ended=report["ended"], counts="{}",
                errors=json.dumps(report["errors"]), stopped_by=report["stopped_by"],
                report=json.dumps(report))
    _insert(conn, "runs", run_id=3, kind="run", started_by="app",
            started=at("2026-12-12T02:00"), ended=None, counts=None, errors=None,
            stopped_by=None, report=None)
    _insert(conn, "runs", run_id=4, kind="survey", started_by="app",
            started=at("2026-12-12T03:00"), ended=at("2026-12-12T03:10"), counts="{}",
            errors=None, stopped_by=None,
            report=json.dumps({"run_id": 4, "sources": [], "teachers": [], "counts": {},
                               "by_source": {}, "no_candidate": [], "pairs": {}}))

    # jobs: a failed one (its error quoting the portraits key, as a careless log line might),
    # one left running by the killed run (heard from 110 minutes before NOW), a queued one, a
    # done one
    secret = fake_secret("LIBRARY_PORTRAITS_KEY")
    failed = _insert(conn, "jobs", kind="teacher", params=json.dumps({"teacher_id": "dot-years"}),
                     priority=0, status="failed", worker="w1", step="draft",
                     heartbeat_at=at("2026-12-11T01:30"),
                     error=f"the poll was refused: Authorization: Bearer {secret} (401)",
                     created=at("2026-12-11T01:00"))
    stale = _insert(conn, "jobs", kind="teacher",
                    params=json.dumps({"teacher_id": "ada-identified"}), priority=0,
                    status="running", worker="w3", step="precheck",
                    heartbeat_at=at("2026-12-12T02:10"), error=None,
                    created=at("2026-12-12T02:00"))
    _insert(conn, "jobs", kind="teacher", params=json.dumps({"teacher_id": "cy-suggested"}),
            priority=0, status="queued", created=at("2026-12-12T02:00"))
    _insert(conn, "jobs", kind="teacher", params=json.dumps({"teacher_id": "dot-years"}),
            priority=0, status="done", worker="w2", heartbeat_at=at("2026-12-12T01:20"),
            created=at("2026-12-12T01:00"))

    # held and allowed originals (F-32's rights log)
    for cid, verdict, licence, tier in (
        ("commons:f59-held-1", "held", "CC BY-SA 1.0", None),
        ("commons:f59-ok-1", "tier1", "Public domain", 1),
        ("loc:f59-refused-1", "refused", "CC BY-NC 2.0", None),
    ):
        source = cid.split(":", 1)[0]
        _insert(conn, "candidates", candidate_id=cid, teacher_id="ada-identified",
                source=source, source_id=cid.split(":", 1)[1],
                item_url=f"https://example.invalid/{cid}", licence=licence, licence_tier=tier,
                verdict=verdict, verdict_reason=f"{licence}: {verdict}",
                first_seen=at("2026-12-10T01:00"), last_checked=at("2026-12-12T01:10"))

    # portraits: two waiting, one failed (OUT-04), one `making` row a stop left (ignored)
    for pid, status in (("ada-identified-1", "waiting"), ("ada-identified-2", "waiting"),
                        ("ada-identified-3", "failed"), ("ada-identified-4", "making")):
        _insert(conn, "portraits", portrait_id=pid, teacher_id="ada-identified", status=status,
                created=at("2026-12-12T01:30"), updated=at("2026-12-12T01:30"))

    # the library's items (F-45): a conflict, an invalid item, an applied decision; requests
    # done, refused and in conflict
    def item(n: int) -> str:
        return f"lib-f59-{n:06d}"

    for n, kind, status in ((1, "set_main", "conflict"), (2, "turn_down", "invalid"),
                            (3, "approve", "applied")):
        _insert(conn, "library_decisions", decision_id=item(n), portrait_id="ada-identified-1",
                teacher_id="ada-identified", kind=kind, decided_by="admin",
                payload=json.dumps({"failing_field": "reason"}) if status == "invalid" else None,
                status=status, at=at("2026-12-12T00:30"), received_at=at("2026-12-12T01:01"))
    for n, kind, status, reason in ((4, "try_again", "done", None),
                                    (5, "try_link", "refused", "bad_link"),
                                    (6, "try_again", "conflict", None)):
        _insert(conn, "requests", request_id=item(n), teacher_id="ada-identified",
                portrait_id="ada-identified-1", kind=kind, status=status,
                refused_reason=reason,
                result_portrait_id="ada-identified-2" if status == "done" else None,
                received_at=at("2026-12-12T01:01"), updated=at("2026-12-12T01:20"))

    # changes and packages (F-58): the first two entries delivered, the third not yet
    c1 = _insert(conn, "changes", kind="published", teacher_id="ada-identified",
                 portrait_id="ada-identified-1", at=at("2026-12-12T01:30"))
    c2 = _insert(conn, "changes", kind="answered", teacher_id="ada-identified",
                 item_id=item(5), at=at("2026-12-12T01:31"))
    c3 = _insert(conn, "changes", kind="published", teacher_id="ada-identified",
                 portrait_id="ada-identified-2", at=at("2026-12-12T01:45"))
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('deliver_cursor', ?)",
                 (str(c2),))
    for package, kind, pid, item_id in (
        ("ada-identified-1-v1", "package", "ada-identified-1", None),
        ("ada-identified-0-v1", "package", "ada-identified-0", None),
        (item(5), "answer", None, item(5)),
    ):
        _insert(conn, "packages", package=package, kind=kind, teacher_id="ada-identified",
                portrait_id=pid, item_id=item_id, made=at("2026-12-12T01:52"))

    # spend (RUN-04): what each cap counts, and what none of the three does
    for dollars, budget, when in (
        (1.25, "regular", "2026-12-12T01:30"),   # tonight, this month
        (0.50, "regular", "2026-12-12T00:30"),   # last night's window, this month
        (2.00, "regular", "2026-12-05T02:00"),   # this month
        (4.00, "regular", "2026-11-28T02:00"),   # last month
        (3.50, "first_pass", "2026-11-20T02:00"),  # the first pass, never a month's
        (5.00, "trial", "2026-12-12T02:30"),     # a sub-budget: none of the three
        (0.00, "regular", "2026-12-12T01:35"),   # a local call's line
    ):
        _insert(conn, "spend", run_id=2, teacher_id="ada-identified", step="precheck",
                model="m", route="cloud" if dollars else "local", dollars=dollars,
                budget=budget, estimated=0, at=at(when))

    # worker-card time (RUN-15): tonight's card time only (not cloud, not cpu, not last night)
    for seconds, backend, when in (
        (600.0, "local", "2026-12-12T01:40"),
        (300.0, "comfyui", "2026-12-12T01:45"),
        (900.0, "cpu", "2026-12-12T01:41"),
        (1200.0, "cloud", "2026-12-12T01:42"),
        (1800.0, "local", "2026-12-11T03:00"),
    ):
        _insert(conn, "worker_time", run_id=2, teacher_id="ada-identified", step="draft_check",
                backend=backend, model="m", seconds=seconds, at=at(when))

    conn.execute("UPDATE app_settings SET value = 'done' WHERE key = 'first_pass_state'")

    # the trials (F-28): an older trial, then the newest, a side-by-side, both with their files
    for trial_run_id, kind, started, ended in (
        ("20261210T020000-trial", "trial", "2026-12-10T02:00", "2026-12-10T03:00"),
        ("20261211T020000-trial", "trial", "2026-12-11T02:00", "2026-12-11T02:40"),
    ):
        _insert(conn, "trial_runs", trial_run_id=trial_run_id, kind=kind, label=None,
                started=at(started), ended=at(ended))
    for trial_run_id in ("20261210T020000-trial", "20261211T020000-trial"):
        folder = f.archive / "trial" / trial_run_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "result.json").write_text(json.dumps({"trial_run_id": trial_run_id}),
                                            encoding="utf-8")
        (folder / "board.json").write_text(json.dumps({"trial_run_id": trial_run_id}),
                                           encoding="utf-8")
    conn.commit()

    return SimpleNamespace(
        failed_job=failed, stale_job=stale, pending_change=c3, delivered=(c1, c2),
        item=item, board_run="20261211T020000-trial",
        board_json=f.archive / "trial" / "20261211T020000-trial" / "board.json",
        result_json=f.archive / "trial" / "20261211T020000-trial" / "result.json",
    )


def make_fixture_db(f: SimpleNamespace) -> SimpleNamespace:
    """The fixture database, in a file (WAL), filled and closed."""
    from portraits.db.store import open_test_db

    f.db.parent.mkdir(parents=True, exist_ok=True)
    conn = open_test_db(f.db)
    try:
        expected = fill_fixture_db(conn, f)
    finally:
        conn.close()
    return expected


def open_reader(f: SimpleNamespace):
    """A connection of the app's own, as `portraits status` opens one (F-04's `open_db`)."""
    from portraits.db.store import open_db

    return open_db(f.db)


def snapshot(conn) -> dict[str, list[tuple]]:
    """Every table's rows."""
    names = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()]
    return {
        n: sorted((tuple(r) for r in conn.execute(f"SELECT * FROM {n}").fetchall()), key=repr)
        for n in sorted(names)
    }


def file_tree(root: Path) -> dict[str, bytes]:
    """Every file under `root` with its bytes, SQLite's `-wal` and `-shm` files aside (a
    reader may touch the shared-memory index; that isn't a write of the tool's)."""
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.name.endswith(("-wal", "-shm")):
            out[str(p.relative_to(root))] = p.read_bytes()
    return out


def folder_names(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_dir())


# --- the schemas ----------------------------------------------------------------------------


def schemas_dir() -> Path:
    """`src/portraits/cli/schemas/`, as the installed package holds it."""
    import portraits.cli

    return Path(portraits.cli.__file__).resolve().parent / "schemas"


def load_schema(name: str) -> dict:
    return json.loads((schemas_dir() / name).read_text(encoding="utf-8"))


def errors(schema_name: str, instance: Any) -> list[str]:
    """Every validation error of `instance` against the named schema (draft 2020-12)."""
    import jsonschema

    schema = load_schema(schema_name)
    validator = jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message}"
            for e in validator.iter_errors(instance)]


def check_answer(answer: dict, command: str) -> None:
    """A command's `--json` answer: the envelope against `answer.schema.json`, and an ok
    answer's `result` against `<command>.schema.json`."""
    assert errors("answer.schema.json", answer) == [], answer
    if answer.get("ok"):
        found = errors(f"{command}.schema.json", answer["result"])
        assert found == [], (found, answer["result"])


def without(doc: dict, path: tuple[str, ...]) -> dict:
    """A deep copy of `doc` with the key at `path` removed."""
    copy = json.loads(json.dumps(doc))
    node = copy
    for key in path[:-1]:
        node = node[key]
    del node[path[-1]]
    return copy


def assert_schema_requires(schema_name: str, doc: dict, paths) -> None:
    """`doc` validates, and loses validity when any one of `paths` is removed: the schema
    really requires each field, so the app can count on it."""
    assert errors(schema_name, doc) == [], errors(schema_name, doc)
    for path in paths:
        if isinstance(path, str):
            path = (path,)
        assert errors(schema_name, without(doc, path)), (
            f"{schema_name} accepts an answer without {'/'.join(path)}")
