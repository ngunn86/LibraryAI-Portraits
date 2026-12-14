"""Helpers for F-22's acceptance tests: an install in the test's folder, stand-in model servers on
loopback, a transport that serves the hand-made recordings, spies, snapshots, a fixture
database for `status`, and F-59's schemas.

An "install" (`make_install`) is everything `doctor` looks at, under `tmp_path`:
- folders `db/`, `work/`, `archive/`, `busy.d/`; the database `db/portraits.db`, made by F-04's
  `open_db` (WAL) and `migrate`, holding the stored cursor `outbox_cursor = "000042"`;
- the secrets file `secrets.env` (mode 600, `PORTRAITS_ENV_FILE` and `paths.env_file` point at
  it) with fake values built at run time;
- two tiny ONNX models (F-56's stand-ins, read-only import) with their SHA-256s in settings;
  YuNet stays the packaged file named by the default `paths.yunet_file`;
- a stand-in llama-server and a stand-in ComfyUI on 127.0.0.1, port 0 (the port each kept),
  named by `models.local.endpoint` and `models.comfyui.endpoint`;
- `library.api_base = https://library.f22.test`;
- `ctx` (F-04's `make_test_ctx`) with F-06's real client in live mode over `RoutingTransport`:
  requests to loopback go to the stand-ins for real, every other request is answered from
  `recorded/` (F-08's format) and noted; a URL with no recording is noted in `unmatched` and
  answered 404. `ctx.models` and `ctx.store` are spies that note and refuse every call; the
  clock is F-04's `FakeClock`, the log F-04's `SilentLog`.
"""

from __future__ import annotations

import hashlib
import http.server
import importlib.resources
import importlib.util
import json
import os
import sqlite3
import sys
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

HERE = Path(__file__).resolve().parent
RECORDED = HERE / "recorded"
FIXTURES = HERE.parent

NOW = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC)  # inside the night from 01:00 UTC
CURSOR = "000042"
LIBRARY_API = "https://library.f22.test"
LIBRARY_HOST = "library.f22.test"
CONTACT = "portraits-tests@example.org"
LOCAL_MODEL = "qwen3.8-27b"  # the committed models.local.model
ALTERNATE = "gemma-4-31b"  # the committed models.steps.draft_check.alternate

# what each network check asks for (fixed in test_f22_doctor.py's docstring)
NETWORK_URLS = {
    "network.wikidata": "https://www.wikidata.org/w/api.php?action=query&format=json&meta=siteinfo",
    "network.commons": (
        "https://commons.wikimedia.org/w/api.php?action=query&format=json&meta=siteinfo"
    ),
    "network.loc": "https://www.loc.gov/photos/?c=1&fo=json",
    "network.wellcome": "https://api.wellcomecollection.org/catalogue/v2/images?pageSize=1",
    "network.github": (
        "https://api.github.com/repos/ngunn86/library-pipeline/contents/collection/authors.csv"
    ),
    "network.library": f"{LIBRARY_API}/api/v2/portraits/outbox?after={CURSOR}&limit=1",
}
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"

# the checks a healthy install answers without --network (cloud off, edit fallback on)
LOCAL_CHECKS = (
    "settings",
    "secrets_file",
    "secret.GITHUB_TOKEN",
    "secret.LIBRARY_PORTRAITS_KEY",
    "secret.USER_AGENT_CONTACT",
    "path.db_dir",
    "path.work_dir",
    "path.archive_root",
    "path.busy_dir",
    "database",
    "local_model_server",
    "comfyui",
    "model.yunet",
    "model.upscaler",
    "model.matte",
    "onnxruntime",
    "opencv",
)


# --- fake secrets, built at run time ----------------------------------------------------------


def fake_secrets() -> dict[str, str]:
    return {
        "GITHUB_TOKEN": "-".join(["f22", "fake", "github", "token", "q7w2"]),
        "LIBRARY_PORTRAITS_KEY": "-".join(["f22", "fake", "portraits", "key", "m4k8"]),
        "OPENROUTER_API_KEY": "-".join(["f22", "fake", "openrouter", "key", "z9x3"]),
    }


