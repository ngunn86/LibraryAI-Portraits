"""Helpers for F-17's acceptance tests: settings and secrets in the test's folder, a fake clock,
a recording HTTP port, a recording log, a stand-in llama-server on loopback, canned answers in
llama-server's and OpenRouter's shapes, PNG makers, and rows the ledgers refer to.

Every name these helpers take from F-51 (`portraits.config`) and F-04 (`portraits.context`,
the tables of `0001_init.sql`) is in this one file, so a ruling that renames one changes one
place. Settings keys used (all fixed by F-51's locked tests): `models.local.endpoint`,
`models.local.model`, `models.retries`, `models.steps.<step>.route`,
`models.steps.<step>.cloud_model`, `models.steps.draft_check.alternate`,
`models.cloud.enabled`, `models.cloud.image_model`, `models.cloud.prices`, `models.families`,
`restore.edit_fallback.model`, `budgets.*`, `worker_card.max_minutes_per_night`.
"""

from __future__ import annotations

import base64
import copy
import http.server
import io
import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent

T0 = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC)

CONTACT = "portraits-tests@example.org"

# A pre-check-shaped answer schema (the real one is F-18's PRECHECK_SCHEMA).
SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["pass", "fail"]},
        "face_box": {
            "type": "array",
            "items": {"type": "number"},
            "minItems": 4,
            "maxItems": 4,
        },
    },
    "required": ["verdict", "face_box"],
    "additionalProperties": False,
}

GOOD = {"verdict": "pass", "face_box": [0.31, 0.18, 0.42, 0.55]}


def fake_openrouter_key() -> str:
    """A fake OpenRouter key, built at run time (no secret-shaped literal in the repo)."""
    return "-".join(["f17", "fake", "openrouter", "key", "9x4w"])


# --- settings, secrets and the context -----------------------------------------------------


def write_env_file(tmp_path: Path, monkeypatch, *, key: bool) -> Path:
    """A secrets file in the test's folder (mode 600), pointed at by PORTRAITS_ENV_FILE."""
    lines = [f"USER_AGENT_CONTACT={CONTACT}"]
    if key:
        lines.append(f"OPENROUTER_API_KEY={fake_openrouter_key()}")
    path = tmp_path / "secrets.env"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(path))
    return path


def settings_and_env(tmp_path: Path, monkeypatch, *, cloud: bool = False, overrides=None):
    """`(settings, env)` from F-51's own readers. With `cloud`, the secrets file holds the fake
    key and `models.cloud.enabled` is on."""
    from portraits.config import load_settings, read_env

    env_file = write_env_file(tmp_path, monkeypatch, key=cloud)
    ov = dict(overrides or {})
    if cloud:
        ov.setdefault("models.cloud.enabled", True)
    settings = load_settings(overrides=ov)
    return settings, read_env(env_file)


def make_ctx(settings, env, *, http, clock=None, log=None, db=None):
    from portraits.context import make_test_ctx

    parts = {"settings": settings, "env": env, "http": http, "clock": clock or FakeClock()}
    if log is not None:
        parts["log"] = log
    if db is not None:
        parts["db"] = db
    return make_test_ctx(**parts)


class SettingsProxy:
    """Real F-51 settings with some dotted names answering other values. The model client reads
    settings only through `settings.value(name)`, so this stands in for a workstation's
    settings that F-51 itself would refuse (used for the loopback check at start-up)."""

    def __init__(self, real, changed: dict):
        self._real = real
        self._changed = dict(changed)

    def value(self, name):
        if name in self._changed:
            return self._changed[name]
        return self._real.value(name)

    def __getattr__(self, name):
        return getattr(self._real, name)


# --- time ----------------------------------------------------------------------------------


