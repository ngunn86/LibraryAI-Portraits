"""Delivery packages and answers: each finished portrait as `Outgoing/<teacher_id>/<package>/`,
each settled library item as `Outgoing/_answers/<item_id>.json` (OUT-15, OUT-11, OUT-07).

A package is never changed once its manifest is in it: the manifest is put last, only after the
contract's validator passes it, and a corrected record becomes the next version (`-v<N+1>`).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from portraits.db.store import utc_iso, write_transaction
from portraits.delivery.contract import check_against_contract, validate_package_folder
from portraits.files import (
    ANSWERS,
    MANIFEST,
    answer_path,
    outgoing_path,
    portrait_path,
)
from portraits.pipeline.portrait import portrait_record

PACKAGE_CONTRACT = "nexus portraits package 1"
ANSWER_CONTRACT = "nexus portraits answer 1"
CURSOR_KEY = "deliver_cursor"
NOT_DELIVERABLE = ("making", "failed")  # an id reserved part-way, or a refused record (D-13)
OUTCOMES = ("done", "refused", "conflict")
# the teachers table's provenance words -> the contract's (Neon 5.2); a missing value is "none"
IDS_FROM = {"refused": "none"}  # a list Q-id SRC-06a refused: no Q-id is kept
DATES_FROM = {"resolved_by_tool": "wikidata_and_loc"}  # IN-13's enrichment
_TEMP = re.compile(r"\..+\.tmp")  # the store's temporary names, left by a process that died


@dataclass
class DeliverReport:
    """What one `deliver` did; each entry is a plain dict, so `asdict` is the command's JSON."""

    made: list[str] = field(default_factory=list)
    answers: list[str] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    failed: list[dict] = field(default_factory=list)
    changed: list[dict] = field(default_factory=list)


class DeliveryRefused(Exception):
    """A manifest or answer the contract's validator refused; nothing was sealed."""

    def __init__(self, field_name: str, message: str) -> None:
        super().__init__(f"{field_name}: {message}")
        self.field = field_name
        self.message = message


# --- the cursor -------------------------------------------------------------------------------


def _cursor(db: Any) -> int:
    row = db.execute("SELECT value FROM app_settings WHERE key = ?", (CURSOR_KEY,)).fetchone()
    return 0 if row is None or row[0] is None else int(row[0])


