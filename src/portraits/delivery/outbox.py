"""The library's outbox (OUT-16): poll it, and apply each decision or request once (IN-06..IN-08).

The library never calls the tool: `poll_outbox` asks `GET <library.api_base>/api/v2/portraits/
outbox` with the portraits key, page by page, and settles each item with `apply_item`'s rules.
An item is stored under the library's id, checked and acted on in one transaction, and the
cursor moves in the transaction of the last item of the page it covers, so a stop never skips an
item and a repeat changes nothing. Requests are only queued here (a priority `request` job);
the run does their work (`pipeline/requests.py`).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote, urlencode, urlsplit

import httpx

from portraits.db.store import utc_iso, write_transaction
from portraits.delivery.contract import check_against_contract
from portraits.files import ITEM_ID, PORTRAIT_ID, TEACHER_ID
from portraits.net.client import HostNotAllowedError, TooManyRedirectsError
from portraits.pipeline.portrait import write_record_json

__all__ = [
    "CURSOR_KEY",
    "ApplyResult",
    "PollReport",
    "apply_item",
    "parse_link",
    "poll_outbox",
]

CURSOR_KEY = "outbox_cursor"
OUTBOX_PATH = "/api/v2/portraits/outbox"
OUTBOX_CONTRACT = "nexus portraits outbox 1"
KEY_NAME = "LIBRARY_PORTRAITS_KEY"
DECISIONS = ("approve", "turn_down", "set_main", "correct")
REQUESTS = ("try_again", "another_original", "try_link")
REQUEST_KIND = "request"  # the job kind (pipeline/jobs/request.py)
REQUEST_PRIORITY = 10  # above a teacher job's 0 (RUN-02)
LIVE = ("waiting", "approved")
SETTLED = ("done", "refused", "conflict")
_REQUIRED = re.compile(r"'([^']+)' is a required property")
_NOT_ALLOWED = re.compile(r"'([^']+)' (?:was|were) unexpected|should not be valid")


@dataclass
class ApplyResult:
    """What one item came to: `outcome` is `applied`, `queued`, `refused`, `conflict`,
    `duplicate` or `invalid`; `detail` says why in plain words; `field` names an invalid
    item's failing field."""

    item_id: str | None
    kind: str | None
    outcome: str
    detail: str | None = None
    field: str | None = None


@dataclass
class PollReport:
    """What one poll did; `dataclasses.asdict` is the `poll` command's JSON `result`.

    `settled` lists each item newly settled (`item_id`, `kind`, `outcome`), for the run's report."""

    applied: int = 0
    duplicates: int = 0
    conflicts: int = 0
    invalid: list[dict] = field(default_factory=list)
    cursor: str | None = None
    error: str | None = None
    settled: list[dict] = field(default_factory=list)


# --- links (SRC-04): read without fetching the page -------------------------------------------

_LOC_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_WELLCOME_ID = re.compile(r"[A-Za-z0-9]+")


def _commons_title(name: str) -> str | None:
    title = unquote(name).replace("_", " ").strip()
    return f"File:{title}" if title and "/" not in title else None