class FakeClock:
    """A thread-safe fake clock (F-04's `FakeClock` shape, plus `monotonic()` and `time()` for
    F-06's client). Time moves only through `sleep` and `advance`."""

    def __init__(self, start: datetime = T0):
        self._lock = threading.Lock()
        self._start = start
        self._elapsed = 0.0
        self.sleeps: list[float] = []

    def now(self) -> datetime:
        with self._lock:
            return self._start + timedelta(seconds=self._elapsed)

    def monotonic(self) -> float:
        with self._lock:
            return 1000.0 + self._elapsed

    def time(self) -> float:
        with self._lock:
            return self._start.timestamp() + self._elapsed

    def sleep(self, seconds: float) -> None:
        with self._lock:
            self.sleeps.append(seconds)
            if seconds > 0:
                self._elapsed += seconds

    def advance(self, seconds: float) -> None:
        with self._lock:
            self._elapsed += seconds


# --- the HTTP port and the log -------------------------------------------------------------


class RecordingHttp:
    """An F-04 `HttpPort` that records every call and answers `post_json` from
    `respond(url, body, headers) -> dict` (or raises what it raises). `post_seconds` moves the
    fake clock during each `post_json`, standing in for the model's time.

    With `delegate` (a real F-06 client), calls are recorded and then passed on to it."""

    def __init__(
        self, respond=None, *, clock: FakeClock | None = None, post_seconds=0.0, delegate=None
    ):
        self._respond = respond
        self._clock = clock
        self._post_seconds = post_seconds
        self._delegate = delegate
        self.calls: list[dict] = []

    def get(self, url, *, headers=None):
        self.calls.append({"method": "GET", "url": url, "headers": dict(headers or {})})
        if self._delegate is not None:
            return self._delegate.get(url, headers=headers)
        raise AssertionError(f"unexpected GET {url}")

    def get_json(self, url):
        self.calls.append({"method": "GET", "url": url, "headers": {}})
        if self._delegate is not None:
            return self._delegate.get_json(url)
        raise AssertionError(f"unexpected GET {url}")

    def post_json(self, url, body, *, headers=None):
        # The body is copied as JSON, so what's recorded is what would go on the wire.
        self.calls.append(
            {
                "method": "POST",
                "url": url,
                "body": json.loads(json.dumps(body)),
                "headers": dict(headers or {}),
            }
        )
        if self._clock is not None and self._post_seconds:
            self._clock.advance(self._post_seconds)
        if self._delegate is not None:
            return self._delegate.post_json(url, body, headers=headers)
        return self._respond(url, body, dict(headers or {}))

    @property
    def posts(self) -> list[dict]:
        return [c for c in self.calls if c["method"] == "POST"]


class RecordingLog:
    """A log with F-04's `info`, `warning` and `error` (and `debug`, `exception`), keeping every
    line as text."""

    def __init__(self):
        self.lines: list[str] = []

    def _keep(self, msg, *args, **kw):
        text = str(msg)
        if args:
            try:
                text = text % args
            except (TypeError, ValueError):
                text = " ".join([text, *map(str, args)])
        if kw:
            text += " " + json.dumps(kw, default=str)
        self.lines.append(text)

    debug = info = warning = error = exception = critical = _keep

    def text(self) -> str:
        return "\n".join(self.lines)


# --- canned answers ------------------------------------------------------------------------


