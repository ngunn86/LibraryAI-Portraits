"""Review batch D1, regression tests for Neon 5.1: no live context; every command answered
`not_built` outside the tests.

Every test here runs `main(argv)` WITHOUT a `ctx_factory` (or calls `open_ctx` itself), with the
install described only by `PORTRAITS_*` environment variables and files in the test's folder
(`tests/fixtures/d1/d1_helpers.py`, `make_live_install`), as the workstation runs the tool.

Shapes fixed here (the triage's accepted fix names `open_ctx()` in `context.py`; the rest is the
plainest form, chosen by the test author):

`src/portraits/context.py`
- `open_ctx(*, read_only: bool = False) -> Ctx`: the real context, from the environment alone:
  `load_settings()`, the secrets file (`$PORTRAITS_ENV_FILE`, else `paths.env_file`), `paths()`,
  `SystemClock()`, the `portraits` logger (`logging.getLogger("portraits")`), F-06's
  `HttpClient` in live mode, F-17's `ModelClient`, F-37's `ArchiveStore` on the archive root, and
  the SQLite connection on `ctx.paths.db`.
  - `read_only=False` (the writing commands): the database is opened with F-04's `open_db`
    (made when missing, WAL) and migrated (`migrate`).
  - `read_only=True` (`status` and `doctor`): the database is opened strictly read-only (a write
    on `ctx.db` raises `sqlite3.OperationalError`), no migration is applied, and no file or
    folder is made. For `doctor`, a missing database, folder or secrets file, and a secrets file
    that's unreadable, too open (644), malformed or not UTF-8, don't stop the context: `doctor`
    reports them as failed checks (`database`, `path.*`, `secrets_file`).
- `Ctx.close()`: closes what `open_ctx` opened (the database connection, the HTTP client); safe
  to call twice.

`src/portraits/cli/__main__.py`
- `main()` with no `ctx_factory` uses the live context: read-only for `status` and `doctor`,
  writable for every other command; and closes it once the command has answered, whether it
  succeeded, failed or raised. (A context from a caller's own `ctx_factory` stays the caller's:
  the locked tests reuse theirs after `main()` returns.)
- Neither command answers `not_built` any more: they succeed, or fail on a real check.

"Create nothing" is checked with F-22's `files_snapshot` over the whole test folder, which leaves
out SQLite's own `-wal`/`-shm` files: a read-only reader of a WAL database makes them by design
(SQLite), and they hold no data of the tool's. The database file itself is in the snapshot, and
its contents are compared with `db_dump`.

The machine's CPU count is set to 16 where a test needs a fully healthy `doctor` (the committed
`restore.cpu_threads` is 4, which a local settings file may not change; this workspace has 2).
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import sqlite3
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "d1" / "d1_helpers.py"


def _load():
    if "d1_helpers" in sys.modules:
        return sys.modules["d1_helpers"]
    spec = importlib.util.spec_from_file_location("d1_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["d1_helpers"] = module
    spec.loader.exec_module(module)
    return module


D = _load()
H = D.F22

pytestmark = pytest.mark.loopback

LAST_MIGRATION = "0102_f28_side_by_side.sql"


@pytest.fixture()
def live(tmp_path, monkeypatch):
    inst = D.make_live_install(tmp_path, monkeypatch)
    yield inst
    inst.close()


@pytest.fixture()
def many_cpus(monkeypatch):
    import os

    monkeypatch.setattr(os, "cpu_count", lambda: 16)


def _not_not_built(answer) -> None:
    out = answer.json
    if not out["ok"]:
        assert out["error"]["code"] != "not_built", answer.out
        assert "not built" not in out["error"]["message"], answer.out


def _drop_migration_row(db_path: Path, name: str) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("DELETE FROM schema_migrations WHERE name = ?", (name,))
        conn.commit()
    finally:
        conn.close()


# --- status and doctor answer from the live context -------------------------------------------


def test_d1_status_json_answers_without_a_ctx_factory(live, capsys):
    """Neon 5.1: `portraits status --json` works from the environment alone (never not_built)."""
    answer = D.run_main(capsys, ["status", "--json"])
    _not_not_built(answer)
    assert answer.code == 0, answer.out + answer.err
    out = answer.json
    assert out["ok"] is True and out["command"] == "status"
    assert out["result"]["last_run"]["run_id"] == H.LAST_RUN_ID
    assert H.TO_IDENTIFY in answer.out
    H.validate_answer("status", out)


def test_d1_doctor_json_passes_on_a_healthy_install_without_a_ctx_factory(live, capsys,
                                                                            many_cpus):
    """Neon 5.1: `portraits doctor --json` builds its own context and every local check passes."""
    answer = D.run_main(capsys, ["doctor", "--json"])
    _not_not_built(answer)
    out = answer.json
    failed = [c for c in (out.get("result") or {}).get("checks", []) if not c["ok"]]
    assert answer.code == 0, json.dumps(failed or out, indent=1)
    assert out["ok"] is True and out["command"] == "doctor"
    assert [c["name"] for c in out["result"]["checks"]] == list(H.LOCAL_CHECKS)
    assert ("GET", "/v1/models") in live.llama.seen, "the local model server wasn't asked"
    H.validate_answer("doctor", out)


def test_d1_doctor_fails_on_real_checks_not_on_not_built(tmp_path, monkeypatch, capsys):
    """Neon 5.1: with no model server running, `doctor` fails on that check, with its report."""
    D.make_live_install(tmp_path, monkeypatch, servers=False)
    answer = D.run_main(capsys, ["doctor", "--json"])
    _not_not_built(answer)
    assert answer.code == 1
    out = answer.json
    assert out["ok"] is False and out["error"]["code"] == "failed", answer.out
    names = {c["name"]: c["ok"] for c in out["result"]["checks"]}
    assert names["local_model_server"] is False
    assert names["database"] is True, answer.out
    assert names["settings"] is True, answer.out


# --- status and doctor: read-only, no migration, nothing made ----------------------------------


@pytest.mark.parametrize("command", ["status", "doctor"])
def test_d1_status_and_doctor_open_the_database_read_only(live, capsys, monkeypatch, many_cpus,
                                                          command):
    """Neon 5.1 (RUN-12, RUN-14): the command's `ctx.db` refuses a write."""
    module_name = f"portraits.cli.commands.{command}"
    module = importlib.import_module(module_name)
    attr = "status" if command == "status" else "run_doctor"
    real = getattr(module, attr)
    probed: list[str] = []

    def probe(ctx, *args, **kwargs):
        with pytest.raises(sqlite3.OperationalError, match="(?i)read.?only"):
            ctx.db.execute("CREATE TABLE d1_probe (x INTEGER)")
        probed.append(command)
        return real(ctx, *args, **kwargs)

    monkeypatch.setattr(module, attr, probe)
    answer = D.run_main(capsys, [command, "--json"])
    _not_not_built(answer)
    assert probed == [command], answer.out
    assert answer.code == 0, answer.out
    conn = sqlite3.connect(f"file:{live.db_path}?mode=ro", uri=True)
    try:
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'd1_probe'").fetchone() is None
    finally:
        conn.close()


