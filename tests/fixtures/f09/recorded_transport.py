"""F-09's test helpers: serve the recorded Wikidata and Commons responses to F-06's client, offline.

A copy of F-08's `tests/fixtures/f08/recorded_transport.py` (same file format, same matching),
with F-09's `Teacher`; F-08's fixtures aren't merged yet, so they can't be imported.

`RecordedTransport(folder)` is an `httpx.MockTransport` that answers each request from the files
in `<folder>/recorded/`, matched on the normalised URL the way F-06's replay matches (scheme and
host in lower case, path as is, query parameters decoded and sorted). A request with no recorded
response raises `NoRecordedResponse` naming the URL (and is kept in `.unmatched`); every request
seen is kept in `.requests`.

A recorded file is one JSON object: `url`, `status`, `headers`, and the body as one of `json` (an
object, written back as UTF-8 JSON), `body` (text) or `body_b64` (base64 bytes).
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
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


class RecordedTransport(httpx.MockTransport):
    def __init__(self, folder: Path):
        self.responses: dict[tuple, dict] = {}
        for path in sorted((Path(folder) / "recorded").glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.responses[normalise_url(doc["url"])] = doc
        self.requests: list[httpx.Request] = []
        self.unmatched: list[str] = []
        super().__init__(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        doc = self.responses.get(normalise_url(str(request.url)))
        if doc is None:
            self.unmatched.append(str(request.url))
            raise NoRecordedResponse(f"no recorded response for {request.url}")
        return httpx.Response(doc["status"], headers=doc.get("headers") or {}, content=_body(doc))

    def urls(self) -> list[str]:
        return [str(r.url) for r in self.requests]


@dataclass
class Teacher:
    """The teacher fields F-09 reads, named as F-04's `teachers` columns: `wikidata_qid` (the
    checked Wikidata id, or None) is the one Commons uses; the rest are for other sources."""

    name: str
    aliases: list[str] = field(default_factory=list)
    born: int | None = None
    died: int | None = None
    wikidata_qid: str | None = None
    lcnaf_id: str | None = None
