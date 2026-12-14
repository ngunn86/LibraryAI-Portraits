"""F-45's test helpers: a fake library outbox on loopback, the transport that carries the tool's
requests to it, outbox items, published portraits and a snapshot of the records.

Nothing here is product code, and nothing is recorded: see this folder's README. Loaded by F-45's
acceptance tests by file path, under the module name `f45_helpers`.

- `FakeOutbox(key)`: a small HTTP server on `127.0.0.1`, bound to port 0 (the port it kept is
  `.port`), answering `GET /api/v2/portraits/outbox?after=&limit=` by "nexus portraits outbox 1":
  items oldest first by cursor, `next_cursor`, `more`; 401 `key_off` without `Bearer <key>`;
  `answer_with = (status, kind)` makes every request answer that error; a cursor in `too_old`
  answers 410 `cursor_too_old`; `ignore_after = True` serves from the oldest item whatever `after`
  says (a library repeating itself). Every request is kept in `.requests` as
  `{"path", "query" (dict), "headers" (lower-case dict)}`.
- `LibraryTransport(outbox)`: an `httpx.BaseTransport` for F-06's client. A request to the
  library's host (`LIBRARY_HOST`, https) is carried to the fake outbox on loopback; a request to
  any other host is answered from `.served` (URL -> (status, content-type, bytes)), else 404.
  Every request is kept in `.seen` as `(url, lower-case headers)`.
- `make_world(tmp_path, ...)`: F-04's test context with the settings pointing `library.api_base`
  at `LIBRARY_BASE`, the portraits key in `ctx.env`, F-06's client (live mode, the fake clock,
  its cache under the test's work folder) over the transport, F-37's temporary store under
  `tmp_path`, and the models given (F-17's stub client) or a refusing port.
- `item(n, kind, teacher_id, portrait_id, **fields)`: one outbox item in the contract's form, id
  `lib-f45-<n>` (six digits) and cursor `<n>` (six digits), so cursors sort as text.
- `publish(ctx, ...)`: a portrait published by F-24's `publish_portrait` from F-24's fixture world
  (`tests/fixtures/f24/f24_helpers.py`, read-only), then packaged by F-58's `make_packages`, as
  the library would have received it before deciding anything.
- `state(db)`: the rows of the tables a decision or request may change, for "nothing changed".
"""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx

REPO = Path(__file__).resolve().parents[3]
F24_HELPERS = REPO / "tests" / "fixtures" / "f24" / "f24_helpers.py"

LIBRARY_HOST = "library.f45.test"
LIBRARY_BASE = f"https://{LIBRARY_HOST}"
OUTBOX_PATH = "/api/v2/portraits/outbox"
CONTRACT = "nexus portraits outbox 1"

TID = "charles-fillmore"
OTHER_TID = "emma-curtis-hopkins"


def portraits_key() -> str:
    """The fake portraits key, built at run time (no secret-shaped literal in the tree)."""
    return "-".join(["f45", "test", "portraits", "key", "7c1e9a"])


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


def f24():
    return load("f24_helpers", F24_HELPERS)


# --- the fake outbox ------------------------------------------------------------------------


class FakeOutbox:
    def __init__(self, key: str) -> None:
        self.key = key
        self.items: list[dict] = []
        self.requests: list[dict] = []
        self.answer_with: tuple[int, str] | None = None
        self.too_old: set[str] = set()
        self.ignore_after = False
        self._server: ThreadingHTTPServer | None = None
        self._port: int | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # -- items --

    def add(self, *items: dict) -> None:
        with self._lock:
            self.items.extend(items)
            self.items.sort(key=lambda i: i["cursor"])

    # -- the server --

    @property
    def port(self) -> int:
        """The port the server kept; still answered after `stop()`, so a request then finds
        nobody listening there (the library not answering)."""
        assert self._port is not None, "the fake outbox was never started"
        return self._port

    def start(self) -> FakeOutbox:
        outbox = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # quiet
                pass

            def do_GET(self) -> None:  # noqa: N802
                status, body = outbox._answer(self)
                data = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=10)
            self._thread = None

    def _answer(self, handler: BaseHTTPRequestHandler) -> tuple[int, dict]:
        parts = urlsplit(handler.path)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        headers = {k.lower(): v for k, v in handler.headers.items()}
        with self._lock:
            self.requests.append({"path": parts.path, "query": query, "headers": headers})
            if parts.path != OUTBOX_PATH:
                return 404, {"kind": "invalid", "message": "no such route"}
            if headers.get("authorization") != f"Bearer {self.key}":
                return 401, {"kind": "key_off", "message": "no key, or a key switched off"}
            if self.answer_with is not None:
                status, kind = self.answer_with
                return status, {"kind": kind, "message": f"the fake outbox answers {kind}"}
            after = "" if self.ignore_after else query.get("after", "")
            if after in self.too_old:
                return 410, {"kind": "cursor_too_old", "message": "the cursor is too old"}
            try:
                limit = int(query.get("limit", "100"))
            except ValueError:
                return 400, {"kind": "invalid", "message": "bad limit", "field": "limit"}
            if not 1 <= limit <= 500:
                return 400, {"kind": "invalid", "message": "bad limit", "field": "limit"}
            waiting = [i for i in self.items if i["cursor"] > after]
            page = waiting[:limit]
            return 200, {
                "contract": CONTRACT,
                "items": page,
                "next_cursor": page[-1]["cursor"] if page else after,
                "more": len(waiting) > len(page),
            }

    # -- reading what was asked --

    def outbox_requests(self) -> list[dict]:
        with self._lock:
            return [r for r in self.requests if r["path"] == OUTBOX_PATH]


