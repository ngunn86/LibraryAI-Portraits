"""F-26's helpers: the end-to-end world, run through the real commands.

Nothing here is product code, and nothing is recorded: see this folder's README. F-26's tests load
this file by path under the module name `f26_helpers`.

**The world** is F-23's stub world (`tests/fixtures/f23/world.py`, read-only, loaded under its own
name `f23_world`), built for six teachers (`main_teachers()`; `cap_teachers()` for the cap test),
then joined up the way the workstation would be:

- the `teachers` rows F-23's `build` inserts (and its stand-in run 23) are deleted: the teachers
  come from `portraits sync`, which reads `authors_f26.csv` through GitHub's contents answer;
- **the secrets** (`secrets()`: a GitHub token, the library's portraits key, an OpenRouter key
  with the cloud off, and the contact) are in a secrets file outside the scanned folders,
  `PORTRAITS_ENV_FILE` points at it, and `ctx.env` is read from it (F-51's `read_env`);
- **`ctx.http`** is `RoutedHttp`: a GET to GitHub or Wikidata goes to F-06's client in **replay**
  mode over `recorded/` (a URL not recorded fails); everything else goes to F-06's client in
  **live** mode over `RoutingTransport`, which carries a request for the library's made-up host
  (`https://library.f26.test`, set as `library.api_base`) to **the library stand-in on loopback**
  (F-05's `tools/library_standin.py`, a real HTTP server on 127.0.0.1, port 0) and hands every
  other request to F-23's `WorldServer` (the sources' previews and originals, and ComfyUI's
  stand-in, without a socket);
- **`ctx.models`** is `NoteModels`: the `note_kind` step (F-57) answers `restoration` (a library
  note about a cut-out, IN-06), and every other step goes to F-23's stub client;
- **`ctx.log`** stays F-04's `SilentLog` (its `records` are scanned), and the `portraits` logger
  is set to DEBUG with a handler keeping every line (`Scenario.log_lines`), on top of F-01's
  stderr handler, whose lines are in each command's captured stderr;
- every socket the process connects is recorded (`Scenario.connections`), and every job the run
  works, in order (`Scenario.jobs`: `("teacher", teacher_id)` from the name `process_teacher` in
  `portraits.pipeline.jobs.teacher`, `("request", request_id)` from
  `portraits.pipeline.requests.handle_request`), each with the stage it ran in.

**Commands** run in this process, `main([...], ctx_factory=lambda: world.ctx)` (F-01), with
stdout and stderr captured per call (`Scenario.cli`); each call is kept in `Scenario.outputs`.

Names taken from other cards, all here: F-01 `main`; F-04 `make_test_ctx` (through F-23),
`SilentLog`; F-06 `make_http_client`; F-51 `read_env`; F-03 `check_against_contract`,
`validate_package_folder`; F-17 `ModelAnswer`; F-32 `export_rights_csv`; F-05 `LibraryStandin`
(`start`, `stop`, `url`, `add_decision`, `add_request`, `intake`, `status`, `main`, `answers`,
`closed_by`, `too_old`, `page`); F-23's world (`build`, `TeacherSpec`, `PhotoSpec`, `CopySpec`,
`LICENCES`, `World` and its helpers).
"""

from __future__ import annotations

import contextlib
import dataclasses
import importlib
import importlib.util
import io
import json
import logging
import socket
import sys
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

FIXTURES = Path(__file__).resolve().parent
REPO = FIXTURES.parents[2]
F23_WORLD = REPO / "tests" / "fixtures" / "f23" / "world.py"
STANDIN = REPO / "tools" / "library_standin.py"

LIBRARY_HOST = "library.f26.test"
LIBRARY_BASE = f"https://{LIBRARY_HOST}"
OUTBOX_PATH = "/api/v2/portraits/outbox"
REPLAY_HOSTS = ("api.github.com", "www.wikidata.org")
SOURCE_HOSTS = ("upload.wikimedia.org", "tile.loc.gov", "iiif.wellcomecollection.org")
GITHUB_URL = (
    "https://api.github.com/repos/ngunn86/library-pipeline/contents/collection/authors.csv"
)
CONTACT = "f26-tests@example.org"
PAGE_SIZE = 2  # the outbox is read two items a page, so the poll pages

