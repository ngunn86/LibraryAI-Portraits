"""F-10's test helpers: serve the recorded loc.gov responses to F-06's client, on a fake clock.

F-08's `RecordedTransport` (tests/fixtures/f08/recorded_transport.py, same file format, same
matching), copied because F-08's and F-09's fixtures aren't merged yet, with two additions:

- each request is kept with the fake clock's time when it reached the transport (`.times`, in
  step with `.requests`), so the tests can see F-06's pacing;
- `FakeClock`, the clock F-06's tests use (tests/fixtures/f06/f06_helpers.py): time moves only
  through `sleep` and `advance`, read through `monotonic()`, `time()` or `now()`.

`RecordedTransport(folder, clock=None)` is an `httpx.MockTransport` that answers each request from
the files in `<folder>/recorded/`, matched on the normalised URL the way F-06's replay matches
(scheme and host in lower case, path as is, query parameters decoded and sorted). A request with
no recorded response raises `NoRecordedResponse` naming the URL (and is kept in `.unmatched`).

A recorded file is one JSON object: `url`, `status`, `headers`, and the body as one of `json` (an
object, written back as UTF-8 JSON), `body` (text) or `body_b64` (base64 bytes).
"""

from __future__ import annotations

import base64
import json
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx


class NoRecordedResponse(AssertionError):
    """A request the fixture has no response for: the code formed a URL the card didn't fix."""


def normalise_url(url: str) -> tuple:
    parts = urlsplit(str(url))
    query = tuple(sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return (parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", query)


def _body(doc: dict) -> bytes:
    if "json" in doc:
        return json.dumps(doc["json"], ensure_ascii=False).encode("utf-8")
    if "body_b64" in doc:
        return base64.b64decode(doc["body_b64"])
    return str(doc.get("body", "")).encode("utf-8")


class FakeClock:
    """A thread-safe fake clock (F-06's). Time moves only through `sleep` and `advance`."""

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


class RecordedTransport(httpx.MockTransport):
    def __init__(self, folder: Path, clock: FakeClock | None = None):
        self.responses: dict[tuple, dict] = {}
        for path in sorted((Path(folder) / "recorded").glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.responses[normalise_url(doc["url"])] = doc
        self.clock = clock
        self.requests: list[httpx.Request] = []
        self.times: list[float] = []
        self.unmatched: list[str] = []
        super().__init__(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.times.append(self.clock.monotonic() if self.clock else 0.0)
        doc = self.responses.get(normalise_url(str(request.url)))
        if doc is None:
            self.unmatched.append(str(request.url))
            raise NoRecordedResponse(f"no recorded response for {request.url}")
        return httpx.Response(doc["status"], headers=doc.get("headers") or {}, content=_body(doc))

    def urls(self) -> list[str]:
        return [str(r.url) for r in self.requests]


@dataclass
class Teacher:
    """The teacher fields a source reads, named as F-04's `teachers` columns (F-09's `Teacher`).
    The LoC uses `name`, `aliases`, `born`, `died` and `lcnaf_id`."""

    name: str
    aliases: list[str] = field(default_factory=list)
    born: int | None = None
    died: int | None = None
    wikidata_qid: str | None = None
    lcnaf_id: str | None = None