class LibraryTransport(httpx.BaseTransport):
    def __init__(self, outbox: FakeOutbox) -> None:
        self.outbox = outbox
        self.served: dict[str, tuple[int, str, bytes]] = {}
        self.seen: list[tuple[str, dict]] = []
        self._inner = httpx.HTTPTransport()

    def serve(self, url: str, body: Any, status: int = 200,
              content_type: str = "application/json") -> None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.served[url] = (status, content_type, data)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        headers = {k.lower(): v for k, v in request.headers.items()}
        self.seen.append((url, headers))
        if request.url.host == LIBRARY_HOST:
            target = request.url.copy_with(scheme="http", host="127.0.0.1",
                                           port=self.outbox.port)
            forwarded = httpx.Request(request.method, target, headers=request.headers,
                                      content=request.read())
            response = self._inner.handle_request(forwarded)
            response.read()
            return httpx.Response(response.status_code, headers=response.headers,
                                  content=response.content)
        hit = self.served.get(url)
        if hit is None:
            return httpx.Response(404, headers={"content-type": "text/plain"}, content=b"none")
        status, kind, data = hit
        return httpx.Response(status, headers={"content-type": kind}, content=data)

    def close(self) -> None:
        self._inner.close()

    def library_requests(self) -> list[tuple[str, dict]]:
        return [(u, h) for u, h in self.seen if urlsplit(u).hostname == LIBRARY_HOST]

    def other_requests(self) -> list[tuple[str, dict]]:
        return [(u, h) for u, h in self.seen if urlsplit(u).hostname != LIBRARY_HOST]


# --- the context ----------------------------------------------------------------------------


class World:
    def __init__(self, ctx: Any, outbox: FakeOutbox, transport: LibraryTransport,
                 key: str) -> None:
        self.ctx = ctx
        self.outbox = outbox
        self.transport = transport
        self.key = key

    def close(self) -> None:
        self.outbox.stop()
        self.transport.close()


def make_settings(page_size: int = 100, overrides: dict | None = None):
    from portraits.config import load_settings

    return load_settings(overrides={"library.api_base": LIBRARY_BASE,
                                    "library.poll_page_size": page_size, **(overrides or {})})


def run_overrides(tmp_path: Path) -> dict:
    """The marker folder and call marker in the test's folder, for F-25's `portraits run`."""
    busy = tmp_path / "run" / "busy.d"
    busy.mkdir(parents=True, exist_ok=True)
    return {"paths.busy_dir": str(busy), "paths.call_marker": str(tmp_path / "run" / "call-on")}


def make_ctx(tmp_path: Path, transport: httpx.BaseTransport | None, key: str | None, *,
             db: Any = None, models: Any = None, clock: Any = None, page_size: int = 100,
             overrides: dict | None = None):
    """F-04's test context for F-45 (see the module docstring)."""
    from portraits.config import Env
    from portraits.context import FakeClock, make_test_ctx
    from portraits.files import temp_archive_store
    from portraits.net.client import make_http_client

    settings = make_settings(page_size, overrides)
    env = Env.for_tests(**({"LIBRARY_PORTRAITS_KEY": key} if key else {}))
    clock = clock or FakeClock()
    parts: dict[str, Any] = dict(settings=settings, env=env, clock=clock,
                                 store=temp_archive_store(tmp_path))
    if transport is not None:
        parts["http"] = make_http_client(settings, env, transport=transport, clock=clock,
                                         cache_dir=tmp_path / "work" / "http-cache")
    if db is not None:
        parts["db"] = db
    if models is not None:
        parts["models"] = models
    return make_test_ctx(**parts)


