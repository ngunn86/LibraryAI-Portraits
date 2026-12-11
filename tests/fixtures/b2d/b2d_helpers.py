"""B2D's test helpers: serve the hand-made responses in `recorded/` (F-08's format) to F-06's
client on a fake clock, with per-test overrides.

`Transport(overrides=None)` is an `httpx.MockTransport` answering each request from
`recorded/*.json`, matched on the normalised URL (scheme and host in lower case, path as is,
query parameters decoded and sorted, as F-06's replay matches). `overrides` maps a URL to a
replacement document (`{"status", "json"}`), so a test can vary one response without a file per
variant. A request with no response raises `Unexpected` (kept in `.unexpected`).

`make_client(tmp_path, transport)` is F-06's `make_http_client(load_settings(), read_env(...),
mode="live", transport=..., clock=FakeClock(), cache_dir=<tmp_path>/http-cache)`.
"""

from __future__ import annotations

import copy
import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx

FIXTURES = Path(__file__).resolve().parent
CONTACT = "b2d-tests@example.invalid"


def normalise_url(url: str) -> tuple:
    parts = urlsplit(str(url))
    query = tuple(sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return (parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", query)


def load(url: str) -> dict:
    """A deep copy of the recorded document for `url` (to build an override from)."""
    for path in sorted((FIXTURES / "recorded").glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if normalise_url(doc["url"]) == normalise_url(url):
            return copy.deepcopy(doc)
    raise KeyError(url)


class Unexpected(AssertionError):
    """A request the fixtures don't answer."""


class Transport(httpx.MockTransport):
    def __init__(self, overrides: dict[str, dict] | None = None):
        self.responses: dict[tuple, dict] = {}
        for path in sorted((FIXTURES / "recorded").glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.responses[normalise_url(doc["url"])] = doc
        for url, doc in (overrides or {}).items():
            self.responses[normalise_url(url)] = {"url": url, **doc}
        self._lock = threading.Lock()
        self.requests: list[httpx.Request] = []
        self.unexpected: list[str] = []
        super().__init__(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        with self._lock:
            self.requests.append(request)
        doc = self.responses.get(normalise_url(str(request.url)))
        if doc is None:
            with self._lock:
                self.unexpected.append(str(request.url))
            raise Unexpected(f"no fixture answers {request.method} {request.url}")
        body = json.dumps(doc.get("json"), ensure_ascii=False).encode("utf-8")
        headers = doc.get("headers") or {"content-type": "application/json; charset=utf-8"}
        return httpx.Response(doc["status"], headers=headers, content=body)

    def urls(self) -> list[str]:
        with self._lock:
            return [str(r.url) for r in self.requests]


class FakeClock:
    """Time moves only through `sleep` (so LoC's pacing costs no real time)."""

    def __init__(self):
        self._start = datetime(2026, 12, 10, 2, 0, tzinfo=UTC)
        self._elapsed = 0.0
        self._lock = threading.Lock()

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
            self._elapsed += max(seconds, 0)


def make_client(tmp_path: Path, transport: Transport):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "b2d.env"
    env_file.write_text(f"USER_AGENT_CONTACT={CONTACT}\n", encoding="utf-8")
    env_file.chmod(0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=transport,
        clock=FakeClock(),
        cache_dir=tmp_path / "http-cache",
    )
