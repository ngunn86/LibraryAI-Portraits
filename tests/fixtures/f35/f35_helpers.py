"""Helpers for F-35's acceptance tests: a mock transport serving the hand-made Wikidata and
id.loc.gov responses, a fake clock for F-06's client, teacher rows and table snapshots.

Every name these helpers take from other cards is here, so a ruling that renames one changes one
place: F-51's `load_settings()` and `read_env(path)`; F-06's `make_http_client(settings, env, *,
mode="live", transport=..., clock=..., cache_dir=...)`; F-04's `open_test_db(path)` and the
`teachers` table's columns.
"""

from __future__ import annotations

import base64
import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx

FIXTURES = Path(__file__).resolve().parent
CONTACT = "f35-tests@example.invalid"
HOSTS = ("www.wikidata.org", "id.loc.gov")


# --- the transport ---------------------------------------------------------------------------


def normalise_url(url: str) -> tuple:
    """Scheme and host in lower case, path as is, query parameters decoded and sorted."""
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
    """A request the fixtures don't answer: the code formed a URL the tests didn't fix."""


class Transport(httpx.MockTransport):
    """Answers every request from `recorded/*.json` (F-08's format: `url`, `status`, `headers`,
    `json`), matched on the normalised URL; anything else raises `Unexpected` and is kept in
    `.unexpected`. Every request is kept in `.requests`."""

    def __init__(self):
        self.responses: dict[tuple, dict] = {}
        for path in sorted((FIXTURES / "recorded").glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.responses[normalise_url(doc["url"])] = doc
        self._lock = threading.Lock()
        self.requests: list[httpx.Request] = []
        self.unexpected: list[str] = []
        super().__init__(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        request.read()
        with self._lock:
            self.requests.append(request)
        doc = self.responses.get(normalise_url(str(request.url)))
        if doc is None:
            with self._lock:
                self.unexpected.append(str(request.url))
            raise Unexpected(f"no fixture answers {request.method} {request.url}")
        return httpx.Response(doc["status"], headers=doc.get("headers") or {}, content=_body(doc))

    def urls(self) -> list[str]:
        with self._lock:
            return [str(r.url) for r in self.requests]

    def to(self, host: str) -> list[httpx.Request]:
        with self._lock:
            return [r for r in self.requests if r.url.host.lower() == host]

    def params(self) -> list[dict[str, str]]:
        """Each request's query parameters, decoded."""
        with self._lock:
            return [dict(parse_qsl(r.url.query.decode("ascii"), keep_blank_values=True))
                    for r in self.requests]

    @property
    def count(self) -> int:
        with self._lock:
            return len(self.requests)


class FakeClock:
    """A fake clock for F-06's client: `monotonic()`, `time()`, `now()` and `sleep()` move only
    through `sleep` (so LoC's pacing costs no real time)."""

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


def make_client(tmp_path: Path, transport: Transport, *, name: str = "client"):
    """F-06's client in live mode over `transport`, with a fake clock and its own cache folder
    (a new `name` gives an empty cache, so repeated requests reach the transport)."""
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / f"{name}.env"
    env_file.write_text(f"USER_AGENT_CONTACT={CONTACT}\n", encoding="utf-8")
    env_file.chmod(0o600)
    return make_http_client(load_settings(), read_env(env_file), mode="live",
                            transport=transport, clock=FakeClock(),
                            cache_dir=tmp_path / f"http-cache-{name}")


# --- the database ----------------------------------------------------------------------------


def open_db(path: Path):
    from portraits.db.store import open_test_db

    return open_test_db(path)


def insert_teacher(conn, teacher_id: str, name: str, *, aliases: list[str] | None = None,
                   born: int | None = None, died: int | None = None,
                   wikidata_qid: str | None = None, lcnaf_id: str | None = None,
                   key_works: list[str] | None = None) -> None:
    """A teacher as F-31's sync stores one read from the list (`ids_from` and `dates_from`
    `list` when the list gave an id or a year, else `none`)."""
    row = {
        "teacher_id": teacher_id,
        "name": name,
        "aliases": json.dumps(aliases or []),
        "born": born,
        "died": died,
        "wikidata_qid": wikidata_qid,
        "lcnaf_id": lcnaf_id,
        "ids_from": "list" if (wikidata_qid or lcnaf_id) else "none",
        "dates_from": "list" if (born or died) else "none",
        "key_works": json.dumps(key_works or []),
        "suggestion": None,
        "list_row": json.dumps({"row": 2, "commit": "5" * 40}),
        "on_list": 1,
        "first_seen": "2026-12-08T03:00:00+00:00",
        "last_seen": "2026-12-08T03:00:00+00:00",
    }
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO teachers ({cols}) VALUES ({marks})", list(row.values()))
    conn.commit()


def teacher(conn, teacher_id: str) -> dict:
    row = conn.execute("SELECT * FROM teachers WHERE teacher_id = ?", (teacher_id,)).fetchone()
    assert row is not None, teacher_id
    return dict(row)


def suggestion(conn, teacher_id: str) -> dict | None:
    raw = teacher(conn, teacher_id)["suggestion"]
    return None if raw is None else json.loads(raw)


def table(conn, name: str) -> list[tuple]:
    return sorted((tuple(r) for r in conn.execute(f"SELECT * FROM {name}").fetchall()), key=repr)


def snapshot(conn) -> dict[str, list[tuple]]:
    """Every table's rows (schema_migrations aside)."""
    names = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    ]
    return {n: table(conn, n) for n in sorted(names) if n != "schema_migrations"}


# --- the authors list ------------------------------------------------------------------------

HEADER = ("name,aliases,dates,country,stream,tier,status,score,cited_in,key_works,notes,"
          "wikidata_qid,lcnaf_id")


def authors_csv(*rows: str) -> str:
    """`authors.csv`'s header (with D-60's optional id columns) and the given lines."""
    return "\n".join([HEADER, *rows]) + "\n"