def make_world(tmp_path: Path, *, db: Any = None, models: Any = None,
               page_size: int = 100, overrides: dict | None = None) -> World:
    key = portraits_key()
    outbox = FakeOutbox(key).start()
    transport = LibraryTransport(outbox)
    ctx = make_ctx(tmp_path, transport, key, db=db, models=models, page_size=page_size,
                   overrides=overrides)
    return World(ctx, outbox, transport, key)


# --- outbox items ---------------------------------------------------------------------------


def item_id(n: int) -> str:
    return f"lib-f45-{n:06d}"


def item(n: int, kind: str, teacher_id: str, portrait_id: str | None, **fields: Any) -> dict:
    """One outbox item; `fields` adds the kind's own (`package`, `reason`, `field`, `value`,
    `note`, `link`)."""
    return {
        "id": item_id(n),
        "cursor": f"{n:06d}",
        "at": f"2026-12-21T09:{n % 60:02d}:00Z",
        "kind": kind,
        "teacher_id": teacher_id,
        "portrait_id": portrait_id,
        "by": "admin-1",
        **fields,
    }


def approve_item(n: int, portrait_id: str, teacher_id: str = TID, version: int = 1) -> dict:
    return item(n, "approve", teacher_id, portrait_id, package=f"{portrait_id}-v{version}")


# --- published portraits --------------------------------------------------------------------

_SOURCE_IDS: dict[int, int] = {}


def publish(ctx: Any, tid: str = TID, *, kind: str = "no_known_restrictions",
            candidate_id: str | None = None, package: bool = True, **draft_changes: Any) -> str:
    """Publish one portrait of `tid` from F-24's fixture world and return its id. A new
    candidate (its own photograph) unless `candidate_id` is given; then, unless `package` is
    False, F-58's `make_packages` makes its package."""
    from portraits.pipeline.portrait import publish_portrait

    h = f24()
    if candidate_id is None:
        n = _SOURCE_IDS[id(ctx)] = _SOURCE_IDS.get(id(ctx), 0) + 1
        candidate_id = h.add_candidate(ctx.db, tid, kind, source_id=f"20046{n:05d}")
    draft = h.make_draft(tid, candidate_id, with_copy=False, **draft_changes)
    pid = publish_portrait(ctx, draft).portrait_id
    if package:
        from portraits.delivery.package import make_packages

        make_packages(ctx)
    return pid


def candidate_of(db: Any, portrait_id: str) -> str:
    return db.execute("SELECT candidate_id FROM portraits WHERE portrait_id = ?",
                      (portrait_id,)).fetchone()[0]


def photograph_of(db: Any, portrait_id: str) -> str:
    return db.execute("SELECT photograph_id FROM portraits WHERE portrait_id = ?",
                      (portrait_id,)).fetchone()[0]


# --- reading back ---------------------------------------------------------------------------


def portrait(db: Any, portrait_id: str) -> dict:
    row = db.execute("SELECT * FROM portraits WHERE portrait_id = ?", (portrait_id,)).fetchone()
    assert row is not None, f"no portrait {portrait_id}"
    return dict(row)


def status(db: Any, portrait_id: str) -> str:
    return portrait(db, portrait_id)["status"]


def mains(db: Any, teacher_id: str = TID) -> list[str]:
    return [r[0] for r in db.execute(
        "SELECT portrait_id FROM portraits WHERE teacher_id = ? AND main = 1 ORDER BY portrait_id",
        (teacher_id,))]


def library_events(db: Any, portrait_id: str) -> list[dict]:
    """The portrait's history rows written for the library's items (actor `library`)."""
    return [dict(r) for r in db.execute(
        "SELECT event, detail, actor FROM portrait_events WHERE portrait_id = ? "
        "AND actor = 'library' ORDER BY event_id", (portrait_id,))]


def record_json(ctx: Any, teacher_id: str, portrait_id: str) -> dict:
    from portraits.files import record_path

    return json.loads(ctx.store.get(record_path(teacher_id, portrait_id)).decode("utf-8"))