@pytest.mark.parametrize("command", ["status", "doctor"])
def test_d1_status_and_doctor_apply_no_migration_and_create_nothing(live, capsys, many_cpus,
                                                                    command):
    """Neon 5.1: a database missing a migration stays so; no file, folder or row is made."""
    _drop_migration_row(live.db_path, LAST_MIGRATION)
    dump = H.db_dump(live.db_path)
    files = H.files_snapshot(live.tmp)

    answer = D.run_main(capsys, [command, "--json"])
    _not_not_built(answer)
    if command == "status":
        assert answer.code == 0, answer.out
    else:
        assert answer.code == 1
        out = answer.json
        assert out["error"]["code"] == "failed", answer.out
        assert out["result"]["failed"] == ["database"], answer.out
        assert LAST_MIGRATION in answer.out

    assert LAST_MIGRATION not in D.applied_migrations(live.db_path), "a migration was applied"
    assert H.db_dump(live.db_path) == dump, f"{command} wrote to the database"
    assert H.files_snapshot(live.tmp) == files, f"{command} made or changed a file or folder"


def _gone_db_file(inst):
    inst.db_path.unlink()
    return ["database"]


def _gone_db_folder(inst):
    inst.db_path.unlink()
    inst.db_path.parent.rmdir()
    return ["path.db_dir", "database"]


def _gone_work(inst):
    (inst.tmp / "work").rmdir()
    return ["path.work_dir"]


def _gone_archive(inst):
    (inst.tmp / "archive").rmdir()
    return ["path.archive_root"]


GONE = {
    "database_file": _gone_db_file,
    "database_folder": _gone_db_folder,
    "work_dir": _gone_work,
    "archive_root": _gone_archive,
}


