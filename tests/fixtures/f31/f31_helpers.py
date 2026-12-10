"""Helpers for F-31's acceptance tests: a mock transport serving GitHub and the recorded Wikidata
responses, GitHub contents responses in GitHub's own format, a fake clock for F-06's client,
CSV editing, and table snapshots.

Every name these helpers take from other cards is here, so a ruling that renames one changes one
place: F-51's `load_settings(overrides=...)`, `read_env(path)` and the settings
`sources.library_pipeline.owner` / `.repo`; F-06's `make_http_client(settings, env, *,
mode="live", transport=..., clock=..., cache_dir=...)`.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx

FIXTURES = Path(__file__).resolve().parent
CONTACT = "f31-tests@example.invalid"
CONTENTS_PATH = "contents/collection/authors.csv"


def token() -> str:
    """A fake GitHub token, built at run time (no secret-shaped literal in the repo)."""
    return "_".join(["f31", "test", "github", "token", "0042"])


# --- GitHub's contents response --------------------------------------------------------------


def blob_sha(raw: bytes) -> str:
    """The file's git blob id, as GitHub's contents API gives it in `sha`."""
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def contents_response(raw: bytes | str, owner: str = "f31-owner",
                      repo: str = "library-pipeline") -> dict:
    """GitHub's `GET /repos/{owner}/{repo}/contents/collection/authors.csv` answer for `raw`:
    base64 content with a line break every 60 characters, as GitHub sends it."""
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    b64 = base64.b64encode(raw).decode("ascii")
    content = "\n".join(b64[i : i + 60] for i in range(0, len(b64), 60)) + "\n"
    sha = blob_sha(raw)
    api = f"https://api.github.com/repos/{owner}/{repo}"
    html = f"https://github.com/{owner}/{repo}/blob/main/collection/authors.csv"
    return {
        "name": "authors.csv",
        "path": "collection/authors.csv",
        "sha": sha,
        "size": len(raw),
        "url": f"{api}/contents/collection/authors.csv?ref=main",
        "html_url": html,
        "git_url": f"{api}/git/blobs/{sha}",
        "download_url": (
            f"https://raw.githubusercontent.com/{owner}/{repo}/main/collection/authors.csv"
        ),
        "type": "file",
        "content": content,
        "encoding": "base64",
        "_links": {
            "self": f"{api}/contents/collection/authors.csv?ref=main",
            "git": f"{api}/git/blobs/{sha}",
            "html": html,
        },
    }


# --- the transport ---------------------------------------------------------------------------


def _normalise(url: str) -> tuple:
    parts = urlsplit(str(url))
    query = tuple(sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return (parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", query)


def _body(doc: dict) -> bytes:
    if "json" in doc:
        return json.dumps(doc["json"], ensure_ascii=False).encode("utf-8")
    if "body_b64" in doc:
        return base64.b64decode(doc["body_b64"])
    return str(doc.get("body", "")).encode("utf-8")


class Unexpected(AssertionError):
    """A request the fixtures don't answer."""


