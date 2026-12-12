"""Syncs the authors list into the teachers table: stable ids, renames, leavers (IN-12)."""

from __future__ import annotations

import json
import sqlite3
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from portraits.db.store import utc_iso, write_transaction
from portraits.sources.wikidata import IdCheck, check_id, normalise_name
from portraits.teachers.authors import AuthorRow, parse_authors
from portraits.teachers.enrich import ENRICH_ERRORS, enrich_teacher, needs_enrichment

# `ids_from` for a teacher whose list Wikidata id SRC-06a refused (Neon 2.6, *claude*): it isn't
# stored, and the survey and pipeline skip the teacher until the owner fixes the list.
REFUSED = "refused"

# The list fields a sync writes; a change in any of them (the name aside) is an update.
_LIST_FIELDS = ("aliases", "born", "died", "wikidata_qid", "lcnaf_id", "ids_from", "dates_from",
                "key_works", "notes")


@dataclass
class SyncReport:
    """What a sync did; `dataclasses.asdict()` of it is the `portraits sync --json` result."""

    commit: str
    added: list[str] = field(default_factory=list)
    renamed: list[dict] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    left_list: list[str] = field(default_factory=list)
    row_problems: list[dict] = field(default_factory=list)
    refused_ids: list[dict] = field(default_factory=list)
    slug_clashes: list[dict] = field(default_factory=list)
    eligibility: dict[str, str] = field(default_factory=dict)
    # F-35: teachers whose enrichment failed (a source didn't answer): `teacher_id`, `error`.
    enrich_failures: list[dict] = field(default_factory=list)


def slugify(name: str) -> str:
    """Accents dropped, lower case, each run of characters other than a-z0-9 as one `-`."""
    out, dash = [], False
    for ch in unicodedata.normalize("NFKD", name).lower():
        if unicodedata.category(ch).startswith("M"):
            continue
        if "a" <= ch <= "z" or "0" <= ch <= "9":
            out.append(ch)
            dash = False
        elif not dash:
            out.append("-")
            dash = True
    return "".join(out).strip("-") or "teacher"