def parse_link(link: str) -> tuple[str, str] | None:
    """`(source, id)` for a link in one of SRC-04's forms, else None. Nothing is fetched."""
    try:
        parts = urlsplit(str(link).strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    segs = [s for s in parts.path.split("/") if s]
    if host == "commons.wikimedia.org":
        if len(segs) == 2 and segs[0] == "wiki" and unquote(segs[1])[:5].lower() == "file:":
            title = _commons_title(unquote(segs[1])[5:])
            return ("commons", title) if title else None
        return None
    if host == "upload.wikimedia.org":
        # /wikipedia/commons/<a>/<ab>/<title>, or a thumbnail:
        # /wikipedia/commons/thumb/<a>/<ab>/<title>/<width>px-<title>
        if segs[:2] != ["wikipedia", "commons"]:
            return None
        rest = segs[2:]
        if rest[:1] == ["thumb"]:
            rest = rest[1:4]
        if len(rest) != 3:
            return None
        title = _commons_title(rest[2])
        return ("commons", title) if title else None
    if host in ("loc.gov", "www.loc.gov"):
        if segs[:1] == ["pictures"]:
            segs = segs[1:]
            if segs[:1] != ["item"]:
                return None
        if len(segs) == 2 and segs[0] in ("item", "resource") and _LOC_ID.fullmatch(segs[1]):
            return ("loc", segs[1])
        return None
    if host in ("wellcomecollection.org", "api.wellcomecollection.org"):
        if host.startswith("api.") and segs[:2] == ["catalogue", "v2"]:
            segs = segs[2:]
        if len(segs) == 2 and segs[0] == "works" and _WELLCOME_ID.fullmatch(segs[1]):
            return ("wellcome", segs[1])
        return None
    return None


# --- checking one item -----------------------------------------------------------------------


def _invalid_field(item: Any) -> tuple[str, str] | None:
    """`(field, message)` for an item that fails the outbox contract, else None."""
    if not isinstance(item, dict):
        return "item", "not an object"
    page = {"contract": OUTBOX_CONTRACT, "items": [item],
            "next_cursor": item.get("cursor") if isinstance(item.get("cursor"), str) else "",
            "more": False}
    problems = check_against_contract("outbox", page)
    if not problems:
        return None
    where, _, message = problems[0].partition(": ")
    parts = where.split("/")
    if parts[:2] == ["items", "0"]:
        parts = parts[2:]
    elif parts[:1] == ["items"] and len(parts) > 2:  # a cross-field rule: items/<id>/<field>
        parts = parts[2:]
    name = "/".join(parts)
    if not name:
        found = _REQUIRED.search(message) or _NOT_ALLOWED.search(message)
        name = found.group(1) if found and found.lastindex else "item"
    return name, message or problems[0]


def _answerable(item: dict) -> bool:
    """Whether an answer naming this item would pass "nexus portraits answer 1"."""
    pid = item.get("portrait_id")
    tid = item.get("teacher_id")
    return (
        isinstance(item.get("id"), str) and ITEM_ID.fullmatch(item["id"]) is not None
        and item.get("kind") in DECISIONS + REQUESTS
        and isinstance(tid, str) and TEACHER_ID.fullmatch(tid) is not None
        and (pid is None or (isinstance(pid, str) and PORTRAIT_ID.fullmatch(pid) is not None
                             and pid.startswith(tid + "-") and pid[len(tid) + 1:].isdigit()))
    )


def _same(stored: str | None, item: dict) -> bool:
    """Whether the stored item is this one (the cursor aside: the library may renumber)."""
    try:
        first = json.loads(stored or "null")
    except ValueError:
        return False
    first = first.get("item") if isinstance(first, dict) else None
    if not isinstance(first, dict):
        return False
    return ({k: v for k, v in first.items() if k != "cursor"}
            == {k: v for k, v in item.items() if k != "cursor"})


# --- the records -----------------------------------------------------------------------------


class _Tx:
    """One item's transaction: the connection, the time, and the portraits whose record.json
    is rewritten once it commits."""

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx
        self.db = ctx.db
        self.now = utc_iso(ctx.clock.now())
        self.rewrite: list[str] = []

    def event(self, portrait_id: str, event: str, detail: str, actor: str = "library") -> None:
        self.db.execute(
            "INSERT INTO portrait_events (portrait_id, event, detail, actor, at)"
            " VALUES (?, ?, ?, ?, ?)", (portrait_id, event, detail, actor, self.now))
        if portrait_id not in self.rewrite:
            self.rewrite.append(portrait_id)

    def set(self, portrait_id: str, **values: Any) -> None:
        sets = ", ".join(f"{k} = ?" for k in values)
        self.db.execute(f"UPDATE portraits SET {sets}, updated = ? WHERE portrait_id = ?",
                        (*values.values(), self.now, portrait_id))

    def answered(self, item_id: str, teacher_id: str | None, portrait_id: str | None) -> None:
        """The item's answer, for F-58 to write (OUT-15)."""
        self.db.execute(
            "INSERT INTO changes (kind, teacher_id, portrait_id, item_id, at)"
            " VALUES ('answered', ?, ?, ?, ?)", (teacher_id, portrait_id, item_id, self.now))


def _store_decision(tx: _Tx, item: dict, status: str, payload: dict) -> None:
    value = item.get("value")
    tx.db.execute(
        "INSERT INTO library_decisions (decision_id, portrait_id, teacher_id, kind, reason, note,"
        " field, value, decided_by, payload, status, at, received_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (item["id"], item.get("portrait_id"), item.get("teacher_id"), str(item.get("kind")),
         item.get("reason"), item.get("note"), item.get("field"),
         None if "value" not in item else json.dumps(value), item.get("by"),
         json.dumps(payload, sort_keys=True, default=str), status, item.get("at"), tx.now))


