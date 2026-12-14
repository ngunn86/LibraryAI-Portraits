"""F-22 acceptance, part 1: `portraits doctor [--network] [--json]` (RUN-05, RUN-12, RUN-13).

What it covers, the card's checks: `doctor` reports each item (with `--network`, the sources and
the library answered from hand-made recordings; the model server and ComfyUI stand-ins on
loopback) and exits non-zero on a problem, naming it; without `--network` it makes no request
beyond loopback; it makes no model call, no paid call, applies no outbox item and writes
nothing. Secrets are in `test_f22_secrets.py`, `status` and the schemas in `test_f22_status.py`.

Shapes fixed here for every `test_f22_*.py` file (the card names the module, the function and
the commands; the rest is the plainest form, chosen by the test author):

`src/portraits/doctor.py`
- `run_doctor(ctx, *, network: bool = False) -> DoctorReport`. It never raises for a problem it
  finds: each becomes a failed check.
- `DoctorReport`, a dataclass: `status` ("ok" when every check passed, else "failed"), `checks`
  (a list of `DoctorCheck`, in the order run), `failed` (the names of the failed checks, in that
  order), `version` (`portraits.__version__`) and `commit` (the checkout's git commit as text, or
  None when it can't be read). `dataclasses.asdict(report)` is the command's JSON `result`.
- `DoctorCheck`, a dataclass: `name` (str), `ok` (bool), `detail` (str: what was found, in plain
  words; never a secret's value). A check that doesn't apply is left out of the list.
- The check names:
  - `settings`: the settings loaded, and the endpoint settings pass F-06's
    `net.client.check_endpoint_url` (`models.local.endpoint` and `models.comfyui.endpoint` with
    `loopback=True`; `library.api_base` and `models.cloud.endpoint` with `loopback=False`). A
    refused endpoint fails a check whose detail names the setting, and doctor sends no request
    to it.
  - `secrets_file`: the file at `$PORTRAITS_ENV_FILE`, else `paths.env_file`, exists, is mode
    640 or tighter and reads (F-51's `read_env`); the detail names the file.
  - `secret.GITHUB_TOKEN`, `secret.LIBRARY_PORTRAITS_KEY`, `secret.USER_AGENT_CONTACT`, and
    `secret.OPENROUTER_API_KEY` only while `models.cloud.enabled` is on: present or missing, by
    name only.
  - `path.db_dir` (the database's folder, `ctx.paths.db`'s parent), `path.work_dir`,
    `path.archive_root` (`ctx.paths`) and `path.busy_dir` (`paths.busy_dir`): each exists and is
    writable by this account, found without writing anything (never F-37's `store.check()`,
    which writes `System/.check`); a missing folder is never made.
  - `database`: the file at `ctx.paths.db` exists (never created), is in WAL, and every file of
    F-04's `migration_files()` is in `schema_migrations`; a missing migration is named in the
    detail and never applied.
  - `local_model_server`: `GET <models.local.endpoint>/models` answers with `models.local.model`
    among its `data[].id`; the detail names the model id when it's missing.
  - `comfyui`, only while `restore.edit_fallback.enabled` is on: a GET to
    `<models.comfyui.endpoint>/system_stats` answers 2xx. With the fallback off, no request goes
    to ComfyUI.
  - `model.yunet` (`paths.yunet_file`, against F-39's SHA-256), `model.upscaler` and
    `model.matte` (`restore.upscaler.file` and `.sha256`, `restore.matte.file` and `.sha256`):
    present, with the SHA-256 from settings. A file named without a SHA-256 fails, naming the
    setting (`restore.upscaler.sha256`), as F-56's loader refuses it; a missing file or another
    SHA-256 fails, naming the file.
  - `onnxruntime`: onnxruntime loads; its detail names the providers and `restore.cpu_threads`;
    `restore.cpu_threads` above the machine's CPU count (`os.cpu_count()`) fails it, naming
    the setting.
  - `opencv`: `cv2.FaceDetectorYN` loads with the YuNet file.
  - with `network=True` only: `network.wikidata`, `network.commons`, `network.loc`,
    `network.wellcome`, `network.github`, `network.library`, and `network.openrouter` only while
    the cloud is on. Each is one GET, made as `ctx.http.get(url, headers=..., cache=False)`
    (never answered from F-06's cache, nothing written to it), passing on a 2xx; the URLs are
    `tests/fixtures/f22/record.json`'s:
    - Wikidata and Commons: `<api.php>?action=query&format=json&meta=siteinfo`;
    - LoC: `https://www.loc.gov/photos/?c=1&fo=json`;
    - Wellcome: `https://api.wellcomecollection.org/catalogue/v2/images?pageSize=1`;
    - GitHub: F-31's `authors_url(settings)`, with `Authorization: Bearer <GITHUB_TOKEN>`;
    - the library: `<library.api_base>/api/v2/portraits/outbox?after=<outbox_cursor>&limit=1`
      (`after` left out with no cursor stored), with `Authorization: Bearer
      <LIBRARY_PORTRAITS_KEY>`: a read only, nothing stored, the cursor unchanged; a 401 fails
      it with "401" in the detail. With no key, it sends nothing and fails;
    - OpenRouter: `GET <models.cloud.endpoint>/models`.
- Every request doctor makes goes through `ctx.http` (F-06's client); it never calls
  `ctx.models` or `ctx.store`, never POSTs, and writes no file and no row.

`src/portraits/cli/commands/doctor.py`: F-01's `COMMAND` named `doctor` with `--network`, run as
`main(["doctor", ..., "--json"], ctx_factory=lambda: ctx)`, calling
`run_doctor(ctx_factory(), network=args.network)`:
- every check passed: exit 0, `{"ok": true, "command": "doctor", "result":
  dataclasses.asdict(report)}`;
- a check failed: exit 1, `ok` false, F-01's error form, its answer naming each failed check and
  showing the version (the frame's `CommandError` carries no result; the message carries them);
- the context can't be made (a setting refused, F-51's `ConfigError`): exit 1, naming the
  setting.
"""

