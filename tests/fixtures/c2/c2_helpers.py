"""C2's test helpers: serve hand-made responses to F-06's client on a fake clock.

`Transport(overrides=None)` is an `httpx.MockTransport` answering each request from the documents
in `tests/fixtures/b2d/recorded/` (read-only: B2D's LoC and Wellcome shapes) and
`tests/fixtures/c2/recorded/` (C2's Commons files), matched on the normalised URL (scheme and
host in lower case, path as is, query parameters decoded and sorted, as F-06's replay matches).
A document is `{"url", "status", "headers", "json"}` or, for a page that isn't JSON,
`{"url", "status", "headers", "body"}` (text). `overrides` maps a URL to a replacement document
(without `url`). A request with no response raises `Unexpected` (kept in `.unexpected`).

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

HERE = Path(__file__).resolve().parent
FOLDERS = (HERE.parent / "b2d" / "recorded", HERE / "recorded")
CONTACT = "c2-tests@example.invalid"


def normalise_url(url: str) -> tuple:
    parts = urlsplit(str(url))
    query = tuple(sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return (parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", query)


def _documents() -> dict[tuple, dict]:
    docs: dict[tuple, dict] = {}
    for folder in FOLDERS:
        for path in sorted(folder.glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            docs[normalise_url(doc["url"])] = doc
    return docs


def load(url: str) -> dict:
    """A deep copy of the document for `url` (to build an override from)."""
    doc = _documents().get(normalise_url(url))
    if doc is None:
        raise KeyError(url)
    return copy.deepcopy(doc)


class Unexpected(AssertionError):
    """A request the fixtures don't answer."""


class Transport(httpx.MockTransport):
    def __init__(self, overrides: dict[str, dict] | None = None):
        self.responses = _documents()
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
        if "json" in doc:
            body = json.dumps(doc["json"], ensure_ascii=False).encode("utf-8")
            headers = doc.get("headers") or {"content-type": "application/json; charset=utf-8"}
        else:
            body = str(doc.get("body", "")).encode("utf-8")
            headers = doc.get("headers") or {"content-type": "text/html; charset=utf-8"}
        return httpx.Response(doc["status"], headers=headers, content=body)

    def urls(self) -> list[str]:
        with self._lock:
            return [str(r.url) for r in self.requests]


class FakeClock:
    """Time moves only through `sleep` (pacing and retries cost no real time)."""

    def __init__(self):
        self._start = datetime(2026, 12, 12, 2, 0, tzinfo=UTC)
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

    env_file = tmp_path / "c2.env"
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