def _set_cursor(db: Any, change_id: int) -> None:
    with write_transaction(db):
        db.execute("INSERT INTO app_settings (key, value) VALUES (?, ?)"
                   " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                   (CURSOR_KEY, str(change_id)))


# --- deliver ----------------------------------------------------------------------------------


def make_packages(ctx: Any) -> DeliverReport:
    """Every `changes` entry after the cursor that needs the library: a portrait published
    becomes a package, an item answered its answer file. The cursor passes each entry done or
    skipped, and stops before the first one the validator refused (later entries are still
    done; done again next time, they make nothing). Then every sealed package is checked.

    An `answered` entry whose item isn't settled yet (F-45 writes the entry only after settling
    it) is skipped and the cursor passes it: it's never answered by a later deliver. A portrait
    published for a request that isn't settled yet is held like a refused one (Neon 5.11): no
    package, and the cursor stops before it, so it's packaged, from the settled record, later."""
    report = DeliverReport()
    held = False
    entries = ctx.db.execute(
        "SELECT change_id, kind, portrait_id, item_id FROM changes WHERE change_id > ?"
        " ORDER BY change_id", (_cursor(ctx.db),)).fetchall()
    for change_id, kind, portrait_id, item_id in entries:
        try:
            if kind == "published":
                reason = _not_deliverable(ctx.db, portrait_id)
                waiting = None if reason else _request_unsettled(ctx.db, portrait_id)
                if reason:
                    report.skipped.append({"portrait_id": portrait_id, "reason": reason})
                elif waiting:
                    report.skipped.append({"portrait_id": portrait_id, "reason": waiting})
                    held = True
                else:
                    folder, made = _package(ctx, portrait_id)
                    if made:
                        report.made.append(folder.name)
            elif kind == "answered":
                if item_id is None:
                    report.skipped.append({"item_id": None, "reason": "the entry names no item"})
                else:
                    try:
                        _, made = _answer(ctx, item_id)
                    except ValueError as e:
                        report.skipped.append({"item_id": item_id, "reason": str(e)})
                    else:
                        if made:
                            report.answers.append(item_id)
            # any other kind of change doesn't need the library
        except DeliveryRefused as e:
            entry = {"portrait_id": portrait_id} if kind == "published" else {"item_id": item_id}
            report.failed.append({**entry, "field": e.field, "message": e.message})
            ctx.log.warning("deliver: %s refused by the contract: %s", portrait_id or item_id, e)
            held = True
            continue
        if not held:
            _set_cursor(ctx.db, change_id)
    report.changed = check_sealed(ctx)
    return report


def check_sealed(ctx: Any) -> list[dict]:
    """Each sealed package whose files no longer match its manifest (or whose manifest isn't
    the one written), one entry per problem. Changes nothing."""
    out: list[dict] = []
    root = Path(ctx.store.root) / "Outgoing"
    if not root.is_dir():
        return out
    written = dict(ctx.db.execute(
        "SELECT package, manifest_sha256 FROM packages WHERE kind = 'package'").fetchall())
    for teacher in sorted(p for p in root.iterdir() if p.is_dir() and p.name != ANSWERS):
        for folder in sorted(p for p in teacher.iterdir() if p.is_dir()):
            manifest = folder / MANIFEST
            if not manifest.is_file():
                continue  # not finished: the next deliver finishes it
            problems = validate_package_folder(folder)
            sha = written.get(folder.name)
            if sha and hashlib.sha256(manifest.read_bytes()).hexdigest() != sha:
                problems.append(f"{MANIFEST}: not the manifest that was written")
            out += [{"package": folder.name, "problem": p} for p in problems]
    return out


# --- packages ---------------------------------------------------------------------------------


def _not_deliverable(db: Any, portrait_id: str | None) -> str | None:
    if portrait_id is None:
        return "the entry names no portrait"
    row = db.execute("SELECT status FROM portraits WHERE portrait_id = ?",
                     (portrait_id,)).fetchone()
    if row is None:
        return "no such portrait"
    if row[0] in NOT_DELIVERABLE:
        return f"the portrait is {row[0]}, not finished"
    return None


def _request_unsettled(db: Any, portrait_id: str) -> str | None:
    """Why the portrait waits for its request (F-45 settles it after publishing, and may still
    write the takeover or the library's corrections), or None. A request id the tool has no
    row for isn't waited on."""
    row = db.execute(
        "SELECT r.request_id, r.status FROM portraits p JOIN requests r"
        " ON r.request_id = p.request_id WHERE p.portrait_id = ?", (portrait_id,)).fetchone()
    if row is None or row[1] in OUTCOMES:
        return None
    return f"held: request {row[0]} isn't settled yet (status {row[1]})"


def write_package(ctx: Any, portrait_id: str) -> Path:
    """The portrait's package folder: the latest one if it already says the same, the
    unfinished one finished, or a new version. Raises `ValueError` for a portrait that isn't
    deliverable and `DeliveryRefused` when the validator refuses the manifest."""
    return _package(ctx, portrait_id)[0]


def _teacher(db: Any, teacher_id: str) -> dict:
    row = db.execute("SELECT * FROM teachers WHERE teacher_id = ?", (teacher_id,)).fetchone()
    if row is None:
        raise DeliveryRefused("teacher", f"no teachers row for {teacher_id!r}")
    block = {k: row[k] for k in ("teacher_id", "name", "born", "died", "wikidata_qid",
                                 "lcnaf_id", "ids_from", "dates_from")}
    for k, words in (("ids_from", IDS_FROM), ("dates_from", DATES_FROM)):
        value = block[k] or "none"  # a missing value is "none", as F-24 has it
        block[k] = words.get(value, value)
    if row["aliases"] is not None:
        block["aliases"] = json.loads(row["aliases"])
    return block


def _versions(teacher_dir: Path, portrait_id: str) -> list[tuple[int, Path]]:
    """The portrait's package folders, oldest version first."""
    if not teacher_dir.is_dir():
        return []
    pattern = re.compile(re.escape(portrait_id) + r"-v([1-9][0-9]*)")
    found = [(int(m.group(1)), p) for p in teacher_dir.iterdir()
             if p.is_dir() and (m := pattern.fullmatch(p.name))]
    return sorted(found)


def _body(manifest: dict) -> dict:
    """What a package says, leaving out what differs between versions of the same record."""
    return {k: v for k, v in manifest.items() if k not in ("made", "package", "supersedes")}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _package(ctx: Any, portrait_id: str) -> tuple[Path, bool]:
    reason = _not_deliverable(ctx.db, portrait_id) or _request_unsettled(ctx.db, portrait_id)
    if reason:
        raise ValueError(f"{portrait_id}: {reason}")
    record = portrait_record(ctx.db, portrait_id)
    tid = record["teacher_id"]
    body = json.loads(json.dumps({  # through JSON, so it compares with a manifest read back
        "contract": PACKAGE_CONTRACT,
        "request_id": record["request_id"],
        "teacher": _teacher(ctx.db, tid),
        "portrait": record["portrait"],
        "source": record["source"],
        "files": record["files"],
    }))
    teacher_dir = ctx.store.path(outgoing_path(tid, f"{portrait_id}-v1", MANIFEST)).parent.parent

    versions = _versions(teacher_dir, portrait_id)
    n = 1
    if versions:
        n, latest = versions[-1]
        if (latest / MANIFEST).is_file():
            sealed = json.loads((latest / MANIFEST).read_text(encoding="utf-8"))
            if _body(sealed) == body:
                _record_package(ctx, sealed, latest)  # in case a stop came before its row
                return latest, False
            n += 1  # a re-issue: the record changed since the latest package
    package = f"{portrait_id}-v{n}"
    manifest = {"contract": PACKAGE_CONTRACT, "package": package,
                "made": utc_iso(ctx.clock.now()),
                "supersedes": f"{portrait_id}-v{n - 1}" if n > 1 else None, **body}
    problems = check_against_contract("manifest", manifest)
    if problems:
        where, _, problem = problems[0].partition(": ")
        raise DeliveryRefused(where, "; ".join([problem, *problems[1:]]))

    folder = teacher_dir / package
    if folder.is_dir():  # finishing a package a stop left without its manifest
        for leftover in folder.iterdir():
            if _TEMP.fullmatch(leftover.name) and leftover.is_file():
                leftover.unlink()
    for f in record["files"]:
        data = ctx.store.get(portrait_path(tid, portrait_id, f["name"]))
        if _sha(data) != f["sha256"] or len(data) != f["bytes"]:
            raise DeliveryRefused(f"files/{f['name']}",
                                  "the portrait's own file no longer matches its record")
        rel = outgoing_path(tid, package, f["name"])
        if ctx.store.exists(rel):
            if _sha(ctx.store.get(rel)) != f["sha256"]:
                raise DeliveryRefused(f"files/{f['name']}",
                                      "the unfinished package holds a different file")
            continue
        ctx.store.put(rel, data)
    ctx.store.put(outgoing_path(tid, package, MANIFEST),
                  (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    _record_package(ctx, manifest, folder)
    return folder, True


def _record_package(ctx: Any, manifest: dict, folder: Path) -> None:
    """The package's `packages` row, once (a sealed package found without one gets it now)."""
    package = manifest["package"]
    with write_transaction(ctx.db):
        ctx.db.execute(
            "INSERT OR IGNORE INTO packages (package, kind, teacher_id, portrait_id, request_id,"
            " version, supersedes, made, manifest_sha256)"
            " VALUES (?, 'package', ?, ?, ?, ?, ?, ?, ?)",
            (package, manifest["teacher"]["teacher_id"], manifest["portrait"]["portrait_id"],
             manifest["request_id"], int(package.rsplit("-v", 1)[1]), manifest["supersedes"],
             manifest["made"], _sha((folder / MANIFEST).read_bytes())),
        )


# --- answers ----------------------------------------------------------------------------------


def write_answer(ctx: Any, item_id: str) -> Path:
    """`Outgoing/_answers/<item_id>.json` for a settled library item; written once, never
    rewritten. Raises `ValueError` for an item not settled and `DeliveryRefused` when the
    validator refuses the answer."""
    return _answer(ctx, item_id)[0]


def _settled(db: Any, item_id: str) -> dict:
    """The answer's fields from F-45's records: a request's row, or a decision in conflict."""
    req = db.execute("SELECT * FROM requests WHERE request_id = ?", (item_id,)).fetchone()
    if req is not None:
        if req["status"] not in OUTCOMES:
            raise ValueError(f"request {item_id} isn't settled (status {req['status']})")
        extra = {}
        if req["status"] == "conflict":
            extra["message"] = (f"The {req['kind']} couldn't apply in the portrait's present"
                                " state as the tool has it; nothing changed.")
        return {**extra, "item_kind": req["kind"], "teacher_id": req["teacher_id"],
                "portrait_id": req["portrait_id"], "outcome": req["status"],
                "result_portrait_id": req["result_portrait_id"],
                "refused_reason": req["refused_reason"]}
    dec = db.execute("SELECT * FROM library_decisions WHERE decision_id = ?",
                     (item_id,)).fetchone()
    if dec is not None and dec["status"] == "conflict":
        what = f"portrait {dec['portrait_id']}" if dec["portrait_id"] else "this item"
        return {"item_kind": dec["kind"], "teacher_id": dec["teacher_id"],
                "portrait_id": dec["portrait_id"], "outcome": "conflict",
                "result_portrait_id": None, "refused_reason": None,
                "message": f"The {dec['kind']} couldn't apply to {what} in its present state"
                           " as the tool has it (unknown, or not in a state that allows it);"
                           " nothing changed."}
    raise ValueError(f"no settled request or conflicting decision {item_id}")


def _answer(ctx: Any, item_id: str) -> tuple[Path, bool]:
    rel = answer_path(item_id)
    path = ctx.store.path(rel)
    if ctx.store.exists(rel):
        # in case a stop came before its row
        _record_answer(ctx, json.loads(ctx.store.get(rel).decode("utf-8")))
        return path, False
    doc = {"contract": ANSWER_CONTRACT, "item_id": item_id, **_settled(ctx.db, item_id),
           "at": utc_iso(ctx.clock.now())}
    problems = check_against_contract("answer", doc)
    if problems:
        where, _, problem = problems[0].partition(": ")
        raise DeliveryRefused(where, "; ".join([problem, *problems[1:]]))
    ctx.store.put(rel, (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    _record_answer(ctx, doc)
    return path, True


def _record_answer(ctx: Any, doc: dict) -> None:
    """The answer's `packages` row, once."""
    item_id = doc["item_id"]
    is_request = ctx.db.execute("SELECT 1 FROM requests WHERE request_id = ?",
                                (item_id,)).fetchone() is not None
    with write_transaction(ctx.db):
        ctx.db.execute(
            "INSERT OR IGNORE INTO packages (package, kind, teacher_id, portrait_id, item_id,"
            " request_id, made) VALUES (?, 'answer', ?, ?, ?, ?, ?)",
            (f"{ANSWERS}/{item_id}", doc.get("teacher_id"), doc.get("portrait_id"), item_id,
             item_id if is_request else None, doc.get("at")),
        )