from __future__ import annotations

import dataclasses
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

pytestmark = pytest.mark.loopback


@pytest.fixture()
def install(tmp_path, monkeypatch):
    inst = H.make_install(tmp_path, monkeypatch)
    yield inst
    inst.close()


def doctor(ctx, network=False):
    from portraits.doctor import run_doctor

    return run_doctor(ctx, network=network)


def _assert_healthy(report):
    assert report.status == "ok", H.failed_text(report)
    assert report.failed == []
    assert all(c.ok for c in report.checks)


# --- the main example ---------------------------------------------------------------------------


def test_f22_doctor_reports_each_item_on_a_healthy_install_and_spends_nothing(install, capsys):
    import portraits

    answer = H.run_command(capsys, ["doctor", "--json"], lambda: install.ctx)
    assert answer.code == 0, answer.out + answer.err
    out = answer.json
    assert out["ok"] is True and out["command"] == "doctor"
    result = out["result"]
    assert result["status"] == "ok" and result["failed"] == []
    assert result["version"] == portraits.__version__
    assert result["commit"] is None or isinstance(result["commit"], str)
    names = [c["name"] for c in result["checks"]]
    for name in H.LOCAL_CHECKS:
        assert name in names, f"doctor reports no {name!r} check: {names}"
    assert not [n for n in names if n.startswith("network.")], "network checks need --network"
    assert "secret.OPENROUTER_API_KEY" not in names, "the cloud is off"
    assert all(c["ok"] is True and isinstance(c["detail"], str) for c in result["checks"])

    # the same report from the function
    report = doctor(install.ctx)
    assert dataclasses.is_dataclass(report)
    _assert_healthy(report)
    assert [c.name for c in report.checks] == names
    threads = H.check(report, "onnxruntime").detail
    assert "restore.cpu_threads" in threads

    # the model server was asked for its models, ComfyUI was asked, and nothing was posted
    assert ("GET", "/v1/models") in install.llama.seen
    assert install.comfy.seen and all(m == "GET" for m, _ in install.comfy.seen)
    assert all(m == "GET" for m, _ in install.llama.seen)


def test_f22_without_network_doctor_makes_no_request_beyond_loopback(install):
    report = doctor(install.ctx, network=False)
    _assert_healthy(report)
    assert install.transport.outside() == [], "a request left for an outside host"
    assert all(r["method"] == "GET" for r in install.transport.all())


def test_f22_with_network_doctor_checks_each_source_github_and_the_library_replayed(install):
    report = doctor(install.ctx, network=True)
    _assert_healthy(report)
    assert install.transport.unmatched == []
    for name in H.NETWORK_URLS:
        assert H.check(report, name).ok
    assert "network.openrouter" not in [c.name for c in report.checks], "the cloud is off"

    asked = install.transport.outside()
    from portraits.net.client import normalise_url

    wanted = sorted(normalise_url(u) for u in H.NETWORK_URLS.values())
    assert sorted(normalise_url(r["url"]) for r in asked) == wanted, "one GET per check"
    assert all(r["method"] == "GET" for r in asked)
    keys = H.fake_secrets()
    for r in asked:
        auth = r["headers"].get("authorization")
        if r["host"] == H.LIBRARY_HOST:
            assert auth == f"Bearer {keys['LIBRARY_PORTRAITS_KEY']}"
        elif r["host"] == "api.github.com":
            assert auth == f"Bearer {keys['GITHUB_TOKEN']}"
        else:
            assert auth is None, f"a key went to {r['host']}"
    assert not [r for r in asked if r["host"] == "openrouter.ai"]
    # the library's item was read, never stored or applied; the cursor stays
    assert H.cursor_of(install.db_path) == H.CURSOR
    assert install.ctx.db.execute("SELECT COUNT(*) FROM library_decisions").fetchone()[0] == 0
    assert install.ctx.db.execute("SELECT COUNT(*) FROM requests").fetchone()[0] == 0


