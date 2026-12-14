"""F-58's test helpers: a world of published portraits (through F-24), the library's settled items
standing in for F-45's records, and readers for what `deliver` writes under `Outgoing/`.

Nothing here is product code. Loaded by F-58's acceptance tests by file path. Portraits are
published with F-24's `publish_portrait` from F-24's own fixtures (`tests/fixtures/f24/`, read
only); the rows standing for the library's items are hand-made (see this folder's README).
Nothing reaches the network.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
_F24 = REPO / "tests" / "fixtures" / "f24" / "f24_helpers.py"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[name]
        raise
    return module


F24 = _load("f58_f24_helpers", _F24)

TID = F24.TID  # charles-fillmore
TEACHER = {
    "teacher_id": TID,
    "name": "Charles Fillmore",
    "aliases": ["Charles Sherlock Fillmore"],
    "born": 1854,
    "died": 1948,
    "wikidata_qid": "Q5076387",
    "lcnaf_id": "n50012345",
    "ids_from": "list",
    "dates_from": "list",
}
CONTRACT = "nexus portraits package 1"
ANSWER_CONTRACT = "nexus portraits answer 1"
OPTIONAL = ("original-view", "enhanced", "mask")
REQUIRED = ("original", "white-1000", "white-500", "bw-1000", "bw-500")


class Stopped(BaseException):
    """The process stopping: a BaseException, so no `except Exception` in the product catches it."""


# ---------- the world ----------


def make_ctx(tmp_path: Path, **parts):
    """F-04's test context with F-37's temporary store under `tmp_path` and a fake clock."""
    from portraits.context import FakeClock, make_test_ctx
    from portraits.files import temp_archive_store

    parts.setdefault("store", temp_archive_store(tmp_path))
    parts.setdefault("clock", FakeClock())
    return make_test_ctx(**parts)


def add_teacher(db, *, on_list: int = 1, **changes) -> None:
    """The teacher's row as F-31 keeps it, every field the manifest's `teacher` block needs."""
    t = dict(TEACHER, **changes)
    with db:
        db.execute(
            "INSERT INTO teachers (teacher_id, name, aliases, born, died, wikidata_qid, lcnaf_id,"
            " ids_from, dates_from, on_list) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (t["teacher_id"], t["name"], json.dumps(t["aliases"]), t["born"], t["died"],
             t["wikidata_qid"], t["lcnaf_id"], t["ids_from"], t["dates_from"], on_list),
        )


_serial = {"n": 0}


def publish(ctx, *, kind: str = "no_known_restrictions", with_copy: bool = True,
            **draft_changes) -> str:
    """Publish one portrait of the teacher through F-24 (its own rights-log row and photograph);
    returns its portrait id. `draft_changes` go into F-24's Draft (replaces, request_id...)."""
    from portraits.pipeline.portrait import publish_portrait

    _serial["n"] += 1
    cid = F24.add_candidate(ctx.db, TID, kind, source_id=f"f58-{_serial['n']}-{kind}")
    record = publish_portrait(ctx, F24.make_draft(TID, cid, with_copy=with_copy, **draft_changes))
    return record.portrait_id


def publish_failed(ctx) -> str:
    """A portrait whose record lacks a licence: F-24 refuses it, so it ends `failed`."""
    from portraits.pipeline.portrait import RecordRefused, publish_portrait

    _serial["n"] += 1
    cid = F24.add_candidate(ctx.db, TID, source_id=f"f58-{_serial['n']}-failed", blank="licence")
    try:
        publish_portrait(ctx, F24.make_draft(TID, cid))
    except RecordRefused as e:
        return e.portrait_id
    raise AssertionError("F-24 published a record without a licence")


def add_change(db, kind: str, *, portrait_id: str | None = None, item_id: str | None = None,
               teacher_id: str = TID, at: str = "2026-12-09T02:00:00.000000Z") -> int:
    with db:
        cur = db.execute(
            "INSERT INTO changes (kind, teacher_id, portrait_id, item_id, at) "
            "VALUES (?, ?, ?, ?, ?)",
            (kind, teacher_id, portrait_id, item_id, at),
        )
    return cur.lastrowid