# The six teachers of `authors_f26.csv`, as F-31's sync names them.
TEACHERS = {
    "charles-fillmore": ("Charles Fillmore", 1854, 1948, "Q9900002601"),
    "emma-curtis-hopkins": ("Emma Curtis Hopkins", 1849, 1925, "Q9900002602"),
    "ernest-holmes": ("Ernest Holmes", 1887, 1960, "Q9900002603"),
    "nona-brooks": ("Nona Brooks", 1861, 1945, "Q9900002604"),
    "malinda-cramer": ("Malinda Cramer", 1844, 1906, "Q9900002605"),
    "annie-rix-militz": ("Annie Rix Militz", 1856, 1924, "Q9900002606"),
}
FILLMORE, HOPKINS, HOLMES, BROOKS, CRAMER, MILITZ = TEACHERS

NOTE = "The line cuts off the left ear."
BAD_LINK = "https://www.example.org/photos/nona-brooks.jpg"
REFUSED_ID = "f26-mc-refused"


# --- the fake secrets (built at run time: no secret-shaped literal in the tree) ---------------


def github_token() -> str:
    return "_".join(["f26", "fake", "github", "token", "9d4k2"])


def portraits_key() -> str:
    return "-".join(["f26", "fake", "portraits", "key", "3m8w1"])


def openrouter_key() -> str:
    return "-".join(["f26", "fake", "openrouter", "key", "q7x2v"])


def secrets() -> dict[str, str]:
    """The secret values the scan looks for, by name (the contact is not a secret)."""
    return {
        "GITHUB_TOKEN": github_token(),
        "LIBRARY_PORTRAITS_KEY": portraits_key(),
        "OPENROUTER_API_KEY": openrouter_key(),
    }


# --- loading --------------------------------------------------------------------------------


def load(name: str, path: Path):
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


def f23():
    """F-23's stub world, under the name its fake sources look up."""
    return load("f23_world", F23_WORLD)


def standin_module():
    return load("library_standin", STANDIN)


# --- the teachers ---------------------------------------------------------------------------


def _teacher(W: Any, tid: str, photos: list, aliases=()) -> Any:
    name, born, died, qid = TEACHERS[tid]
    return W.TeacherSpec(tid, name, born, died, photos, aliases=list(aliases), wikidata_qid=qid)


def main_teachers() -> list:
    """The main world: four teachers with candidates, two without.

    - `charles-fillmore`: four photographs, `cf-p18` (Commons, P18, 1900), `cf-1920` (LoC),
      `cf-1935` (Wellcome, CC BY) and `cf-1905` (LoC, only 5 years from the P18 one, so left
      out): three portraits, his slots full;
    - `emma-curtis-hopkins`: `eh-p18` (Commons, P18, c. 1890) and `eh-1910` (LoC): two portraits;
    - `ernest-holmes`: `eo-p18` (Commons, P18, 1925), `eo-1950` (LoC) and `eo-1912` (Wellcome,
      CC BY): three portraits;
    - `nona-brooks`: one photograph in two copies, `nb-p18` (Commons, P18, 1920) and `nb-copy`
      (LoC, the same picture at 0.8 of its size): one portrait;
    - `malinda-cramer`: only a refused file (`refused_candidate`, added after the build);
    - `annie-rix-militz`: nothing found.
    """
    W = f23()
    C, P = W.CopySpec, W.PhotoSpec
    pd = {"source": "commons", "licence": "public_domain", "matched_by": "wikidata_p18"}
    return [
        _teacher(W, FILLMORE, [
            P("cf-p18", [C("cf-p18", date="1900", **pd)]),
            P("cf-1920", [C("cf-1920", date="1920")]),
            P("cf-1935", [C("cf-1935", source="wellcome", licence="cc_by", date="1935")]),
            P("cf-1905", [C("cf-1905", date="1905")]),
        ], aliases=["Charles Sherlock Fillmore"]),
        _teacher(W, HOPKINS, [
            P("eh-p18", [C("eh-p18", date="c. 1890", **pd)]),
            P("eh-1910", [C("eh-1910", date="1910")]),
        ]),
        _teacher(W, HOLMES, [
            P("eo-p18", [C("eo-p18", date="1925", **pd)]),
            P("eo-1950", [C("eo-1950", date="1950")]),
            P("eo-1912", [C("eo-1912", source="wellcome", licence="cc_by", date="1912")]),
        ]),
        _teacher(W, BROOKS, [
            P("nb-p18", [C("nb-p18", date="1920", **pd), C("nb-copy", date="1920", scale=0.8)]),
        ]),
        _teacher(W, CRAMER, []),
        _teacher(W, MILITZ, []),
    ]