def _store_request(tx: _Tx, item: dict, status: str, payload: dict,
                   refused_reason: str | None = None) -> None:
    tx.db.execute(
        "INSERT INTO requests (request_id, teacher_id, portrait_id, kind, note, link, status,"
        " refused_reason, payload, received_at, updated)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (item["id"], item.get("teacher_id"), item.get("portrait_id"), item["kind"],
         item.get("note"), item.get("link"), status, refused_reason,
         json.dumps(payload, sort_keys=True, default=str), tx.now, tx.now))


def _portrait(db: Any, portrait_id: str | None) -> Any:
    if portrait_id is None:
        return None
    return db.execute("SELECT * FROM portraits WHERE portrait_id = ?", (portrait_id,)).fetchone()


def _teacher_known(db: Any, teacher_id: str) -> bool:
    return db.execute("SELECT 1 FROM teachers WHERE teacher_id = ?",
                      (teacher_id,)).fetchone() is not None


def set_aside_photograph(tx: _Tx, portrait: Any, reason: str) -> None:
    """The portrait's photograph set aside (PIP-11, PIP-17), with its copy's rights-log row, in
    the caller's transaction (F-23's `record_failure`, which commits on its own, done here)."""
    if portrait["photograph_id"] is None:
        return
    tx.db.execute(
        "UPDATE photographs SET set_aside_reason = ?, set_aside_at = ?, set_aside_run_id = ?"
        " WHERE photograph_id = ? AND set_aside_reason IS NULL",
        (reason, tx.now, getattr(tx.ctx, "run_id", None), portrait["photograph_id"]))
    if portrait["candidate_id"] is not None:
        tx.db.execute("UPDATE candidates SET outcome = 'set_aside', outcome_reason = ?"
                      " WHERE candidate_id = ?", (reason, portrait["candidate_id"]))


def turn_down(tx: _Tx, portrait: Any, reason: str, event: str, detail: str) -> None:
    """`turned_down`, `main` cleared, the photograph set aside, and a history row."""
    tx.set(portrait["portrait_id"], status="turned_down", main=0)
    set_aside_photograph(tx, portrait, f"turned down by the library ({reason})")
    tx.event(portrait["portrait_id"], event, detail)


# --- decisions (IN-07) -----------------------------------------------------------------------


def _decision_conflict(tx: _Tx, item: dict) -> str | None:
    """Why the decision can't apply in the portrait's state, or None."""
    db = tx.db
    if not _teacher_known(db, item["teacher_id"]):
        return f"no teacher {item['teacher_id']}"
    p = _portrait(db, item["portrait_id"])
    if p is None or p["teacher_id"] != item["teacher_id"]:
        return f"no portrait {item['portrait_id']} of {item['teacher_id']}"
    kind, status = item["kind"], p["status"]
    if kind == "approve":
        if status != "waiting":
            return f"approve on a {status} portrait"
        named, version = item["package"].rsplit("-v", 1)
        if named != p["portrait_id"]:
            return f"approve names {item['package']}, not one of {p['portrait_id']}'s packages"
        newest = db.execute("SELECT MAX(version) FROM packages WHERE kind = 'package'"
                            " AND portrait_id = ?", (p["portrait_id"],)).fetchone()[0]
        if newest is None:
            return f"approve names {item['package']}, but no package of it was sent"
        if int(version) != newest:  # an approve is only of the newest version sent (5.16)
            return f"approve names {item['package']}, but the newest sent is v{newest}"
    elif kind == "set_main" and status != "approved":
        return f"set_main on a {status} portrait"
    elif kind in ("turn_down", "correct") and status not in LIVE:
        return f"{kind} on a {status} portrait"
    return None


