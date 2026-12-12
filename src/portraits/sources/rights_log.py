"""The rights log: one permanent row per original considered, refusals included (SRC-08, SRC-12)."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from dataclasses import dataclass, fields
from datetime import datetime
from typing import Any

from portraits.db.store import utc_iso, write_transaction

SOURCES = ("commons", "loc", "wellcome")
VERDICTS = ("tier1", "tier2", "held", "refused")

# SRC-08: a candidate without these is refused (the source and its id are checked as the key);
# a held one may lack its credit, since it is not used until the owner allows it (F-61).
NEVER_BLANK = ("item_url", "licence", "credit")

# The latest record's judgement replaces the earlier one as a whole, even where it gives None,
# so a refusal never keeps an earlier licence or credit (Neon R2-10).
_LICENCE = ("licence", "licence_kind", "licence_url", "licence_tier", "credit")
_JUDGEMENT = ("verdict", "verdict_reason", *_LICENCE)

# The CSV's columns: the ids, SRC-08's fields, then the rest of the row, then SRC-12's.
CSV_COLUMNS = (
    "candidate_id",
    "teacher_id",
    "source",
    "source_id",
    "item_url",
    "file_url",
    "title",
    "creator",
    "date",
    "licence",
    "licence_kind",
    "licence_url",
    "licence_tier",
    "credit",
    "matched_by",
    "matched_to",
    "match_evidence",
    "medium",
    "bytes",
    "width",
    "height",
    "format",
    "sha256",
    "preview_url",
    "preview_sha256",
    "first_seen",
    "last_checked",
    "rights_evidence",
    "verdict",
    "verdict_reason",
    "outcome",
    "outcome_reason",
    "raw_record",
)


@dataclass(frozen=True, kw_only=True)
class RightsEntry:
    """What a source hands the log for one original; field names are `candidates` columns."""

    teacher_id: str
    source: str | None
    source_id: str | None
    verdict: str
    seen_at: datetime
    item_url: str | None = None
    file_url: str | None = None
    title: str | None = None
    creator: str | None = None
    date: str | None = None
    licence: str | None = None
    licence_kind: str | None = None
    licence_url: str | None = None
    licence_tier: int | None = None
    credit: str | None = None
    matched_by: str | None = None
    matched_to: str | None = None
    match_evidence: str | None = None
    rights_evidence: str | None = None
    verdict_reason: str | None = None
    raw_record: dict[str, Any] | None = None
    preview_url: str | None = None
    preview_sha256: str | None = None
    width: int | None = None
    height: int | None = None
    format: str | None = None
    sha256: str | None = None
    medium: str | None = None
    bytes: int | None = None


# The entry's facts that are stored as columns (everything but `seen_at`).
_FACTS = tuple(f.name for f in fields(RightsEntry) if f.name != "seen_at")


@dataclass(frozen=True, kw_only=True)
class RightsRow:
    """One row of the rights log, as stored; `raw_record` parsed back from its JSON."""

    candidate_id: str
    teacher_id: str
    source: str
    source_id: str
    verdict: str
    first_seen: str
    last_checked: str
    outcome: str | None = None
    item_url: str | None = None
    file_url: str | None = None
    title: str | None = None
    creator: str | None = None
    date: str | None = None
    licence: str | None = None
    licence_kind: str | None = None
    licence_url: str | None = None
    licence_tier: int | None = None
    credit: str | None = None
    matched_by: str | None = None
    matched_to: str | None = None
    match_evidence: str | None = None
    rights_evidence: str | None = None
    verdict_reason: str | None = None
    raw_record: dict[str, Any] | None = None
    preview_url: str | None = None
    preview_sha256: str | None = None
    width: int | None = None
    height: int | None = None
    format: str | None = None
    sha256: str | None = None
    medium: str | None = None
    bytes: int | None = None


_ROW_FIELDS = tuple(f.name for f in fields(RightsRow))


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def candidate_id_for(source: str, source_id: str) -> str:
    """The original's stable id: its source and the source's own id."""
    return f"{source}:{source_id}"


def _facts(entry: RightsEntry) -> dict[str, Any]:
    """The entry's column values, blanks as None, with SRC-08's never-blank rule applied."""
    for key in ("source", "source_id"):
        if _blank(getattr(entry, key)):
            raise ValueError(f"an original needs its {key} to be recorded")
    if entry.source not in SOURCES:
        raise ValueError(f"unknown source {entry.source!r}: not one of {', '.join(SOURCES)}")
    if entry.verdict not in VERDICTS:
        raise ValueError(f"unknown verdict {entry.verdict!r}")
    facts = {name: getattr(entry, name) for name in _FACTS}
    facts = {k: (None if _blank(v) else v) for k, v in facts.items()}
    missing = [name for name in NEVER_BLANK if facts[name] is None]
    if entry.verdict == "held":
        # A credit is needed only to use an original; a held one keeps its verdict (F-61).
        missing = [name for name in missing if name != "credit"]
    if missing and entry.verdict != "refused":
        facts["verdict"] = "refused"
        # A refused original keeps no licence or credit (Neon R2-10).
        facts.update(dict.fromkeys(_LICENCE))
        facts["verdict_reason"] = f"missing {', '.join(missing)} (SRC-08)"
    if facts["raw_record"] is not None:
        facts["raw_record"] = json.dumps(facts["raw_record"], ensure_ascii=False, sort_keys=True)
    return facts


def _row(stored: sqlite3.Row) -> RightsRow:
    values = {name: stored[name] for name in _ROW_FIELDS}
    if values["raw_record"] is not None:
        values["raw_record"] = json.loads(values["raw_record"])
    return RightsRow(**values)


def _get(conn: sqlite3.Connection, candidate_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM candidates WHERE candidate_id = ?", (candidate_id,)
    ).fetchone()


def record_original(conn: sqlite3.Connection, entry: RightsEntry) -> RightsRow:
    """Record one sighting of an original: a new row, or the same row with its history moved on."""
    facts = _facts(entry)
    seen = utc_iso(entry.seen_at)
    cid = candidate_id_for(facts["source"], facts["source_id"])
    # The read and the write in one write transaction (Neon R2-12): another connection can't
    # insert the same original between them.
    with write_transaction(conn):
        existing = _get(conn, cid)
        if existing is None:
            values = {"candidate_id": cid, **facts, "first_seen": seen, "last_checked": seen}
            cols = ", ".join(values)
            marks = ", ".join("?" for _ in values)
            conn.execute(f"INSERT INTO candidates ({cols}) VALUES ({marks})", list(values.values()))
        else:
            # A fact the later record leaves None is kept (a SHA-256 from the download stays).
            values = {k: v for k, v in facts.items() if v is not None or k in _JUDGEMENT}
            values.pop("teacher_id")  # the row stays with the teacher it was first found for
            if facts.get("teacher_id") != existing["teacher_id"]:
                # Found again for another teacher (a shared photograph): the first teacher's
                # match provenance stays with its row (SRC-08); only the file's facts move on.
                for k in ("matched_by", "matched_to", "match_evidence"):
                    values.pop(k, None)
            values["last_checked"] = max(seen, existing["last_checked"] or seen)
            sets = ", ".join(f"{k} = ?" for k in values)
            conn.execute(
                f"UPDATE candidates SET {sets} WHERE candidate_id = ?",
                [*values.values(), cid],
            )
        stored = _get(conn, cid)
    assert stored is not None
    return _row(stored)


def find_refusal(conn: sqlite3.Connection, source: str, source_id: str) -> RightsRow | None:
    """The original's row when it was refused, so a later run doesn't research it; else None."""
    # By the primary key, not a scan of the table (Neon R2-18).
    stored = conn.execute(
        "SELECT * FROM candidates WHERE candidate_id = ? AND verdict = 'refused'",
        (candidate_id_for(source, source_id),),
    ).fetchone()
    return None if stored is None else _row(stored)


def list_held(conn: sqlite3.Connection) -> list[RightsRow]:
    """Every original held for the owner (SRC-02)."""
    rows = conn.execute(
        "SELECT * FROM candidates WHERE verdict = 'held' ORDER BY candidate_id"
    ).fetchall()
    return [_row(r) for r in rows]


def export_rights_csv(conn: sqlite3.Connection) -> str:
    """The whole rights log as CSV text, one row per original, refusals included (SRC-12)."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    rows = conn.execute("SELECT * FROM candidates ORDER BY first_seen, candidate_id").fetchall()
    for stored in rows:
        values = dict(stored)
        writer.writerow(values.get(c) for c in CSV_COLUMNS)
    return out.getvalue()