def _load(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def llama_answer(content) -> dict:
    """llama-server's chat completion with `content` (a dict is sent as its JSON text)."""
    data = copy.deepcopy(_load("llama_server_answer.json"))
    if not isinstance(content, str):
        content = json.dumps(content)
    data["choices"][0]["message"]["content"] = content
    return data


def openrouter_answer(content, *, cost: float | None = 0.0123) -> dict:
    """OpenRouter's chat completion with usage; `cost=None` leaves the cost out."""
    data = copy.deepcopy(_load("openrouter_answer.json"))
    if not isinstance(content, str):
        content = json.dumps(content)
    data["choices"][0]["message"]["content"] = content
    if cost is None:
        data["usage"].pop("cost", None)
    else:
        data["usage"]["cost"] = cost
    return data


def openrouter_image_answer(png: bytes, *, cost: float | None = 0.134) -> dict:
    data = copy.deepcopy(_load("openrouter_image_answer.json"))
    url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    data["choices"][0]["message"]["images"][0]["image_url"]["url"] = url
    if cost is None:
        data["usage"].pop("cost", None)
    else:
        data["usage"]["cost"] = cost
    return data


def image_parts(body: dict) -> list[str]:
    """Every image URL in a chat request's messages (OpenAI-style `image_url` parts)."""
    urls = []
    for message in body.get("messages", []):
        content = message.get("content")
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    iu = part.get("image_url")
                    urls.append(iu.get("url") if isinstance(iu, dict) else iu)
    return urls


def text_of(body: dict) -> str:
    """All the text parts of a chat request's messages, joined."""
    texts = []
    for message in body.get("messages", []):
        content = message.get("content")
        if isinstance(content, str):
            texts.append(content)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text":
                    texts.append(part.get("text", ""))
    return "\n".join(texts)


# --- images --------------------------------------------------------------------------------


def png(width: int = 64, height: int = 48, *, seed: int = 1, mode: str = "RGB") -> bytes:
    """An 8-bit PNG (or `mode="I;16"` for 16-bit grey) of seeded noise."""
    rng = np.random.default_rng(seed)
    if mode == "I;16":
        arr = rng.integers(0, 65535, size=(height, width), dtype=np.uint16)
        img = Image.fromarray(arr)  # 16-bit grey
    else:
        arr = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
        img = Image.fromarray(arr)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def encoded(fmt: str, width: int = 64, height: int = 48, *, seed: int = 1) -> bytes:
    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format=fmt)
    return buf.getvalue()


# --- rows the ledgers refer to (F-04's tables) ---------------------------------------------


def add_teacher(db, teacher_id: str) -> str:
    db.execute(
        "INSERT OR IGNORE INTO teachers (teacher_id, name, aliases, born, died, wikidata_qid,"
        " lcnaf_id, ids_from, dates_from, key_works, suggestion, list_row, on_list, first_seen,"
        " last_seen) VALUES (?, ?, '[]', 1850, 1930, NULL, NULL, 'list', 'list', '[]', '{}',"
        " '{}', 1, ?, ?)",
        (teacher_id, teacher_id.replace("-", " ").title(), T0.isoformat(), T0.isoformat()),
    )
    db.commit()
    return teacher_id


def add_run(db, started: datetime = T0, kind: str = "run") -> int:
    cur = db.execute(
        "INSERT INTO runs (kind, started_by, started, ended, counts, errors, stopped_by, report)"
        " VALUES (?, 'manual', ?, NULL, '{}', '[]', NULL, '{}')",
        (kind, started.isoformat()),
    )
    db.commit()
    return int(cur.lastrowid)


def count(db, table: str) -> int:
    return int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def rows(db, table: str) -> list[dict]:
    cur = db.execute(f"SELECT * FROM {table}")
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


# --- a stand-in llama-server on loopback ---------------------------------------------------


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # silence
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        server = self.server
        with server.lock:
            server.seen.append(
                {"path": self.path, "headers": dict(self.headers.items()), "body": raw}
            )
            answer = server.answers[min(len(server.seen), len(server.answers)) - 1]
        if answer == "drop":
            # Close without answering: a server that doesn't answer.
            self.close_connection = True
            try:
                self.connection.shutdown(2)
            except OSError:
                pass
            return
        body = json.dumps(answer).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class StandInLlamaServer:
    """An OpenAI-style stand-in for llama-server on 127.0.0.1, port 0 (the port it kept is
    `.port`). `answers` are served in order, the last repeating; the answer `"drop"` closes the
    connection without a response."""

    def __init__(self, answers):
        self._answers = list(answers)

    def __enter__(self):
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.daemon_threads = True
        self.httpd.seen = []
        self.httpd.answers = self._answers
        self.httpd.lock = threading.Lock()
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    @property
    def endpoint(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    @property
    def seen(self) -> list[dict]:
        with self.httpd.lock:
            return list(self.httpd.seen)

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(5)


def run_with_limit(fn, seconds: float = 30.0):
    """Run `fn()` in a thread; fail (rather than hang the suite) past `seconds` of real time."""
    box: dict = {}

    def target():
        try:
            box["value"] = fn()
        except BaseException as e:  # noqa: BLE001 - re-raised in the caller's thread
            box["error"] = e

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise AssertionError(f"call did not finish within {seconds} s")
    if "error" in box:
        raise box["error"]
    return box.get("value")