def _apply_decision(tx: _Tx, item: dict) -> None:
    db, kind, iid = tx.db, item["kind"], item["id"]
    p = _portrait(db, item["portrait_id"])
    pid = p["portrait_id"]
    if kind == "approve":
        tx.set(pid, status="approved")
        tx.event(pid, "approve", f"{iid}; package {item['package']}")
        old = _portrait(db, p["replaces"])
        if old is not None and old["status"] == "approved":  # the swap (PIP-17, D-61)
            tx.set(old["portrait_id"], status="replaced", replaced_by=pid, main=0)
            tx.event(old["portrait_id"], "replaced", f"{iid}; replaced by {pid}")
            if old["main"]:
                tx.set(pid, main=1)
    elif kind == "turn_down":
        turn_down(tx, p, item["reason"], "turn_down", f"{iid}; reason {item['reason']}")
    elif kind == "set_main":
        before = [r[0] for r in db.execute(
            "SELECT portrait_id FROM portraits WHERE teacher_id = ? AND main = 1"
            " AND portrait_id != ?", (p["teacher_id"], pid))]
        for other in before:
            tx.set(other, main=0)
            tx.event(other, "main_unset", f"{iid}; main passed to {pid}")
        tx.set(pid, main=1)
        tx.event(pid, "set_main", iid)
    elif kind == "correct":
        value = item["value"]
        if item["field"] == "approx_date":
            stored = {"value": value, "precision": "unknown" if value is None else "year",
                      "from": "library"}
            tx.set(pid, approx_date=json.dumps(stored))
        else:
            tx.set(pid, best_known=json.dumps({"value": bool(value), "from": "library"}))
        tx.event(pid, "correct", f"{iid}; {item['field']} = {json.dumps(value)}")


# --- requests (IN-06): checked and queued ------------------------------------------------------


def _request_conflict(tx: _Tx, item: dict) -> str | None:
    db = tx.db
    if not _teacher_known(db, item["teacher_id"]):
        return f"no teacher {item['teacher_id']}"
    if item["portrait_id"] is None:
        return None if item["kind"] == "try_link" else f"{item['kind']} names no portrait"
    p = _portrait(db, item["portrait_id"])
    if p is None or p["teacher_id"] != item["teacher_id"]:
        return f"no portrait {item['portrait_id']} of {item['teacher_id']}"
    if item["kind"] != "try_link" and p["status"] not in LIVE:
        return f"{item['kind']} on a {p['status']} portrait"
    return None


def _queue(tx: _Tx, request_id: str) -> None:
    tx.db.execute(
        "INSERT INTO jobs (kind, params, priority, status, created)"
        " VALUES (?, ?, ?, 'queued', ?)",
        (REQUEST_KIND, json.dumps({"request_id": request_id}, sort_keys=True), REQUEST_PRIORITY,
         tx.now))


def _apply_request(tx: _Tx, item: dict) -> ApplyResult:
    iid, kind = item["id"], item["kind"]
    payload = {"item": item}
    if kind == "try_link" and parse_link(item["link"]) is None:
        _store_request(tx, item, "refused", payload, "bad_link")
        tx.answered(iid, item["teacher_id"], item["portrait_id"])
        return ApplyResult(iid, kind, "refused", "the link is in none of SRC-04's forms")
    _store_request(tx, item, "queued", payload)
    if kind == "another_original":
        # turned down now; the run fills the slot from the next photograph
        p = _portrait(tx.db, item["portrait_id"])
        turn_down(tx, p, "other", "another_original", f"{iid}; turned down, reason other")
    _queue(tx, iid)
    return ApplyResult(iid, kind, "queued")


# --- one item ----------------------------------------------------------------------------------


def _existing(db: Any, item_id: str) -> tuple[str, Any] | None:
    row = db.execute("SELECT * FROM library_decisions WHERE decision_id = ?",
                     (item_id,)).fetchone()
    if row is not None:
        return "library_decisions", row
    row = db.execute("SELECT * FROM requests WHERE request_id = ?", (item_id,)).fetchone()
    return ("requests", row) if row is not None else None