def sync_teachers(
    conn: sqlite3.Connection,
    csv_text: str | bytes,
    *,
    client: Any,
    commit: str,
    now: datetime,
    enrich: bool = False,
) -> SyncReport:
    """Read the list and bring the teachers table in line with it, in one transaction.

    A broken file raises F-02's `AuthorsFileError` before any request or write (IN-03). The
    list's Wikidata ids are checked (SRC-06a) before anything is written, so a failed request
    also leaves the table as it was.

    With `enrich` (F-35, IN-13), each synced teacher still lacking a Wikidata id or a year is
    then enriched, one teacher per commit, and its eligibility worked out again. A teacher whose
    list id was refused isn't: the owner's id may be wrong (SRC-06a), so it stays skipped.
    """
    read = parse_authors(csv_text, current_year=now.year)
    report = SyncReport(commit=commit)
    report.row_problems = [{"row": p.row, "name": p.name, "reason": p.reason}
                           for p in read.problems]

    checks: dict[int, IdCheck] = {}
    for row in read.rows:
        if row.wikidata_qid:
            checks[row.row] = check_id(client, row.wikidata_qid, row)

    # The read of the table and the writes in one write transaction (Neon R2-12): a second
    # sync can't add the same teacher between them. The id checks above stay outside it, so no
    # request is made while the write lock is held.
    with write_transaction(conn):
        teachers = [dict(r) for r in conn.execute(
            "SELECT * FROM teachers ORDER BY on_list DESC, teacher_id"
        ).fetchall()]
        matches = _match(read.rows, teachers, checks)
        ids = {t["teacher_id"] for t in teachers}
        stamp = utc_iso(now)
        synced: list[str] = []

        for row in read.rows:
            check = checks.get(row.row)
            refused = check is not None and not check.accepted
            old = matches.get(row.row)
            values = _values(row, check, old)
            values["list_row"] = json.dumps({"row": row.row, "commit": commit})

            if old is None:
                teacher_id = _new_id(row.name, ids, report)
                ids.add(teacher_id)
                conn.execute(
                    "INSERT INTO teachers (teacher_id, name, aliases, born, died, wikidata_qid,"
                    " lcnaf_id, ids_from, dates_from, key_works, notes, list_row, on_list,"
                    " first_seen, last_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                    (teacher_id, row.name, *(values[f] for f in _LIST_FIELDS),
                     values["list_row"], stamp, stamp),
                )
                report.added.append(teacher_id)
            else:
                teacher_id = old["teacher_id"]
                conn.execute(
                    "UPDATE teachers SET name = ?, aliases = ?, born = ?, died = ?,"
                    " wikidata_qid = ?, lcnaf_id = ?, ids_from = ?, dates_from = ?,"
                    " key_works = ?, notes = ?, list_row = ?, on_list = 1, last_seen = ?"
                    " WHERE teacher_id = ?",
                    (row.name, *(values[f] for f in _LIST_FIELDS), values["list_row"], stamp,
                     teacher_id),
                )
                if old["name"] != row.name:
                    report.renamed.append({"teacher_id": teacher_id, "old_name": old["name"],
                                           "new_name": row.name})
                elif old["on_list"] != 1 or any(old[f] != values[f] for f in _LIST_FIELDS):
                    # Coming back onto the list counts as an update too.
                    report.updated.append(teacher_id)
                else:
                    report.unchanged.append(teacher_id)

            if not needs_enrichment(values) or refused:
                # Neon 2.6: the list now gives what a suggestion offered; it's no longer waiting.
                # Neon R2-16: a refused list id isn't enriched again, so an earlier suggestion
                # would go stale; it's cleared until the owner fixes the list.
                conn.execute("UPDATE teachers SET suggestion = NULL WHERE teacher_id = ?",
                             (teacher_id,))
            if refused:
                report.refused_ids.append({
                    "row": row.row, "teacher_id": teacher_id, "name": row.name,
                    "field": "wikidata_qid", "value": row.wikidata_qid, "reason": check.reason,
                })
            report.eligibility[teacher_id] = _eligibility(values, refused)
            if not refused:
                synced.append(teacher_id)

        matched = {t["teacher_id"] for t in matches.values()}
        held = _held_by_problems(read.problems, teachers, matched)
        for t in teachers:
            if t["on_list"] == 1 and t["teacher_id"] in held:
                # Still active, but its row has a problem: it stays on the list as it was.
                report.eligibility[t["teacher_id"]] = _eligibility(t, t["ids_from"] == REFUSED)
            elif t["on_list"] == 1 and t["teacher_id"] not in matched:
                conn.execute("UPDATE teachers SET on_list = 0 WHERE teacher_id = ?",
                             (t["teacher_id"],))
                report.left_list.append(t["teacher_id"])

    if enrich:
        _enrich(conn, client, synced, report)
    return report


def _enrich(conn: sqlite3.Connection, client: Any, teacher_ids: list[str],
            report: SyncReport) -> None:
    for teacher_id in teacher_ids:
        row = dict(conn.execute("SELECT * FROM teachers WHERE teacher_id = ?",
                                (teacher_id,)).fetchone())
        if not needs_enrichment(row):
            continue
        try:
            enrich_teacher(conn, client, teacher_id)
        except ENRICH_ERRORS as e:
            # enrich_teacher writes only at its end, so the row is as it was.
            report.enrich_failures.append({"teacher_id": teacher_id,
                                           "error": f"{type(e).__name__}: {e}"})
            continue
        row = dict(conn.execute("SELECT * FROM teachers WHERE teacher_id = ?",
                                (teacher_id,)).fetchone())
        report.eligibility[teacher_id] = _eligibility(row, False)


def _match(rows: list[AuthorRow], teachers: list[dict], checks: dict[int, IdCheck]
           ) -> dict[int, dict]:
    """Each row's existing teacher, by row number: by id, then by name, then by a shared name or
    alias with compatible years. Each pass runs over every row before the next, so a weaker
    match never takes a teacher a stronger one would have found; never by position. A Wikidata
    id matches only once F-08 accepted it, so a wrong id pasted in can't take another teacher."""

    def accepted_qid(r: AuthorRow) -> str | None:
        check = checks.get(r.row)
        return r.wikidata_qid if check is not None and check.accepted else None

    found: dict[int, dict] = {}
    taken: set[str] = set()
    passes = (
        lambda r, t: bool((accepted_qid(r) and accepted_qid(r) == t["wikidata_qid"])
                          or (r.lcnaf_id and r.lcnaf_id == t["lcnaf_id"])),
        lambda r, t: normalise_name(r.name) == normalise_name(t["name"]),
        lambda r, t: bool(_names(r.name, r.aliases) & _names(t["name"], _list(t["aliases"])))
        and _years_compatible(r, t),
    )
    for same in passes:
        for row in rows:
            if row.row in found:
                continue
            for t in teachers:
                if t["teacher_id"] not in taken and same(row, t):
                    found[row.row] = t
                    taken.add(t["teacher_id"])
                    break
    return found


