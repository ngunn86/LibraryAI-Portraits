"""Helpers for F-06's acceptance tests: settings and secrets in the test's folder, a fake clock,
a recording mock transport, a stand-in model server on loopback, and a time-limited runner.

Every name these helpers take from F-51 (`portraits.config`) is in this one file, so a ruling
that renames a setting changes one place:
- `load_settings(local_file=...)` and `read_env(path)`, as F-51's card fixes them;
- the local settings file's keys `library.api_base` and `models.cloud.enabled` (fixed by F-51);
- `models.local.base_url`: the local model endpoint's address (F-51's card says "the local
  endpoint's address on loopback" without fixing the key; this is the plainest name, after the
  endpoint table in brain/spec/architecture.md, whose name for it is `local`).
"""

from __future__ import annotations

import http.server
import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

CONTACT = "portraits-tests@example.org"


def make_env_and_settings(
    tmp_path: Path,
    monkeypatch,
    *,
    model_base_url: str | None = None,
    cloud: bool = False,
    library_api: str | None = None,
):
    """Write a secrets file and (when needed) a local settings file under `tmp_path`, point
    F-51's variables at them, and return `(settings, env)` from F-51's own readers."""
    from portraits.config import load_settings, read_env

    lines = [f"USER_AGENT_CONTACT={CONTACT}"]
    if cloud:
        # Built at run time: no secret-shaped literal in the repo.
        lines.append("OPENROUTER_API_KEY=" + "-".join(["f06", "test", "openrouter", "key"]))
    env_file = tmp_path / "secrets.env"
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    env_file.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))

    toml: list[str] = []
    if library_api is not None:
        toml += ["[library]", f'api_base = "{library_api}"', ""]
    if model_base_url is not None:
        toml += ["[models.local]", f'base_url = "{model_base_url}"', ""]
    if cloud:
        toml += ["[models.cloud]", "enabled = true", ""]
    local_file = tmp_path / "local.toml"
    if toml:
        local_file.write_text("\n".join(toml), encoding="utf-8")
        monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(local_file))
        settings = load_settings(local_file=local_file)
    else:
        settings = load_settings()
    env = read_env(env_file)
    return settings, env


class FakeClock:
    """A thread-safe fake clock. Time moves only through `sleep` and `advance`.

    The client may read it through `monotonic()`, `time()` or `now()` (an aware UTC datetime);
    all three move together."""

    def __init__(self, start: datetime | None = None):
        self._lock = threading.Lock()
        self._start = start or datetime(2026, 12, 9, 2, 0, tzinfo=UTC)
        self._elapsed = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        with self._lock:
            return 1000.0 + self._elapsed

    def time(self) -> float:
        with self._lock:
            return self._start.timestamp() + self._elapsed

    def now(self) -> datetime:
        with self._lock:
            return self._start + timedelta(seconds=self._elapsed)

    def sleep(self, seconds: float) -> None:
        with self._lock:
            self.sleeps.append(seconds)
            if seconds > 0:
                self._elapsed += seconds

    def advance(self, seconds: float) -> None:
        with self._lock:
            self._elapsed += seconds

    @property
    def elapsed(self) -> float:
        with self._lock:
            return self._elapsed


class Recorder:
    """An `httpx.MockTransport` whose handler records each request (with the fake clock's time)
    and answers from `respond(request) -> httpx.Response`."""

    def __init__(self, respond, clock: FakeClock | None = None):
        self._respond = respond
        self._clock = clock
        self._lock = threading.Lock()
        self.requests: list[httpx.Request] = []
        self.times: list[float] = []
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        request.read()
        with self._lock:
            self.requests.append(request)
            self.times.append(self._clock.monotonic() if self._clock else 0.0)
        return self._respond(request)

    @property
    def urls(self) -> list[str]:
        with self._lock:
            return [str(r.url) for r in self.requests]

    @property
    def count(self) -> int:
        with self._lock:
            return len(self.requests)


def json_response(data, status: int = 200, headers: dict | None = None) -> httpx.Response:
    h = {"content-type": "application/json"}
    h.update(headers or {})
    return httpx.Response(status, headers=h, content=json.dumps(data).encode("utf-8"))


def header(resp, name: str):
    """A header of the client's `Response`, looked up without regard to case."""
    for k, v in dict(resp.headers).items():
        if k.lower() == name.lower():
            return v
    return None


def run_with_limit(fn, seconds: float = 20.0):
    """Run `fn()` in a thread and return its result; fail (rather than hang the suite) if it
    hasn't finished in `seconds` of real time, for example on a deadlock."""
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
        raise AssertionError(f"call did not finish within {seconds} s (a deadlock?)")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def wait_for(predicate, seconds: float = 5.0) -> bool:
    """Poll `predicate()` until it's true or `seconds` of real time pass."""
    done = threading.Event()
    deadline = threading.Event()
    timer = threading.Timer(seconds, deadline.set)
    timer.start()
    try:
        while not deadline.is_set():
            if predicate():
                done.set()
                break
            deadline.wait(0.01)
    finally:
        timer.cancel()
    return done.is_set()


class _ModelHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence
        pass

    def _send(self, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.server.seen.append(("GET", self.path, dict(self.headers.items()), b""))
        self._send({"object": "list", "data": [{"id": "stand-in-model"}]})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        self.server.seen.append(("POST", self.path, dict(self.headers.items()), raw))
        self._send({"choices": [{"message": {"role": "assistant", "content": '{"ok": true}'}}]})


class StandInModelServer:
    """An OpenAI-style stand-in server on 127.0.0.1, port 0 (the port it kept is `.port`)."""

    def __enter__(self):
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ModelHandler)
        self.httpd.seen = []
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    @property
    def seen(self):
        return self.httpd.seen

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(5)