def settle_request(db, item_id: str, kind: str, portrait_id: str | None, status: str, *,
                   result_portrait_id: str | None = None, refused_reason: str | None = None,
                   note: str | None = None, link: str | None = None) -> int:
    """A library request as F-45 leaves it once settled: its `requests` row, then the `changes`
    entry of kind `answered`. Returns the entry's id."""
    with db:
        db.execute(
            "INSERT INTO requests (request_id, teacher_id, portrait_id, kind, note, link, status,"
            " refused_reason, result_portrait_id, received_at, updated)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (item_id, TID, portrait_id, kind, note, link, status, refused_reason,
             result_portrait_id, "2026-12-09T01:00:00.000000Z", "2026-12-09T01:30:00.000000Z"),
        )
    return add_change(db, "answered", portrait_id=portrait_id, item_id=item_id)


def settle_conflict(db, item_id: str, kind: str, portrait_id: str | None) -> int:
    """A library decision F-45 couldn't apply: its `library_decisions` row with status
    `conflict`, then the `changes` entry of kind `answered`. Returns the entry's id."""
    with db:
        db.execute(
            "INSERT INTO library_decisions (decision_id, portrait_id, teacher_id, kind, decided_by,"
            " status, at, received_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (item_id, portrait_id, TID, kind, "admin", "conflict",
             "2026-12-09T00:30:00.000000Z", "2026-12-09T01:00:00.000000Z"),
        )
    return add_change(db, "answered", portrait_id=portrait_id, item_id=item_id)


# ---------- reading back ----------


def outgoing(ctx) -> Path:
    return Path(ctx.store.root) / "Outgoing"


def package_dir(ctx, package: str, tid: str = TID) -> Path:
    return outgoing(ctx) / tid / package


def answer_file(ctx, item_id: str) -> Path:
    return outgoing(ctx) / "_answers" / f"{item_id}.json"


def manifest(ctx, package: str) -> dict:
    return json.loads((package_dir(ctx, package) / "manifest.json").read_text(encoding="utf-8"))


def snapshot(folder: Path) -> dict[str, tuple[str, int]]:
    """Every file under `folder`: relative path -> (SHA-256, mtime in ns)."""
    if not folder.exists():
        return {}
    return {
        p.relative_to(folder).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(),
                                           p.stat().st_mtime_ns)
        for p in sorted(folder.rglob("*")) if p.is_file()
    }


def cursor(db) -> int | None:
    row = db.execute("SELECT value FROM app_settings WHERE key = 'deliver_cursor'").fetchone()
    return None if row is None or row[0] is None else int(row[0])


def count(db, sql: str, *args) -> int:
    return db.execute(sql, args).fetchone()[0]


def get(entry, key: str):
    """A report entry's field, whether the entry is a dict or a dataclass."""
    return entry[key] if isinstance(entry, dict) else getattr(entry, key)


def keys_anywhere(doc) -> set[str]:
    """Every key in a JSON document, at any depth."""
    out: set[str] = set()
    if isinstance(doc, dict):
        for k, v in doc.items():
            out.add(k)
            out |= keys_anywhere(v)
    elif isinstance(doc, list):
        for v in doc:
            out |= keys_anywhere(v)
    return out


class RecordingStore:
    """Wraps F-37's store: records every `put` path in order; with `stop_on`, raises `Stopped`
    instead of writing when a put's path ends with it."""

    def __init__(self, real, stop_on: str | None = None) -> None:
        self._real = real
        self._stop_on = stop_on
        self.puts: list[str] = []

    def put(self, rel_path: str, data: bytes):
        if self._stop_on is not None and rel_path.endswith(self._stop_on):
            raise Stopped(rel_path)
        self.puts.append(rel_path)
        return self._real.put(rel_path, data)

    def __getattr__(self, name):
        return getattr(self._real, name)