def cap_teachers(cap: Exception) -> list:
    """The cap world: `nona-brooks` with `nb-p18` (Commons, P18, 1900) and `nb-1930` (LoC),
    whose first draft check raises `cap` (then passes); the five others find nothing."""
    W = f23()
    C, P = W.CopySpec, W.PhotoSpec
    return [
        _teacher(W, BROOKS, [
            P("nb-p18", [C("nb-p18", source="commons", licence="public_domain",
                           matched_by="wikidata_p18", date="1900")]),
            P("nb-1930", [C("nb-1930", date="1930", drafts=[cap, "pass"])]),
        ]),
        *(_teacher(W, t, []) for t in (FILLMORE, HOPKINS, HOLMES, CRAMER, MILITZ)),
    ]


def refused_candidate() -> Any:
    """A file a source found for Malinda Cramer whose rights the classifier refused (F-07,
    F-09's shape: no licence, kind, tier or credit). It's logged and never a candidate."""
    from portraits.sources.registry import FoundCandidate

    return FoundCandidate(
        source="loc",
        source_id=REFUSED_ID,
        item_url=f"https://www.loc.gov/item/{REFUSED_ID}/",
        file_url=f"https://tile.loc.gov/storage-services/service/pnp/f26/{REFUSED_ID}.jpg",
        width=600,
        height=800,
        mime="image/jpeg",
        format="jpeg",
        title="F-26 fixture: a refused file",
        creator="Unknown photographer",
        date="1890",
        verdict="refused",
        verdict_reason="F-26 fixture: rights reserved",
        matched_by="name_dates",
        matched_to="Malinda Cramer",
        match_evidence="F-26 fixture: name and dates",
        raw_record={"fixture": REFUSED_ID},
    )


# --- the network --------------------------------------------------------------------------


class RoutingTransport(httpx.BaseTransport):
    """The live client's transport: the library's host to the stand-in on loopback, everything
    else to F-23's `WorldServer`. Every request is kept in `.seen` as
    `{"url", "headers" (lower-case), "route" ("standin" | "world")}`."""

    def __init__(self, world_server: httpx.MockTransport, standin: Any) -> None:
        self.world_server = world_server
        self.standin = standin
        self.seen: list[dict] = []
        self._inner = httpx.HTTPTransport()
        self._lock = threading.Lock()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        headers = {k.lower(): v for k, v in request.headers.items()}
        route = "standin" if request.url.host == LIBRARY_HOST else "world"
        with self._lock:
            self.seen.append({"url": url, "headers": headers, "route": route})
        if route == "world":
            return self.world_server.handle_request(request)
        port = urlsplit(self.standin.url).port
        target = request.url.copy_with(scheme="http", host="127.0.0.1", port=port)
        forwarded = httpx.Request(request.method, target, headers=request.headers,
                                  content=request.read())
        response = self._inner.handle_request(forwarded)
        response.read()
        return httpx.Response(response.status_code, headers=response.headers,
                              content=response.content)

    def close(self) -> None:
        self._inner.close()


class RoutedHttp:
    """`ctx.http`: GETs to GitHub and Wikidata through the replay client, everything else
    through the live client. Every call is kept in `.calls` as
    `{"method", "url", "headers" (lower-case), "route" ("replay" | "live")}`."""

    def __init__(self, live: Any, replay: Any) -> None:
        self.live = live
        self.replay = replay
        self.calls: list[dict] = []

    def _pick(self, method: str, url: Any, headers: Any) -> Any:
        host = (urlsplit(str(url)).hostname or "").lower()
        route = "replay" if host in REPLAY_HOSTS else "live"
        self.calls.append({"method": method, "url": str(url), "route": route,
                           "headers": {str(k).lower(): str(v)
                                       for k, v in dict(headers or {}).items()}})
        return self.replay if route == "replay" else self.live

    def get(self, url, *args, **kw):
        return self._pick("get", url, kw.get("headers")).get(url, *args, **kw)

    def get_json(self, url, *args, **kw):
        return self._pick("get_json", url, kw.get("headers")).get_json(url, *args, **kw)

    def post_json(self, url, *args, **kw):
        return self._pick("post_json", url, kw.get("headers")).post_json(url, *args, **kw)

    def post_file(self, url, *args, **kw):
        return self._pick("post_file", url, kw.get("headers")).post_file(url, *args, **kw)

    def close(self) -> None:
        self.live.close()
        self.replay.close()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.live, name)