def stored_cursor(db: Any) -> str | None:
    row = db.execute("SELECT value FROM app_settings WHERE key = 'outbox_cursor'").fetchone()
    return None if row is None else row[0]


def answered(db: Any) -> list[str]:
    """The item ids of the `changes` entries of kind `answered`, in order."""
    return [r[0] for r in db.execute(
        "SELECT item_id FROM changes WHERE kind = 'answered' ORDER BY change_id")]


def answer_file(ctx: Any, the_item_id: str) -> dict:
    """The item's answer as F-58's `make_packages` writes it, checked against the contract."""
    from portraits.delivery.contract import check_against_contract
    from portraits.delivery.package import make_packages
    from portraits.files import answer_path

    make_packages(ctx)
    doc = json.loads(ctx.store.get(answer_path(the_item_id)).decode("utf-8"))
    assert check_against_contract("answer", doc) == [], check_against_contract("answer", doc)
    return doc


def queued_jobs(db: Any) -> list[dict]:
    return [
        {"job_id": r["job_id"], "kind": r["kind"], "params": json.loads(r["params"]),
         "priority": r["priority"]}
        for r in db.execute("SELECT * FROM jobs WHERE status = 'queued' ORDER BY job_id")
    ]


STATE_TABLES = ("portraits", "files", "photographs", "candidates", "portrait_events", "jobs")


def state(db: Any) -> dict[str, list[tuple]]:
    """Every row of the tables a decision or a request changes, sorted, for 'nothing changed'."""
    out = {}
    for table in STATE_TABLES:
        rows = db.execute(f"SELECT * FROM {table}").fetchall()  # noqa: S608 - fixed names
        out[table] = sorted((tuple(r) for r in rows), key=repr)
    return out


def store_files(ctx: Any) -> dict[str, bytes]:
    """Every file under `portraits/` in the store (the portraits' own files and records)."""
    root = Path(ctx.store.root) / "portraits"
    if not root.exists():
        return {}
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


# --- requests: the note-kind stand-in, linked sources and settling -----------------------------

F23_WORLD = REPO / "tests" / "fixtures" / "f23" / "world.py"
F57_ANSWERS = REPO / "tests" / "fixtures" / "f57" / "canned_answers.json"
FAKE_PREFIX = "f45_fake_"


def f23():
    """F-23's stub world (read-only), loaded under the name its fake sources expect."""
    return load("f23_world", F23_WORLD)


def note_answers() -> dict[str, dict]:
    """F-57's canned note-kind answers, by note, plus this card's own notes."""
    cases = json.loads(F57_ANSWERS.read_text(encoding="utf-8"))["cases"]
    out = {c["note"]: c["answer"] for c in cases}
    out["The line cuts off the left ear."] = {"kind": "restoration",
                                              "summary": "the cut-out loses the left ear"}
    out["Crop closer, the face is too small."] = {"kind": "crop",
                                                  "summary": "a closer framing of the face"}
    out["Make the white line thicker."] = {"kind": "outline", "summary": "a thicker outline"}
    return out


class NoteModels:
    """The model port for request tests: `note_kind` answered from `answers` by the request's
    note (kept in `.notes`); every other step handed to `inner` (F-23's stub client)."""

    def __init__(self, inner: Any, answers: dict[str, dict] | None = None) -> None:
        self.inner = inner
        self.answers = note_answers() if answers is None else answers
        self.notes: list[str] = []

    def call_json(self, request: Any) -> Any:
        if request.step == "note_kind":
            from portraits.models.client import ModelAnswer

            note = (request.note or "").strip()
            self.notes.append(note)
            answer = self.answers[note]
            return ModelAnswer(parsed=answer, raw_text=json.dumps(answer), backend="stub",
                               model="stub")
        return self.inner.call_json(request)

    def call_image(self, request: Any) -> Any:
        return self.inner.call_image(request)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


class Links:
    """What the fake sources' `fetch_by_id` hand back, by (source, id), and every call made."""

    def __init__(self) -> None:
        self.found: dict[tuple[str, str], Any] = {}
        self.calls: list[tuple[str, str]] = []

    def fetch(self, source: str, item_id: str) -> Any:
        key = (source, normal_id(source, item_id))
        self.calls.append(key)
        return self.found.get(key)


LINKS = Links()