def test_f22_with_the_cloud_on_doctor_checks_the_openrouter_key_and_openrouter(
    tmp_path, monkeypatch
):
    inst = H.make_install(tmp_path, monkeypatch, cloud=True)
    try:
        local = doctor(inst.ctx, network=False)
        _assert_healthy(local)
        assert H.check(local, "secret.OPENROUTER_API_KEY").ok
        assert not [r for r in inst.transport.outside() if r["host"] == "openrouter.ai"]

        report = doctor(inst.ctx, network=True)
        _assert_healthy(report)
        assert H.check(report, "network.openrouter").ok
        sent = [r for r in inst.transport.outside() if r["host"] == "openrouter.ai"]
        assert [(r["method"], r["url"]) for r in sent] == [("GET", H.OPENROUTER_MODELS_URL)]
    finally:
        inst.close()


def test_f22_with_the_edit_fallback_off_comfyui_is_not_checked_or_asked(tmp_path, monkeypatch):
    inst = H.make_install(tmp_path, monkeypatch, edit_fallback=False, comfy_mode="drop")
    try:
        report = doctor(inst.ctx)
        _assert_healthy(report)
        assert "comfyui" not in [c.name for c in report.checks]
        assert inst.comfy.seen == []
    finally:
        inst.close()


# --- problems: named, non-zero exit ---------------------------------------------------------------


def _break_database_missing(inst):
    from portraits.db.store import open_test_db

    inst.ctx.db.close()
    for suffix in ("", "-wal", "-shm"):
        Path(str(inst.db_path) + suffix).unlink(missing_ok=True)
    inst.ctx.db = open_test_db()  # the command's context would have no file to open
    return "database", None


def _break_migration_missing(inst):
    inst.ctx.db.execute("DELETE FROM schema_migrations WHERE name = '0100_f17_worker_time.sql'")
    inst.ctx.db.commit()
    return "database", "0100_f17_worker_time.sql"


def _break_work_dir(inst):
    (inst.tmp / "work").rmdir()
    return "path.work_dir", None


def _break_busy_dir(inst):
    (inst.tmp / "busy.d").rmdir()
    return "path.busy_dir", None


def _break_server_down(inst):
    inst.llama.set_mode("drop")
    return "local_model_server", None


def _break_wrong_model(inst):
    inst.llama.set_mode("wrong_model")
    return "local_model_server", H.LOCAL_MODEL


def _break_comfyui_down(inst):
    inst.comfy.set_mode("drop")
    return "comfyui", None


def _break_upscaler_missing(inst):
    inst.upscaler.unlink()
    return "model.upscaler", str(inst.upscaler)


def _break_matte_changed(inst):
    with open(inst.matte, "ab") as f:
        f.write(b"\0")
    return "model.matte", str(inst.matte)


BREAKS = {
    "database_missing": _break_database_missing,
    "migration_missing": _break_migration_missing,
    "work_dir_missing": _break_work_dir,
    "busy_dir_missing": _break_busy_dir,
    "model_server_down": _break_server_down,
    "model_server_without_the_model": _break_wrong_model,
    "comfyui_down": _break_comfyui_down,
    "upscaler_missing": _break_upscaler_missing,
    "matte_sha256_differs": _break_matte_changed,
}


@pytest.mark.parametrize("problem", sorted(BREAKS))
def test_f22_doctor_exits_non_zero_on_a_problem_naming_it(install, capsys, problem):
    import portraits

    name, word = BREAKS[problem](install)

    report = doctor(install.ctx)
    assert report.status == "failed"
    assert report.failed == [name], H.failed_text(report)
    failed = H.check(report, name)
    assert failed.ok is False
    if word is not None:
        assert word in failed.detail

    answer = H.run_command(capsys, ["doctor", "--json"], lambda: install.ctx)
    assert answer.code == 1
    out = answer.json
    assert out["ok"] is False and out["command"] == "doctor"
    assert name in answer.out
    assert portraits.__version__ in answer.out

    # nothing was made or mended
    if problem == "database_missing":
        assert not install.db_path.exists()
    if problem == "migration_missing":
        assert not install.ctx.db.execute(
            "SELECT 1 FROM schema_migrations WHERE name = '0100_f17_worker_time.sql'"
        ).fetchone()
    if problem == "work_dir_missing":
        assert not (install.tmp / "work").exists()
    if problem == "busy_dir_missing":
        assert not (install.tmp / "busy.d").exists()