class Transport(httpx.MockTransport):
    """Answers `api.github.com` with `github` (a contents dict, or `(status, dict)`), on any
    path ending in `contents/collection/authors.csv`, and `www.wikidata.org` from
    `recorded/*.json` (F-08's format), matched on the normalised URL. Everything else raises
    `Unexpected`. Every request is kept in `.requests`."""

    def __init__(self, github: dict | tuple[int, dict] | None = None):
        self.github = github
        self.wikidata: dict[tuple, dict] = {}
        for path in sorted((FIXTURES / "recorded").glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.wikidata[_normalise(doc["url"])] = doc
        self._lock = threading.Lock()
        self.requests: list[httpx.Request] = []
        self.unexpected: list[str] = []
        super().__init__(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        request.read()
        with self._lock:
            self.requests.append(request)
        host = request.url.host.lower()
        if host == "api.github.com" and request.url.path.endswith(CONTENTS_PATH):
            if self.github is None:
                raise Unexpected(f"no GitHub answer set for {request.url}")
            status, body = self.github if isinstance(self.github, tuple) else (200, self.github)
            return httpx.Response(
                status,
                headers={"content-type": "application/json; charset=utf-8"},
                content=json.dumps(body).encode("utf-8"),
            )
        if host == "www.wikidata.org":
            doc = self.wikidata.get(_normalise(str(request.url)))
            if doc is not None:
                return httpx.Response(doc["status"], headers=doc.get("headers") or {},
                                      content=_body(doc))
        with self._lock:
            self.unexpected.append(str(request.url))
        raise Unexpected(f"no fixture answers {request.method} {request.url}")

    def to(self, host: str) -> list[httpx.Request]:
        with self._lock:
            return [r for r in self.requests if r.url.host.lower() == host]

    @property
    def count(self) -> int:
        with self._lock:
            return len(self.requests)


class FakeClock:
    """A fake clock for F-06's client: `monotonic()`, `time()`, `now()` and `sleep()` move only
    through `sleep` and `advance`."""

    def __init__(self, start: datetime | None = None):
        self._start = start or datetime(2026, 12, 9, 3, 0, tzinfo=UTC)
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

    def advance(self, seconds: float) -> None:
        self.sleep(seconds)


# --- settings, secrets and the client --------------------------------------------------------


def write_env(tmp_path: Path, monkeypatch, *, with_token: bool = True) -> Path:
    """A secrets file (mode 600) with the contact and, unless told not to, the fake token;
    `PORTRAITS_ENV_FILE` points at it."""
    lines = [f"USER_AGENT_CONTACT={CONTACT}"]
    if with_token:
        lines.append(f"GITHUB_TOKEN={token()}")
    path = tmp_path / "secrets.env"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(path))
    return path


def settings(overrides: dict | None = None):
    from portraits.config import load_settings

    return load_settings(overrides=overrides) if overrides else load_settings()


def pipeline_repo(s) -> tuple[str, str]:
    return s.value("sources.library_pipeline.owner"), s.value("sources.library_pipeline.repo")


def make_client(tmp_path: Path, monkeypatch, transport: Transport, *, s=None,
                with_token: bool = True, name: str = "client"):
    """F-06's client in live mode over `transport`, with its own cache folder; returns
    `(client, settings, env)`."""
    from portraits.config import read_env
    from portraits.net.client import make_http_client

    env = read_env(write_env(tmp_path, monkeypatch, with_token=with_token))
    s = s if s is not None else settings()
    client = make_http_client(s, env, mode="live", transport=transport, clock=FakeClock(),
                              cache_dir=tmp_path / f"http-cache-{name}")
    return client, s, env


# --- CSV editing -----------------------------------------------------------------------------


def main_csv() -> str:
    return (FIXTURES / "authors_f31.csv").read_text(encoding="utf-8")


def records(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text)))


def write_csv(rows: list[list[str]]) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue()


def edit(text: str, who: str, /, **cells: str) -> str:
    """Change cells (`name` included) of the one row whose name is `who`."""
    rows = records(text)
    header = rows[0]
    hits = [r for r in rows[1:] if r[0] == who]
    assert len(hits) == 1, f"expected one row named {who!r}"
    for column, value in cells.items():
        hits[0][header.index(column)] = value
    return write_csv(rows)


def drop_row(text: str, name: str) -> str:
    rows = records(text)
    kept = [rows[0]] + [r for r in rows[1:] if r[0] != name]
    assert len(kept) == len(rows) - 1
    return write_csv(kept)


def insert_row(text: str, index: int, **cells: str) -> str:
    """Insert a row at data position `index` (0 = just under the header)."""
    rows = records(text)
    header = rows[0]
    new = [cells.get(column, "") for column in header]
    rows.insert(1 + index, new)
    return write_csv(rows)