def normal_id(source: str, item_id: str) -> str:
    """A Commons id as `File:<title>` with spaces (F-09's `file_title`); others as given."""
    item_id = str(item_id).strip()
    if source == "commons":
        title = item_id.replace("_", " ")
        if title.lower().startswith("file:"):
            title = title[5:].strip()
        return f"File:{title}"
    return item_id


def install_sources(monkeypatch: Any, folder: Path, names: list[str]) -> Links:
    """Register only `names` (F-11's way: `portraits.sources.registered.__path__` is a folder of
    fake modules). Each fake's `find` hands over F-23's world's candidates (when that world is
    built) and its `fetch_by_id(client, id)` answers from `LINKS`. Returns `LINKS`, emptied."""
    import textwrap

    import portraits.sources.registered as registered

    hosts = {"commons": ("upload.wikimedia.org",), "loc": ("tile.loc.gov",),
             "wellcome": ("iiif.wellcomecollection.org",)}
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / f"{FAKE_PREFIX}{name}.py").write_text(textwrap.dedent(f"""
            import sys

            from portraits.sources.registry import RegisteredSource


            def _find(client, teacher):
                world = sys.modules.get("f23_world")
                finder = getattr(world, "CURRENT", None) if world else None
                return finder.find_for({name!r}, teacher) if finder else []


            def _fetch_by_id(client, item_id):
                return sys.modules["f45_helpers"].LINKS.fetch({name!r}, item_id)


            SOURCE = RegisteredSource(name={name!r}, hosts={hosts[name]!r}, find=_find,
                                      fetch_by_id=_fetch_by_id)
            """), encoding="utf-8")
    forget_fakes()
    monkeypatch.setattr(registered, "__path__", [str(folder)])
    LINKS.found.clear()
    LINKS.calls.clear()
    return LINKS


def forget_fakes() -> None:
    for key in [k for k in sys.modules
                if k.rsplit(".", 1)[-1].startswith((FAKE_PREFIX, "f23_fake_"))]:
        sys.modules.pop(key, None)


def linked_candidate(world: Any, key: str, **changes: Any) -> Any:
    """The F-23 world's copy `key` as its source's `fetch_by_id` would hand it over for a pasted
    link: the owner's match (`matched_by` `owner_link`), rights classified from the copy's
    licence (F-23's `LICENCES`), with `changes` (e.g. a verdict) applied."""
    import dataclasses

    from portraits.sources.registry import FoundCandidate

    copy = world.copies[key]
    spec = copy.spec
    licence, licence_url, tier, verdict = f23().LICENCES[spec.licence]
    item_url = link_to(world, key)
    cand = FoundCandidate(
        source=spec.source, source_id=copy.source_id, item_url=item_url,
        file_url=copy.file_url, width=copy.w, height=copy.h, mime="image/png", format="png",
        preview_url=copy.preview_url, title=f"F-45 linked copy {key}",
        creator="Unknown photographer", date=spec.date, verdict=verdict,
        verdict_reason="F-45 fixture", licence=licence, licence_kind=spec.licence,
        licence_tier=tier, licence_url=licence_url,
        credit=f"Unknown photographer, {spec.source}, {licence}", matched_by="owner_link",
        matched_to=item_url, match_evidence=f"owner's link: {item_url}",
        raw_record={"fixture": key},
    )
    return dataclasses.replace(cand, **changes)


def link_to(world: Any, key: str) -> str:
    """The page link an admin would paste for the world's copy `key` (SRC-04's forms)."""
    copy = world.copies[key]
    source, sid = copy.spec.source, copy.source_id
    if source == "commons":
        return "https://commons.wikimedia.org/wiki/" + sid.replace(" ", "_")
    if source == "loc":
        return f"https://www.loc.gov/item/{sid}/"
    return f"https://wellcomecollection.org/works/{sid}"


def request_jobs(db: Any, request_id: str) -> list[dict]:
    return [j for j in queued_jobs(db)
            if j["kind"] == "request" and j["params"].get("request_id") == request_id]


def settle(ctx: Any, the_item: dict) -> Any:
    """Apply one item, then handle the request job it queued (if any), as a run would: the
    item's `ApplyResult`."""
    from portraits.delivery.outbox import apply_item
    from portraits.pipeline.requests import handle_request

    result = apply_item(ctx, the_item)
    for _job in request_jobs(ctx.db, the_item["id"]):
        handle_request(ctx, the_item["id"])
    return result


def request_row(db: Any, request_id: str) -> dict:
    row = db.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
    assert row is not None, f"no requests row {request_id}"
    return dict(row)