class NoteModels:
    """`ctx.models`: `note_kind` answered `restoration`; every other step to F-23's stub."""

    ANSWER = {"kind": "restoration", "summary": "a fresh cut-out that keeps the left ear"}

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.notes: list[str] = []

    def call_json(self, request: Any) -> Any:
        if request.step == "note_kind":
            from portraits.models.client import ModelAnswer

            self.notes.append(str(request.note or request.text or ""))
            return ModelAnswer(parsed=dict(self.ANSWER), raw_text=json.dumps(self.ANSWER),
                               backend="stub", model="stub")
        return self.inner.call_json(request)

    def call_image(self, request: Any) -> Any:
        return self.inner.call_image(request)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


class _Lines(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = record.getMessage()
        except Exception:  # noqa: BLE001 - a broken log call is still kept
            text = repr((record.msg, record.args))
        if record.exc_info:
            text += "\n" + logging.Formatter().formatException(record.exc_info)
        self.lines.append(text)


# --- the scenario ---------------------------------------------------------------------------


@dataclasses.dataclass
class Scenario:
    """One end-to-end world: see the module docstring. `stage` names the step in progress,
    for `jobs`; `marks` keeps what a test needs to compare across stages."""

    tmp: Path
    world: Any
    standin: Any
    transport: RoutingTransport
    http: RoutedHttp
    models: NoteModels
    env_file: Path
    intake_dir: Path
    log: _Lines
    outputs: list[dict] = dataclasses.field(default_factory=list)
    connections: list[Any] = dataclasses.field(default_factory=list)
    jobs: list[tuple[str, str, str]] = dataclasses.field(default_factory=list)
    stage: str = "setup"
    marks: dict = dataclasses.field(default_factory=dict)
    request_checks: list[dict] = dataclasses.field(default_factory=list)

    @property
    def ctx(self) -> Any:
        return self.world.ctx

    @property
    def db(self) -> Any:
        return self.world.ctx.db

    @property
    def archive(self) -> Path:
        return Path(self.world.store.root)

    @property
    def outgoing(self) -> Path:
        return self.archive / "Outgoing"

    def env_vars(self, monkeypatch: Any) -> None:
        """Point the process at this world's secrets and settings (again, for a later test:
        each test's own setup points them elsewhere)."""
        monkeypatch.setenv("PORTRAITS_ENV_FILE", str(self.env_file))
        monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(self.tmp / "no-local-settings.toml"))
        for var in ("LIBRARY_API_URL", "PORTRAITS_DB", "PORTRAITS_ARCHIVE", "PORTRAITS_WORK"):
            monkeypatch.delenv(var, raising=False)

    def cli(self, *argv: str) -> tuple[int, dict]:
        """`portraits <argv> --json` in this process with the world's context: the exit code and
        the one JSON answer on stdout. Kept in `outputs` with stdout and stderr."""
        from portraits.cli.__main__ import main

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([*argv, "--json"], ctx_factory=lambda: self.world.ctx)
        lines = [ln for ln in out.getvalue().splitlines() if ln.strip()]
        answer = json.loads(lines[-1]) if lines else {}
        self.outputs.append({"argv": list(argv), "stage": self.stage, "code": code,
                             "stdout": out.getvalue(), "stderr": err.getvalue(),
                             "answer": answer})
        return code, answer

    # -- reading ----------------------------------------------------------------------------

    def rows(self, sql: str, params=()) -> list[dict]:
        return self.world.rows(sql, params)

    def portraits(self, teacher_id: str | None = None, statuses=None) -> list[dict]:
        rows = self.rows("SELECT * FROM portraits WHERE (? IS NULL OR teacher_id = ?)",
                         (teacher_id, teacher_id))
        if statuses is not None:
            rows = [r for r in rows if r["status"] in statuses]
        return sorted(rows, key=lambda r: (r["teacher_id"],
                                           int(r["portrait_id"].rsplit("-", 1)[1])))

    def portrait_of(self, key: str, statuses=("waiting", "approved")) -> str:
        """The portrait id made from the world's copy `key` (one, among `statuses`)."""
        found = [r["portrait_id"] for r in self.portraits(statuses=statuses)
                 if self.world.key_of_candidate(r["candidate_id"]) == key]
        assert len(found) == 1, f"portraits from {key}: {found}"
        return found[0]

    def packages(self) -> dict[str, dict]:
        """Every finished package in `Outgoing/` (a folder holding `manifest.json`), by name."""
        out = {}
        if not self.outgoing.is_dir():
            return out
        for path in sorted(self.outgoing.glob("*/*/manifest.json")):
            if path.parent.parent.name == "_answers":
                continue
            out[path.parent.name] = json.loads(path.read_text(encoding="utf-8"))
        return out

    def package_folder(self, name: str) -> Path:
        return next(p.parent for p in self.outgoing.glob(f"*/{name}/manifest.json"))

    def answers(self) -> dict[str, dict]:
        folder = self.outgoing / "_answers"
        if not folder.is_dir():
            return {}
        return {p.stem: json.loads(p.read_text(encoding="utf-8"))
                for p in sorted(folder.glob("*.json"))}

    def candidates(self) -> list[dict]:
        return self.rows("SELECT * FROM candidates ORDER BY candidate_id")

    def events_after(self, mark: str) -> list[tuple]:
        """F-23's world events since the mark `events:<mark>` was taken."""
        return self.world.events[self.marks[f"events:{mark}"]:]

    def mark_events(self, mark: str) -> None:
        self.marks[f"events:{mark}"] = len(self.world.events)

    def close(self) -> None:
        self.standin.stop()
        self.transport.close()