def small_csv(*rows: dict) -> str:
    """A list with the real header and the given rows (dicts of column -> value)."""
    header = records(main_csv())[0]
    return write_csv([header] + [[r.get(c, "") for c in header] for r in rows])


# --- the database ----------------------------------------------------------------------------


def teachers(conn) -> dict[str, dict]:
    return {
        r["teacher_id"]: dict(r)
        for r in conn.execute("SELECT * FROM teachers ORDER BY teacher_id").fetchall()
    }


def table(conn, name: str) -> list[tuple]:
    return sorted(
        (tuple(r) for r in conn.execute(f"SELECT * FROM {name}").fetchall()), key=repr
    )


def snapshot(conn) -> dict[str, list[tuple]]:
    """Every table's rows (schema_migrations aside)."""
    names = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    ]
    return {n: table(conn, n) for n in sorted(names) if n != "schema_migrations"}


def add_portrait(conn, teacher_id: str) -> None:
    """A photograph, a candidate, a portrait, a file and an event for `teacher_id`, with every
    column F-04's schema names (values as in F-04's own tests)."""
    ph, cand, por = f"{teacher_id}-ph1", f"commons-{teacher_id}", f"{teacher_id}-1"
    rows = [
        ("photographs", {"photograph_id": ph, "teacher_id": teacher_id,
                         "set_aside_reason": None, "set_aside_at": None,
                         "set_aside_run_id": None, "created": "2026-12-01T02:05:00Z"}),
        ("candidates", {
            "candidate_id": cand, "teacher_id": teacher_id, "photograph_id": ph,
            "source": "commons", "source_id": "M31", "item_url": "https://commons.wikimedia.org/x",
            "file_url": "https://upload.wikimedia.org/x.jpg", "title": "x", "creator": "Unknown",
            "date": "c. 1910", "licence": "Public domain", "licence_kind": "public_domain",
            "licence_url": None, "licence_tier": 1, "credit": "Unknown, public domain",
            "matched_by": "wikidata_p18", "matched_to": "Q9900003101", "match_evidence": "P18",
            "rights_evidence": "{{PD-US-expired}}", "verdict": "tier1", "verdict_reason": "old",
            "raw_record": "{}", "preview_url": "https://upload.wikimedia.org/x-1280.jpg",
            "preview_sha256": "a" * 64, "width": 2400, "height": 3000, "format": "jpeg",
            "sha256": "b" * 64, "dhash": "f0e1d2c3b4a59687", "features": b"\x00\x01",
            "precheck": "{}", "outcome": "used", "outcome_reason": None,
            "first_seen": "2026-12-01T02:05:00Z", "last_checked": "2026-12-01T02:05:00Z"}),
        ("portraits", {
            "portrait_id": por, "teacher_id": teacher_id, "photograph_id": ph,
            "candidate_id": cand, "status": "approved", "main": 1, "replaces": None,
            "replaced_by": None, "replaces_waiting": None, "request_id": None,
            "approx_date": "{}", "best_known": "{}", "recipe_version": "0.5.0",
            "recipe_hash": "c" * 64, "attempt": 0, "enhanced_used": 1, "made_with": "{}",
            "checks": "[]", "created": "2026-12-01T02:40:00Z",
            "updated": "2026-12-01T02:40:00Z"}),
        ("files", {
            "portrait_id": por, "kind": "white-1000",
            "key": f"portraits/{teacher_id}/{por}/white-1000.png", "bytes": 1234, "width": 1000,
            "height": 1000, "format": "png", "sha256": "d" * 64, "licence": "Public domain",
            "licence_kind": "public_domain", "licence_url": None, "credit": "adapted",
            "created": "2026-12-01T02:40:00Z"}),
        ("portrait_events", {"portrait_id": por, "event": "status", "detail": "{}",
                             "actor": "library", "at": "2026-12-01T02:41:00Z"}),
    ]
    for name, row in rows:
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        conn.execute(f"INSERT INTO {name} ({cols}) VALUES ({marks})", list(row.values()))
    conn.commit()