@pytest.mark.parametrize("problem", sorted(GONE))
def test_d1_doctor_reports_a_missing_database_or_folder_as_a_failed_check_and_makes_none(
        live, capsys, many_cpus, problem):
    """Neon 5.1: a missing database or folder is a failed check, never a crash, never made."""
    expected = GONE[problem](live)
    files = H.files_snapshot(live.tmp)

    answer = D.run_main(capsys, ["doctor", "--json"])
    _not_not_built(answer)
    assert answer.code == 1
    out = answer.json
    assert out["ok"] is False and out["error"]["code"] == "failed", answer.out
    assert out["result"]["failed"] == expected, answer.out
    assert H.files_snapshot(live.tmp) == files, "doctor made a file or folder"
    for suffix in ("", "-wal", "-shm"):
        if problem.startswith("database"):
            assert not Path(str(live.db_path) + suffix).exists(), "doctor made the database"


def _secrets_missing(inst):
    inst.env_file.unlink()


def _secrets_open_to_others(inst):
    inst.env_file.chmod(0o644)


def _secrets_malformed(inst):
    token = inst.secrets["GITHUB_TOKEN"]
    inst.env_file.write_text(f"USER_AGENT_CONTACT={D.CONTACT}\nthis line {token} has no equals\n",
                             encoding="utf-8")
    inst.env_file.chmod(0o600)


def _secrets_not_utf8(inst):
    inst.env_file.write_bytes(b"GITHUB_TOKEN=\xff\xfe\xfa\n")
    inst.env_file.chmod(0o600)


BAD_SECRETS = {
    "missing": _secrets_missing,
    "open_to_others": _secrets_open_to_others,
    "malformed": _secrets_malformed,
    "not_utf8": _secrets_not_utf8,
}


@pytest.mark.parametrize("problem", sorted(BAD_SECRETS))
def test_d1_a_missing_or_unreadable_secrets_file_is_a_failed_doctor_check(live, capsys,
                                                                          many_cpus, problem):
    """Neon 5.1: doctor still runs its checks and names the secrets file; it doesn't stop at
    start-up with a `config` error."""
    BAD_SECRETS[problem](live)
    files = H.files_snapshot(live.tmp)

    answer = D.run_main(capsys, ["doctor", "--json"])
    _not_not_built(answer)
    assert answer.code == 1
    out = answer.json
    assert out["ok"] is False
    assert out["error"]["code"] == "failed", answer.out
    checks = {c["name"]: c for c in out["result"]["checks"]}
    assert checks["secrets_file"]["ok"] is False
    assert str(live.env_file) in checks["secrets_file"]["detail"]
    assert checks["settings"]["ok"] is True, answer.out
    assert checks["database"]["ok"] is True, answer.out
    for value in live.secrets.values():
        assert value not in answer.out + answer.err
    assert H.files_snapshot(live.tmp) == files, "doctor made or changed a file"


# --- a writing command gets a working context ---------------------------------------------------


def test_d1_a_writing_command_gets_a_working_context_and_the_database_is_migrated(
        tmp_path, monkeypatch, capsys):
    """Neon 5.1: `portraits run --dry-run` on a fresh install opens, makes and migrates the
    database, and answers its plan."""
    from portraits.db.store import migration_files

    inst = D.make_live_install(tmp_path, monkeypatch, servers=False, db=False)
    assert not inst.db_path.exists()

    answer = D.run_main(capsys, ["run", "--dry-run", "--json"])
    _not_not_built(answer)
    assert answer.code == 0, answer.out + answer.err
    out = answer.json
    assert out["ok"] is True and out["command"] == "run"
    assert out["result"]["teachers"] == []
    assert inst.db_path.is_file()
    assert D.journal_mode(inst.db_path) == "wal"
    assert D.applied_migrations(inst.db_path) == {f.name for f in migration_files()}


def test_d1_a_writing_command_applies_a_missing_migration(live, capsys):
    """Neon 5.1: on an existing database, a writing command's context brings it up to date."""
    # undo the last migration whole (it makes one table and its index, both IF NOT EXISTS)
    conn = sqlite3.connect(live.db_path)
    try:
        conn.execute("DROP TABLE side_by_side_items")
        conn.execute("DELETE FROM schema_migrations WHERE name = ?", (LAST_MIGRATION,))
        conn.commit()
    finally:
        conn.close()

    answer = D.run_main(capsys, ["run", "--dry-run", "--json"])
    _not_not_built(answer)
    assert answer.code == 0, answer.out + answer.err
    assert LAST_MIGRATION in D.applied_migrations(live.db_path)
    conn = sqlite3.connect(f"file:{live.db_path}?mode=ro", uri=True)
    try:
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'side_by_side_items'").fetchone()
    finally:
        conn.close()


# --- the context is closed after the command ----------------------------------------------------