def _reused(tx: _Tx, item: dict, table: str, row: Any) -> ApplyResult:
    """The same id with different content (IN-08): recorded as `conflict`, applied no further.
    A decision's row becomes `conflict` and is answered (one stored invalid stays so, never
    answered); a request keeps its own course (its answer, given or to come, is the one the
    library gets)."""
    iid, kind = item["id"], item.get("kind")
    payload = json.loads(row["payload"] or "{}")
    payload.setdefault("reused", []).append(item)
    text = json.dumps(payload, sort_keys=True, default=str)
    if table == "library_decisions" and row["status"] != "invalid":
        tx.db.execute("UPDATE library_decisions SET payload = ?, status = 'conflict'"
                      " WHERE decision_id = ?", (text, iid))
        if row["status"] != "conflict":
            tx.answered(iid, row["teacher_id"], row["portrait_id"])
    elif table == "library_decisions":  # stored invalid: no answer could name it
        tx.db.execute("UPDATE library_decisions SET payload = ? WHERE decision_id = ?",
                      (text, iid))
    else:
        tx.db.execute("UPDATE requests SET payload = ?, updated = ? WHERE request_id = ?",
                      (text, tx.now, iid))
    return ApplyResult(iid, kind, "conflict", "the id was used before for another item")


def _settle(tx: _Tx, item: Any) -> ApplyResult:
    bad = _invalid_field(item)
    iid = item.get("id") if isinstance(item, dict) else None
    if not isinstance(iid, str) or ITEM_ID.fullmatch(iid) is None:
        iid = None
    if iid is not None:
        seen = _existing(tx.db, iid)
        if seen is not None:
            if _same(seen[1]["payload"], item):
                return ApplyResult(iid, item.get("kind"), "duplicate")
            return _reused(tx, item, *seen)
    kind = item.get("kind") if isinstance(item, dict) else None
    if bad is not None:
        name, message = bad
        payload = {"item": item, "invalid": {"field": name, "message": message}}
        if iid is not None and _answerable(item):
            # stored and answered `conflict` (OUT-16)
            if kind in REQUESTS:
                _store_request(tx, item, "conflict", payload)
            else:
                _store_decision(tx, item, "conflict", payload)
            tx.answered(iid, item["teacher_id"], item["portrait_id"])
        elif iid is not None:  # no answer could name it: kept for the status, never answered
            _store_decision(tx, item, "invalid", payload)
        return ApplyResult(iid, kind, "invalid", message, field=name)
    payload = {"item": item}
    if kind in DECISIONS:
        why = _decision_conflict(tx, item)
        if why is not None:
            _store_decision(tx, item, "conflict", {**payload, "conflict": why})
            tx.answered(iid, item["teacher_id"], item["portrait_id"])
            return ApplyResult(iid, kind, "conflict", why)
        _store_decision(tx, item, "applied", payload)
        _apply_decision(tx, item)
        return ApplyResult(iid, kind, "applied")
    why = _request_conflict(tx, item)
    if why is not None:
        _store_request(tx, item, "conflict", {**payload, "conflict": why})
        tx.answered(iid, item["teacher_id"], item["portrait_id"])
        return ApplyResult(iid, kind, "conflict", why)
    return _apply_request(tx, item)


def _set_cursor(db: Any, cursor: str) -> None:
    db.execute("INSERT INTO app_settings (key, value) VALUES (?, ?)"
               " ON CONFLICT (key) DO UPDATE SET value = excluded.value", (CURSOR_KEY, cursor))


def _apply(ctx: Any, item: Any, cursor: str | None = None) -> ApplyResult:
    tx = _Tx(ctx)
    with write_transaction(ctx.db):
        result = _settle(tx, item)
        if cursor is not None:
            _set_cursor(ctx.db, cursor)
    for pid in tx.rewrite:
        write_record_json(ctx, pid)
    return result


def apply_item(ctx: Any, item: dict) -> ApplyResult:
    """Store one outbox item under its id, check it against the contract and the portrait's
    state, and act on it, in one transaction (IN-08). A decision is applied (OUT-16, IN-07); a
    request is queued as a priority `request` job, or turned back at once (IN-06). Makes no
    network request."""
    return _apply(ctx, item)