def make_scenario(tmp: Path, monkeypatch: Any, teachers: list, *, refused: bool = False,
                  overrides: dict | None = None) -> Scenario:
    """Build the world for `teachers` in `tmp` (see the module docstring). `monkeypatch` must
    outlive every command run in this world (its patches: the fake sources, the chain's
    stand-ins, the socket and job recorders, the log level)."""
    from portraits.config import read_env

    W = f23()
    tmp.mkdir(parents=True, exist_ok=True)
    ov = {"library.api_base": LIBRARY_BASE, "library.poll_page_size": PAGE_SIZE}
    ov.update(overrides or {})
    world = W.build(tmp, monkeypatch, teachers, overrides=ov)
    if refused:
        world.found.setdefault(CRAMER, {}).setdefault("loc", []).append(refused_candidate())

    # the teachers come from the sync; the world's stand-in run goes too
    world.ctx.db.execute("DELETE FROM teachers")
    world.ctx.db.execute("DELETE FROM runs WHERE run_id = ?", (W.RUN_ID,))
    world.ctx.db.commit()

    # the folders the run uses (marker folder, work folder)
    (tmp / "run" / "busy.d").mkdir(parents=True, exist_ok=True)
    (tmp / "work").mkdir(parents=True, exist_ok=True)

    # the secrets, outside every folder the scan reads
    secrets_dir = tmp.parent / f"{tmp.name}-secrets"
    secrets_dir.mkdir(parents=True, exist_ok=True)
    env_file = secrets_dir / "secrets.env"
    values = {"USER_AGENT_CONTACT": CONTACT, **secrets()}
    env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    env_file.chmod(0o600)
    env = read_env(env_file)

    # the library stand-in on loopback
    intake_dir = tmp / "standin-intake"
    standin = standin_module().LibraryStandin(portraits_key(), intake_dir)
    standin.start()

    from portraits.net.client import make_http_client

    settings = world.ctx.settings
    transport = RoutingTransport(world.server, standin)
    live = make_http_client(settings, env, mode="live", transport=transport, clock=world.clock,
                            cache_dir=tmp / "work" / "http-cache")
    replay = make_http_client(settings, env, mode="replay", fixture_dir=FIXTURES,
                              clock=world.clock, cache_dir=tmp / "work" / "http-cache-replay")
    http = RoutedHttp(live, replay)
    models = NoteModels(world.models)
    world.ctx = dataclasses.replace(world.ctx, env=env, http=http, models=models)

    handler = _Lines()
    logger = logging.getLogger("portraits")
    monkeypatch.setattr(logger, "level", logging.DEBUG)
    logger.addHandler(handler)

    sc = Scenario(tmp=tmp, world=world, standin=standin, transport=transport, http=http,
                  models=models, env_file=env_file, intake_dir=intake_dir, log=handler)
    sc.env_vars(monkeypatch)
    _record_sockets(monkeypatch, sc)
    _record_jobs(monkeypatch, sc)
    return sc


def finish_scenario(sc: Scenario) -> None:
    logging.getLogger("portraits").removeHandler(sc.log)
    sc.close()
    f23().forget_fakes()