def test_f22_a_model_file_without_its_sha256_is_refused_naming_the_setting(tmp_path, monkeypatch):
    inst = H.make_install(tmp_path, monkeypatch, overrides={"restore.upscaler.sha256": None})
    try:
        report = doctor(inst.ctx)
        assert report.status == "failed"
        assert report.failed == ["model.upscaler"], H.failed_text(report)
        assert "restore.upscaler.sha256" in H.check(report, "model.upscaler").detail
    finally:
        inst.close()


def test_f22_more_cpu_threads_than_the_machine_has_is_named(tmp_path, monkeypatch):
    inst = H.make_install(tmp_path, monkeypatch, overrides={"restore.cpu_threads": 100000})
    try:
        report = doctor(inst.ctx)
        assert report.status == "failed"
        assert report.failed == ["onnxruntime"], H.failed_text(report)
        assert "restore.cpu_threads" in H.check(report, "onnxruntime").detail
    finally:
        inst.close()


@pytest.mark.parametrize("problem", ["missing", "readable_by_others"])
def test_f22_the_secrets_file_is_checked(install, problem):
    if problem == "missing":
        install.env_file.unlink()
    else:
        install.env_file.chmod(0o644)
    report = doctor(install.ctx)
    assert report.status == "failed"
    assert "secrets_file" in report.failed
    assert all(n == "secrets_file" or n.startswith("secret.") for n in report.failed), (
        H.failed_text(report))
    assert str(install.env_file) in H.check(report, "secrets_file").detail


def test_f22_a_refused_endpoint_is_named_and_never_asked(install):
    ctx = install.ctx
    ctx.settings = H.SettingsProxy(install.settings, {
        "models.local.endpoint": "http://192.0.2.10:8080/v1",
        "library.api_base": "http://library.f22.test",
    })
    report = doctor(ctx, network=True)
    assert report.status == "failed"
    text = H.failed_text(report)
    assert "models.local.endpoint" in text
    assert "library.api_base" in text
    hosts = {r["host"] for r in install.transport.all()}
    assert "192.0.2.10" not in hosts
    assert H.LIBRARY_HOST not in hosts, "the library was asked over a refused endpoint"
    assert install.llama.seen == []


def test_f22_a_401_from_the_library_is_named_as_such_and_changes_nothing(tmp_path, monkeypatch):
    inst = H.make_install(tmp_path, monkeypatch, transport_overrides={
        H.NETWORK_URLS["network.library"]: (401, {"error": {"kind": "key_off"}}),
    })
    try:
        report = doctor(inst.ctx, network=True)
        assert report.status == "failed"
        assert report.failed == ["network.library"], H.failed_text(report)
        assert "401" in H.check(report, "network.library").detail
        assert H.cursor_of(inst.db_path) == H.CURSOR
    finally:
        inst.close()


def test_f22_a_setting_that_stops_start_up_is_named(capsys):
    from portraits.config import ConfigError

    def refused():
        raise ConfigError("restore.cpu_threads must be 1 or more")

    answer = H.run_command(capsys, ["doctor", "--json"], refused)
    assert answer.code == 1
    assert answer.json["ok"] is False
    assert "restore.cpu_threads" in answer.out


# --- no model call, no paid call, no outbox item applied, nothing written ------------------------


def test_f22_doctor_makes_no_model_call_no_paid_call_applies_no_outbox_item_and_writes_nothing(
    tmp_path, monkeypatch, capsys
):
    inst = H.make_install(tmp_path, monkeypatch, cloud=True)
    try:
        dump = H.db_dump(inst.db_path)
        files = H.files_snapshot(tmp_path)

        report = doctor(inst.ctx, network=True)
        _assert_healthy(report)
        answer = H.run_command(capsys, ["doctor", "--network", "--json"], lambda: inst.ctx)
        assert answer.code == 0, answer.out

        assert inst.ctx.models.calls == [], "doctor called the model client"
        assert inst.ctx.store.calls == [], "doctor called the archive store"
        every = inst.transport.all()
        assert all(r["method"] == "GET" for r in every), "doctor sent something other than GET"
        assert [m for m, _ in inst.llama.seen + inst.comfy.seen if m != "GET"] == []
        paid = [r for r in every if r["host"] == "openrouter.ai"
                and r["url"] != H.OPENROUTER_MODELS_URL]
        assert paid == []
        assert H.db_dump(inst.db_path) == dump, "doctor wrote to the database"
        assert H.cursor_of(inst.db_path) == H.CURSOR
        assert H.files_snapshot(tmp_path) == files, "doctor wrote a file"
        assert not (tmp_path / "work" / "http-cache").exists(), "a check was cached"
        assert not (tmp_path / "archive" / "System").exists()
        json.dumps(dataclasses.asdict(report))  # the report is plain JSON
    finally:
        inst.close()