# --- the poll ----------------------------------------------------------------------------------


def stored_cursor(db: Any) -> str | None:
    row = db.execute("SELECT value FROM app_settings WHERE key = ?", (CURSOR_KEY,)).fetchone()
    return None if row is None else row[0]


class _Stop(Exception):
    """The poll stops; `.error` names why (never the key)."""

    def __init__(self, error: str) -> None:
        super().__init__(error)
        self.error = error


def _fetch(ctx: Any, key: str, after: str) -> tuple[int, Any]:
    base = str(ctx.settings.value("library.api_base")).rstrip("/")
    query = {"limit": int(ctx.settings.value("library.poll_page_size"))}
    if after:
        query["after"] = after
    url = f"{base}{OUTBOX_PATH}?{urlencode(query)}"
    try:
        resp = ctx.http.get(url, headers={"Authorization": f"Bearer {key}"}, cache=False)
    except (httpx.HTTPError, TooManyRedirectsError, HostNotAllowedError, OSError) as e:
        ctx.log.warning("poll: the library can't be reached (%s)", type(e).__name__)
        raise _Stop("unreachable") from None
    try:
        body = resp.json()
    except ValueError:
        body = None
    return resp.status, body


def _page(ctx: Any, key: str, after: str) -> dict:
    """One page of the outbox; on 410 asked again from the oldest item (OUT-16)."""
    status, body = _fetch(ctx, key, after)
    if status == 410 and after:
        ctx.log.info("poll: the cursor is too old; asking from the oldest item kept")
        status, body = _fetch(ctx, key, "")
    if status != 200:
        kind = body.get("kind") if isinstance(body, dict) else None
        error = kind if isinstance(kind, str) and kind else f"http_{status}"
        ctx.log.warning("poll: the library answered %s (%s)", status, error)
        raise _Stop(error)
    if not isinstance(body, dict) or not isinstance(body.get("items"), list):
        raise _Stop("bad_answer")
    problems = check_against_contract("outbox", {**body, "items": []})
    if problems:
        ctx.log.warning("poll: the library's answer breaks the outbox contract: %s", problems[0])
        raise _Stop("bad_answer")
    return body


def _count(report: PollReport, result: ApplyResult) -> None:
    if result.outcome == "duplicate":
        report.duplicates += 1
        return
    if result.outcome == "conflict":
        report.conflicts += 1
    elif result.outcome == "invalid":
        report.invalid.append({"item_id": result.item_id, "field": result.field})
    else:
        report.applied += 1
    report.settled.append({"item_id": result.item_id, "kind": result.kind,
                           "outcome": result.outcome})


def poll_outbox(ctx: Any) -> PollReport:
    """Ask the library for its new items, oldest first, page by page until `more` is false,
    and settle each once (OUT-16). Never raises for the library's answer or a library that
    can't be reached: the report's `error` names what stopped it, and the cursor stays where
    the last settled page left it."""
    report = PollReport(cursor=stored_cursor(ctx.db))
    key = ctx.env.get(KEY_NAME)
    if not key:
        report.error = "no_key"
        ctx.log.warning("poll: %s is missing from the secrets file; nothing was asked", KEY_NAME)
        return report
    after = report.cursor or ""
    asked: set[str] = set()
    try:
        while True:
            page = _page(ctx, key, after)
            items, next_cursor = page["items"], page["next_cursor"]
            for i, item in enumerate(items):
                last = i == len(items) - 1
                _count(report, _apply(ctx, item, next_cursor if last else None))
            if not items and next_cursor != (stored_cursor(ctx.db) or ""):
                with write_transaction(ctx.db):
                    _set_cursor(ctx.db, next_cursor)
            report.cursor = stored_cursor(ctx.db)
            if not page["more"]:
                break
            if next_cursor in asked or next_cursor == after:
                raise _Stop("no_progress")  # the library keeps serving the same page
            asked.add(next_cursor)
            after = next_cursor
    except _Stop as stop:
        report.error = stop.error
    report.cursor = stored_cursor(ctx.db)
    return report