def _held_by_problems(problems: list, teachers: list[dict], matched: set[str]) -> set[str]:
    """Unmatched teachers on the list named (name or alias) like an active row with a problem:
    only an author no longer active leaves the list (IN-12), not one whose row is broken."""
    held: set[str] = set()
    for problem in problems:
        wanted = normalise_name(problem.name)
        if not wanted:
            continue
        for t in teachers:
            if (t["on_list"] == 1 and t["teacher_id"] not in matched | held
                    and wanted in _names(t["name"], _list(t["aliases"]))):
                held.add(t["teacher_id"])
                break
    return held


def _names(name: str, aliases: list[str]) -> set[str]:
    return {normalise_name(n) for n in [name, *aliases]} - {""}


def _list(text: str | None) -> list[str]:
    try:
        value = json.loads(text or "[]")
    except ValueError:
        return []
    return [str(v) for v in value] if isinstance(value, list) else []


def _years_compatible(row: AuthorRow, t: dict) -> bool:
    return all(a is None or b is None or a == b
               for a, b in ((row.born, t["born"]), (row.died, t["died"])))


def _values(row: AuthorRow, check: IdCheck | None, old: dict | None) -> dict:
    """The list fields to store for a row. Ids or years the tool found itself (IN-13) are kept
    while the list gives nothing that contradicts them."""
    qid = row.wikidata_qid if check is not None and check.accepted else None
    values = {
        "aliases": json.dumps(row.aliases, ensure_ascii=False),
        "born": row.born,
        "died": row.died,
        "wikidata_qid": qid,
        "lcnaf_id": row.lcnaf_id,
        "ids_from": (REFUSED if check is not None and not check.accepted
                     else "list" if qid or row.lcnaf_id else "none"),
        "dates_from": "list" if row.born is not None or row.died is not None else "none",
        "key_works": json.dumps(row.key_works, ensure_ascii=False),
        "notes": row.notes,  # owner-only (IN-05): stored, never read for matching
    }
    if old is not None:
        # The list gives nothing that contradicts what the tool found (it may give part of
        # it, such as one year): the tool's values stay, so the teacher isn't searched again.
        # Ids the tool found agreed with the years it had then; years the list now gives
        # differently drop them (IN-13: both agree), and the teacher is searched again.
        # A list that gives both ids gives its own; one it gives must be the stored one (a
        # Q-id also accepted by SRC-06a).
        years_hold = row.born in (None, old["born"]) and row.died in (None, old["died"])
        qid_holds = not row.wikidata_qid or (qid is not None and qid == old["wikidata_qid"])
        if (qid_holds and row.lcnaf_id in (None, old["lcnaf_id"])
                and not (row.wikidata_qid and row.lcnaf_id) and years_hold
                and old["ids_from"] not in (None, "list", "none", REFUSED)):
            for f in ("wikidata_qid", "lcnaf_id", "ids_from"):
                values[f] = old[f]
        # A list giving both years gives its own (Neon 2.6), even the ones the tool found.
        if (years_hold and not (row.born is not None and row.died is not None)
                and old["dates_from"] not in (None, "list", "none")):
            for f in ("born", "died", "dates_from"):
                values[f] = old[f]
    return values


def _eligibility(values: dict, refused: bool) -> str:
    """IN-04: `qid`, `lcnaf_or_years` or `none`; a refused list id is `none` (SRC-06a)."""
    if refused:
        return "none"
    if values["wikidata_qid"]:
        return "qid"
    if values["lcnaf_id"] or (values["born"] is not None and values["died"] is not None):
        return "lcnaf_or_years"
    return "none"


def _new_id(name: str, ids: set[str], report: SyncReport) -> str:
    slug = slugify(name)
    if slug not in ids:
        return slug
    n = 2
    while f"{slug}-{n}" in ids:
        n += 1
    teacher_id = f"{slug}-{n}"
    report.slug_clashes.append({"teacher_id": teacher_id, "name": name, "slug": slug})
    return teacher_id