def _record_sockets(monkeypatch: Any, sc: Scenario) -> None:
    current_connect = socket.socket.connect
    current_create = socket.create_connection

    def connect(self, address):
        sc.connections.append(address)
        return current_connect(self, address)

    def create_connection(address, *args, **kwargs):
        sc.connections.append(address)
        return current_create(address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "create_connection", create_connection)


def _record_jobs(monkeypatch: Any, sc: Scenario) -> None:
    teacher_mod = importlib.import_module("portraits.pipeline.jobs.teacher")
    requests_mod = importlib.import_module("portraits.pipeline.requests")
    real_teacher = teacher_mod.process_teacher
    real_request = requests_mod.handle_request

    def process_teacher(ctx, teacher_id, *args, **kwargs):
        sc.jobs.append((sc.stage, "teacher", teacher_id))
        return real_teacher(ctx, teacher_id, *args, **kwargs)

    def handle_request(ctx, request_id, *args, **kwargs):
        sc.jobs.append((sc.stage, "request", request_id))
        db = ctx.db
        sc.request_checks.append({
            "stage": sc.stage,
            "request_id": request_id,
            "status": db.execute("SELECT status FROM requests WHERE request_id = ?",
                                 (request_id,)).fetchone()[0],
            "answered": db.execute("SELECT COUNT(*) FROM changes WHERE kind = 'answered'"
                                   " AND item_id = ?", (request_id,)).fetchone()[0],
        })
        return real_request(ctx, request_id, *args, **kwargs)

    monkeypatch.setattr(teacher_mod, "process_teacher", process_teacher)
    monkeypatch.setattr(requests_mod, "handle_request", handle_request)
    try:
        request_job = importlib.import_module("portraits.pipeline.jobs.request")
    except ImportError:
        return
    if hasattr(request_job, "handle_request"):
        monkeypatch.setattr(request_job, "handle_request", handle_request)


# --- checks used by several tests -----------------------------------------------------------

NEVER_BLANK = ("source", "source_id", "item_url", "file_url", "title", "licence", "credit",
               "matched_by", "matched_to", "match_evidence", "medium")


def record_problems(manifest: dict) -> list[str]:
    """What's missing from a package's record (SRC-08, SRC-11): never-blank source fields, the
    tier, and each file's licence, credit, SHA-256, size and pixel size."""
    problems = []
    src = manifest.get("source") or {}
    for name in NEVER_BLANK:
        if not src.get(name):
            problems.append(f"source.{name} is blank")
    if src.get("licence_tier") not in (1, 2):
        problems.append(f"source.licence_tier is {src.get('licence_tier')!r}")
    files = manifest.get("files") or []
    roles = {f.get("role") for f in files}
    for role in ("original", "white-1000", "white-500", "bw-1000", "bw-500"):
        if role not in roles:
            problems.append(f"no {role} file")
    for f in files:
        for name in ("licence", "credit", "sha256"):
            if not f.get(name):
                problems.append(f"{f.get('name')}: {name} is blank")
        for name in ("bytes", "width", "height"):
            if not isinstance(f.get(name), int) or f[name] < 1:
                problems.append(f"{f.get('name')}: {name} is {f.get(name)!r}")
    return problems


def scan_texts(sc: Scenario) -> dict[str, bytes]:
    """Everything the runs produced, by where it came from: every file under the world's folder
    (archive, packages, answers, System copies, reports, work folder, caches) and the stand-in's
    intake, the database's rows, every command's stdout and stderr, and every log line."""
    found: dict[str, bytes] = {}
    for path in sorted(sc.tmp.rglob("*")):
        if path.is_file():
            found[f"file:{path.relative_to(sc.tmp)}"] = path.read_bytes()
    found["db"] = "\n".join(sc.db.iterdump()).encode("utf-8", "replace")
    for i, o in enumerate(sc.outputs):
        found[f"stdout:{i}:{' '.join(o['argv'])}"] = o["stdout"].encode("utf-8", "replace")
        found[f"stderr:{i}:{' '.join(o['argv'])}"] = o["stderr"].encode("utf-8", "replace")
    found["log:portraits"] = "\n".join(sc.log.lines).encode("utf-8", "replace")
    records = getattr(sc.ctx.log, "records", [])
    found["log:ctx"] = "\n".join(str(r) for r in records).encode("utf-8", "replace")
    return found