def secret_values() -> list[str]:
    return list(fake_secrets().values())


def write_secrets(path: Path, values: dict[str, str], mode: int = 0o600) -> Path:
    lines = [f"{k}={v}" for k, v in values.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(mode)
    return path


# --- loading other cards' fixtures, read-only -------------------------------------------------


def load_module(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def f56():
    return load_module("f56_helpers", FIXTURES / "f56" / "f56_helpers.py")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --- stand-in servers on loopback --------------------------------------------------------------


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # quiet
        pass

    def _note(self, method: str) -> None:
        with self.server.lock:
            self.server.seen.append((method, self.path))

    def _send(self, status: int, body: Any) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _drop(self) -> None:
        self.close_connection = True
        try:
            self.connection.shutdown(2)
        except OSError:
            pass

    def do_GET(self):  # noqa: N802
        self._note("GET")
        server = self.server
        if server.mode == "drop":
            self._drop()
            return
        if server.kind == "comfyui":
            self._send(200, {"system": {"os": "posix", "comfyui_version": "0.3.99"},
                             "devices": [{"name": "stand-in", "type": "cpu"}]})
            return
        # llama-server: GET /v1/models lists the served models (the local model and the
        # alternate draft-check model, Neon 5.15, ruling 2026-12-12)
        if self.path.split("?", 1)[0].rstrip("/") == "/v1/models":
            models = [LOCAL_MODEL, ALTERNATE] if server.mode == "ok" else ["some-other-model"]
            self._send(200, {"object": "list",
                             "data": [{"id": m, "object": "model", "owned_by": "llamacpp"}
                                      for m in models]})
            return
        self._send(404, {"error": {"code": 404, "message": "not found"}})

    def do_POST(self):  # noqa: N802
        # doctor never posts (no model call): note it and refuse
        self._note("POST")
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        self._send(500, {"error": "the F-22 stand-in takes no POST"})


class StandInServer:
    """`kind` "llama" or "comfyui"; `mode` "ok", "drop" (closes every connection unanswered) or,
    for llama, "wrong_model" (serves another model id). `.seen` lists (method, path)."""

    def __init__(self, kind: str, mode: str = "ok") -> None:
        self.kind = kind
        self.mode = mode

    def __enter__(self) -> StandInServer:
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.daemon_threads = True
        self.httpd.kind = self.kind
        self.httpd.mode = self.mode
        self.httpd.seen = []
        self.httpd.lock = threading.Lock()
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def set_mode(self, mode: str) -> None:
        self.httpd.mode = mode

    @property
    def seen(self) -> list[tuple[str, str]]:
        with self.httpd.lock:
            return list(self.httpd.seen)

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(5)


# --- the transport: loopback for real, everything else from recordings -------------------------


def _is_loopback(host: str) -> bool:
    import ipaddress

    host = host.strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _load_recordings() -> dict[str, dict]:
    from portraits.net.client import normalise_url

    table: dict[str, dict] = {}
    for path in sorted(RECORDED.glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        table[normalise_url(doc["url"])] = doc
    return table


class RoutingTransport(httpx.BaseTransport):
    """`requests` notes every request (method, url, host, headers lower-cased); `overrides` maps
    a URL to `(status, json body)` in place of its recording."""

    def __init__(self, overrides: dict[str, tuple[int, Any]] | None = None) -> None:
        from portraits.net.client import normalise_url

        self._normalise = normalise_url
        self._table = _load_recordings()
        self._overrides = {normalise_url(u): v for u, v in (overrides or {}).items()}
        self._real = httpx.HTTPTransport()
        self._lock = threading.Lock()
        self.requests: list[dict] = []
        self.unmatched: list[str] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        host = request.url.host
        with self._lock:
            self.requests.append({
                "method": request.method,
                "url": url,
                "host": host,
                "headers": {k.lower(): v for k, v in request.headers.items()},
            })
        if _is_loopback(host):
            return self._real.handle_request(request)
        key = self._normalise(url)
        if key in self._overrides:
            status, body = self._overrides[key]
            return httpx.Response(status, json=body, request=request)
        doc = self._table.get(key)
        if doc is None or request.method != "GET":
            with self._lock:
                self.unmatched.append(f"{request.method} {url}")
            return httpx.Response(404, json={"error": "no recording"}, request=request)
        return httpx.Response(int(doc["status"]), headers=doc.get("headers") or {},
                              json=doc["json"], request=request)

    def outside(self) -> list[dict]:
        """The requests to any host that isn't loopback."""
        with self._lock:
            return [r for r in self.requests if not _is_loopback(r["host"])]

    def all(self) -> list[dict]:
        with self._lock:
            return list(self.requests)

    def close(self) -> None:
        self._real.close()


# --- spies -------------------------------------------------------------------------------------


class Spy:
    """A port that notes every call and refuses it."""

    def __init__(self, name: str) -> None:
        self._name = name
        self.calls: list[str] = []

    def __getattr__(self, attr: str):
        if attr.startswith("_"):
            raise AttributeError(attr)

        def refuse(*args, **kw):
            self.calls.append(attr)
            raise AssertionError(f"ctx.{self._name}.{attr} was called")

        return refuse


class SettingsProxy:
    """Real settings with some dotted names answering other values (settings F-51 itself would
    refuse, as on a workstation whose local file was edited after start)."""

    def __init__(self, real, changed: dict) -> None:
        self._real = real
        self._changed = dict(changed)

    def value(self, name):
        if name in self._changed:
            return self._changed[name]
        return self._real.value(name)

    def __getattr__(self, name):
        return getattr(self._real, name)


# --- the install -------------------------------------------------------------------------------


@dataclass
class Install:
    tmp: Path
    ctx: Any
    settings: Any
    env: Any
    transport: RoutingTransport
    llama: StandInServer
    comfy: StandInServer
    db_path: Path
    env_file: Path
    upscaler: Path
    matte: Path
    secrets: dict[str, str]
    extra: list = field(default_factory=list)

    def close(self) -> None:
        try:
            self.ctx.http.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.ctx.db.close()
        except Exception:  # noqa: BLE001
            pass
        self.transport.close()
        self.llama.__exit__(None, None, None)
        self.comfy.__exit__(None, None, None)


def make_install(
    tmp_path: Path,
    monkeypatch,
    *,
    cloud: bool = False,
    edit_fallback: bool = True,
    secrets: dict[str, str] | None = None,
    overrides: dict | None = None,
    transport_overrides: dict | None = None,
    llama_mode: str = "ok",
    comfy_mode: str = "ok",
) -> Install:
    """A healthy install (see the module docstring). `secrets` replaces the secrets file's
    values (USER_AGENT_CONTACT is always added); by default GITHUB_TOKEN and
    LIBRARY_PORTRAITS_KEY, and OPENROUTER_API_KEY when `cloud`."""
    from portraits.config import Paths, load_settings, read_env
    from portraits.context import FakeClock, SilentLog, make_test_ctx
    from portraits.db.store import migrate, open_db
    from portraits.net.client import make_http_client

    for name in ("db", "work", "archive", "busy.d", "models"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "db" / "portraits.db"
    monkeypatch.setenv("PORTRAITS_DB", str(db_path))
    monkeypatch.setenv("PORTRAITS_ARCHIVE", str(tmp_path / "archive"))
    monkeypatch.setenv("PORTRAITS_WORK", str(tmp_path / "work"))
    monkeypatch.delenv("LIBRARY_API_URL", raising=False)

    fakes = fake_secrets()
    if secrets is None:
        secrets = {k: fakes[k] for k in ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY")}
        if cloud:
            secrets["OPENROUTER_API_KEY"] = fakes["OPENROUTER_API_KEY"]
    values = {"USER_AGENT_CONTACT": CONTACT, **secrets}
    env_file = write_secrets(tmp_path / "secrets.env", values)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))

    h56 = f56()
    upscaler = h56.make_upscaler_onnx(tmp_path / "models" / "upscaler-standin.onnx")
    matte = h56.make_matter_onnx(tmp_path / "models" / "matte-standin.onnx", size=1024)

    llama = StandInServer("llama", llama_mode).__enter__()
    comfy = StandInServer("comfyui", comfy_mode).__enter__()

    ov = {
        "paths.db": str(db_path),
        "paths.archive_root": str(tmp_path / "archive"),
        "paths.work_dir": str(tmp_path / "work"),
        "paths.models_dir": str(tmp_path / "models"),
        "paths.env_file": str(env_file),
        "paths.busy_dir": str(tmp_path / "busy.d"),
        "paths.call_marker": str(tmp_path / "call-on"),
        "models.local.endpoint": f"http://127.0.0.1:{llama.port}/v1",
        "models.comfyui.endpoint": f"http://127.0.0.1:{comfy.port}",
        "library.api_base": LIBRARY_API,
        "restore.upscaler.file": str(upscaler),
        "restore.upscaler.sha256": sha256_of(upscaler),
        "restore.matte.file": str(matte),
        "restore.matte.sha256": sha256_of(matte),
        "restore.edit_fallback.enabled": edit_fallback,
        "models.cloud.enabled": cloud,
        # one thread: within any machine's CPU count (the committed 4 is the workstation's)
        "restore.cpu_threads": 1,
    }
    ov.update(overrides or {})
    settings = load_settings(overrides=ov)
    env = read_env(env_file)

    conn = open_db(db_path)
    migrate(conn)
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('outbox_cursor', ?)",
                 (CURSOR,))
    conn.commit()
    conn.close()

    transport = RoutingTransport(transport_overrides)
    clock = FakeClock(NOW)
    http = make_http_client(settings, env, mode="live", transport=transport, clock=clock,
                            cache_dir=tmp_path / "work" / "http-cache")
    db = open_db(db_path, check_same_thread=False)
    ctx = make_test_ctx(
        db=db,
        env=env,
        settings=settings,
        paths=Paths(db=db_path, archive_root=tmp_path / "archive", work_dir=tmp_path / "work"),
        clock=clock,
        log=SilentLog(),
        http=http,
        models=Spy("models"),
        store=Spy("store"),
    )
    return Install(tmp=tmp_path, ctx=ctx, settings=settings, env=env, transport=transport,
                   llama=llama, comfy=comfy, db_path=db_path, env_file=env_file,
                   upscaler=upscaler, matte=matte, secrets=secrets)


# --- running the commands ----------------------------------------------------------------------


@dataclass
class Answer:
    code: int
    out: str
    err: str

    @property
    def json(self) -> dict:
        lines = [ln for ln in self.out.splitlines() if ln.strip()]
        assert len(lines) == 1, f"expected one JSON object on stdout, got: {self.out!r}"
        return json.loads(lines[0])


def run_command(capsys, argv: list[str], ctx_factory) -> Answer:
    from portraits.cli.__main__ import main

    capsys.readouterr()
    code = main(argv, ctx_factory=ctx_factory)
    captured = capsys.readouterr()
    return Answer(code, captured.out, captured.err)


def failed_text(report) -> str:
    """The names and details of a report's failed checks, as one text."""
    return "\n".join(f"{c.name}: {c.detail}" for c in report.checks if not c.ok)


def check(report, name: str):
    found = [c for c in report.checks if c.name == name]
    assert len(found) == 1, f"one check named {name!r} expected; checks: " + ", ".join(
        c.name for c in report.checks)
    return found[0]


# --- snapshots ---------------------------------------------------------------------------------

_SKIP_SUFFIXES = ("-wal", "-shm", "-journal")


def files_snapshot(root: Path, *, skip: tuple[Path, ...] = ()) -> dict[str, tuple[int, int]]:
    """Every file under `root` with its size and mtime, but the database's own files (compared
    by `db_dump`) and the paths in `skip`."""
    out: dict[str, tuple[int, int]] = {}
    skipped = {Path(p).resolve() for p in skip}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            p = Path(dirpath) / name
            if p.resolve() in skipped or name.endswith(_SKIP_SUFFIXES):
                continue
            st = p.stat()
            out[str(p.relative_to(root))] = (st.st_size, st.st_mtime_ns)
    for dirpath, dirnames, _ in os.walk(root):
        for d in dirnames:
            out.setdefault(str((Path(dirpath) / d).relative_to(root)) + "/", (0, 0))
    return out


def db_dump(path: Path) -> list[str]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return list(conn.iterdump())
    finally:
        conn.close()


def cursor_of(path: Path) -> str | None:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT value FROM app_settings WHERE key = 'outbox_cursor'").fetchone()
        return None if row is None else row[0]
    finally:
        conn.close()


# --- F-59's schemas ----------------------------------------------------------------------------


def schemas_dir() -> Path:
    return Path(str(importlib.resources.files("portraits"))) / "cli" / "schemas"


def validate_answer(command: str, answer: dict) -> None:
    """Validate a `--json` answer against F-59's `<command>.schema.json`.

    F-59's card names `status.schema.json` both for the `status` command's answer and for
    `control.status()`; so a schema that describes F-01's whole answer (it names `ok`) is
    checked against the whole answer, and one that doesn't is checked against its `result`
    (F-59's tests, as drafted, keep F-01's envelope apart in `answer.schema.json`, checked
    against the whole answer when present). An error answer's `result` is never checked."""
    import jsonschema
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012

    folder = schemas_dir()
    path = folder / f"{command}.schema.json"
    assert path.is_file(), f"F-59's schema {path} is missing"
    resources = []
    for p in sorted(folder.glob("*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        res = Resource.from_contents(doc, default_specification=DRAFT202012)
        resources.append((p.name, res))
        if isinstance(doc, dict) and isinstance(doc.get("$id"), str):
            resources.append((doc["$id"], res))
    registry = Registry().with_resources(resources)
    envelope = folder / "answer.schema.json"
    if envelope.is_file():  # F-59's schema of F-01's envelope, when it keeps one apart
        env_schema = json.loads(envelope.read_text(encoding="utf-8"))
        env_cls = jsonschema.validators.validator_for(env_schema)
        env_cls.check_schema(env_schema)
        env_cls(env_schema, registry=registry).validate(answer)
    schema = json.loads(path.read_text(encoding="utf-8"))
    cls = jsonschema.validators.validator_for(schema)
    cls.check_schema(schema)
    whole = "ok" in (schema.get("properties") or {}) or "ok" in (schema.get("required") or [])
    if whole:
        cls(schema, registry=registry).validate(answer)
    elif answer.get("ok"):
        cls(schema, registry=registry).validate(answer["result"])


# --- a fixture database for `status` -----------------------------------------------------------

IN_PROGRESS = "f22-queued-teacher"
HELD_TEACHER = "f22-held-teacher"
TO_IDENTIFY = "f22-to-identify"
LAST_RUN_ID = 4242
TONIGHT_USD = 1.25


def _iso(text: str) -> str:
    from portraits.db.store import utc_iso

    return utc_iso(datetime.fromisoformat(text))


def fill_status_db(conn: sqlite3.Connection) -> None:
    """Teachers, two runs (the last tonight), the queue, spend and time tonight, a held
    original, a teacher to identify, a package and a trial: what `status` shows."""
    t = _iso
    conn.executemany(
        "INSERT INTO teachers (teacher_id, name, born, died, wikidata_qid, lcnaf_id, ids_from,"
        " dates_from, suggestion, on_list, first_seen, last_seen)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
        [
            (IN_PROGRESS, "Queued Teacher", 1850, 1920, "Q9900002201", "n80002201", "list",
             "list", None, t("2026-12-01T01:00:00+00:00"), t("2026-12-09T01:02:00+00:00")),
            (HELD_TEACHER, "Held Teacher", 1840, 1910, "Q9900002202", "n80002202", "list",
             "list", None, t("2026-12-01T01:00:00+00:00"), t("2026-12-09T01:02:00+00:00")),
            (TO_IDENTIFY, "Unidentified Teacher", None, None, None, None, None, None,
             json.dumps({"wikidata_qid": "Q9900002203", "born": 1861, "died": 1932,
                         "evidence": "Wikidata only; the LoC heading has no dates"}),
             t("2026-12-01T01:00:00+00:00"), t("2026-12-09T01:02:00+00:00")),
        ],
    )
    conn.executemany(
        "INSERT INTO runs (run_id, kind, started_by, started, ended, counts, errors, stopped_by,"
        " report) VALUES (?, 'run', ?, ?, ?, ?, ?, ?, ?)",
        [
            (4241, "nightly", t("2026-12-08T01:00:00+00:00"), t("2026-12-08T02:10:00+00:00"),
             json.dumps({"teachers": 2}), "[]", None,
             json.dumps({"run_id": 4241, "teachers_done": [IN_PROGRESS], "errors": []})),
            (LAST_RUN_ID, "nightly", t("2026-12-09T01:05:00+00:00"),
             t("2026-12-09T01:45:00+00:00"), json.dumps({"teachers": 1}), "[]", "night",
             json.dumps({"run_id": LAST_RUN_ID, "teachers_done": [], "errors": [],
                         "stopped_by": "night"})),
        ],
    )
    conn.executemany(
        "INSERT INTO jobs (kind, params, priority, status, step, created) VALUES (?, ?, ?, ?, ?,"
        " ?)",
        [
            ("teacher", json.dumps({"teacher_id": IN_PROGRESS}), 0, "queued", None,
             t("2026-12-09T01:05:00+00:00")),
            ("teacher", json.dumps({"teacher_id": HELD_TEACHER}), 0, "done", None,
             t("2026-12-08T01:05:00+00:00")),
        ],
    )
    conn.execute(
        "INSERT INTO spend (run_id, teacher_id, step, model, route, dollars, worker_seconds,"
        " budget, estimated, at) VALUES (?, ?, 'precheck', 'anthropic/claude-haiku-5.5', 'cloud',"
        " ?, 0, 'regular', 0, ?)",
        (LAST_RUN_ID, IN_PROGRESS, TONIGHT_USD, t("2026-12-09T01:30:00+00:00")),
    )
    conn.execute(
        "INSERT INTO worker_time (run_id, teacher_id, step, backend, model, seconds, at)"
        " VALUES (?, ?, 'draft_check', 'local', ?, 600, ?)",
        (LAST_RUN_ID, IN_PROGRESS, LOCAL_MODEL, t("2026-12-09T01:31:00+00:00")),
    )
    conn.execute(
        "INSERT INTO candidates (candidate_id, teacher_id, source, source_id, file_url, licence,"
        " licence_kind, verdict, verdict_reason, first_seen) VALUES (?, ?, 'commons', ?, ?,"
        " 'CC BY-SA 1.0', 'cc-by-sa', 'held', 'CC BY-SA 1.0 is held for the owner (SRC-02)', ?)",
        ("cand-f22-held", HELD_TEACHER, "File:F22 held.jpg",
         "https://upload.wikimedia.org/wikipedia/commons/f/f2/F22_held.jpg",
         t("2026-12-09T01:20:00+00:00")),
    )
    conn.execute(
        "INSERT INTO trial_runs (trial_run_id, kind, label, started, ended) VALUES"
        " ('f22-trial-1', 'trial', 'F-22 fixture trial', ?, ?)",
        (t("2026-12-07T01:00:00+00:00"), t("2026-12-07T03:00:00+00:00")),
    )
    conn.execute("UPDATE app_settings SET value = 'done' WHERE key = 'first_pass_state'")
    conn.commit()


def find_values(obj: Any) -> list[Any]:
    """Every leaf value in a JSON-like object (keys included, as strings)."""
    out: list[Any] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.append(k)
            out.extend(find_values(v))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out.extend(find_values(v))
    else:
        out.append(obj)
    return out