def _raising_status(monkeypatch):
    import portraits.cli.commands.status as module

    def boom(ctx):
        ctx.db.execute("SELECT 1")  # the context was opened
        raise RuntimeError("d1: status broke after opening its context")

    monkeypatch.setattr(module, "status", boom)


CLOSING = {
    "status": (["status", "--json"], 0, None),
    "doctor": (["doctor", "--json"], 0, None),
    "doctor_failing": (["doctor", "--json"], 1, "migration"),
    "run_dry_run": (["run", "--dry-run", "--json"], 0, None),
    "status_raising": (["status", "--json"], 1, "raise"),
}


@pytest.mark.parametrize("case", sorted(CLOSING))
def test_d1_the_context_is_closed_after_the_command(live, capsys, monkeypatch, many_cpus, case):
    """Neon 5.1: once main() returns, no database connection or HTTP client it opened is left
    open, whether the command succeeded, failed or raised."""
    argv, code, twist = CLOSING[case]
    if twist == "migration":
        _drop_migration_row(live.db_path, LAST_MIGRATION)
    elif twist == "raise":
        _raising_status(monkeypatch)
    conns = D.ConnSpy().install(monkeypatch)
    https = D.HttpSpy().install(monkeypatch)

    answer = D.run_main(capsys, argv)
    _not_not_built(answer)
    assert answer.code == code, answer.out + answer.err
    if twist == "raise":
        assert "status broke after opening its context" in answer.out

    assert conns.conns, "the command opened no database connection"
    assert conns.still_open() == [], "a database connection was left open"
    if argv[0] == "doctor":
        assert https.made, "doctor asked the model server without F-06's client"
    assert https.not_closed() == [], "an HTTP client was left open"


# --- open_ctx itself ----------------------------------------------------------------------------


def test_d1_open_ctx_builds_the_real_context_from_the_environment(tmp_path, monkeypatch):
    """Neon 5.1: `open_ctx()` wires the real parts, and `close()` closes them."""
    from portraits.context import Ctx, SystemClock, open_ctx
    from portraits.db.store import migration_files
    from portraits.files import ArchiveStore
    from portraits.models.client import ModelClient
    from portraits.net.client import HttpClient

    inst = D.make_live_install(tmp_path, monkeypatch, servers=False, db=False)
    https = D.HttpSpy().install(monkeypatch)

    ctx = open_ctx()
    try:
        assert isinstance(ctx, Ctx)
        assert Path(ctx.paths.db) == inst.db_path
        assert Path(ctx.paths.archive_root) == tmp_path / "archive"
        assert Path(ctx.paths.work_dir) == tmp_path / "work"
        assert ctx.settings.value("paths.busy_dir") == str(tmp_path / "busy.d")
        assert ctx.env.get("GITHUB_TOKEN") == inst.secrets["GITHUB_TOKEN"]
        assert isinstance(ctx.clock, SystemClock)
        assert ctx.log is logging.getLogger("portraits")
        assert isinstance(ctx.http, HttpClient) and ctx.http.mode == "live"
        assert isinstance(ctx.models, ModelClient)
        assert isinstance(ctx.store, ArchiveStore)
        assert Path(ctx.store.root) == (tmp_path / "archive").absolute()
        applied = {r[0] for r in ctx.db.execute("SELECT name FROM schema_migrations")}
        assert applied == {f.name for f in migration_files()}
        db = ctx.db
    finally:
        ctx.close()
    with pytest.raises(sqlite3.ProgrammingError):
        db.execute("SELECT 1")
    assert https.made and https.not_closed() == []
    ctx.close()  # a second close is harmless


def test_d1_open_ctx_read_only_refuses_writes_and_migrates_nothing(live, monkeypatch):
    """Neon 5.1: `open_ctx(read_only=True)` opens the database read-only, applies no migration
    and makes no file or folder."""
    from portraits.context import open_ctx

    _drop_migration_row(live.db_path, LAST_MIGRATION)
    dump = H.db_dump(live.db_path)
    files = H.files_snapshot(live.tmp)

    ctx = open_ctx(read_only=True)
    try:
        with pytest.raises(sqlite3.OperationalError, match="(?i)read.?only"):
            ctx.db.execute("CREATE TABLE d1_probe (x INTEGER)")
        assert ctx.db.execute("SELECT COUNT(*) FROM teachers").fetchone()[0] == 3
        db = ctx.db
    finally:
        ctx.close()
    with pytest.raises(sqlite3.ProgrammingError):
        db.execute("SELECT 1")
    assert LAST_MIGRATION not in D.applied_migrations(live.db_path)
    assert H.db_dump(live.db_path) == dump
    assert H.files_snapshot(live.tmp) == files
