"""Finds a teacher's missing Wikidata id, LoC name id and dates when both sources agree (IN-13)."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any

import httpx

from portraits.net.client import HttpStatusError, TooManyRedirectsError
from portraits.sources.loc_names import LocName, NameNotFoundError, fetch_name, heading_name
from portraits.sources.loc_names import search_names as search_loc_names
from portraits.sources.wikidata import (
    ItemNotFoundError,
    WikidataError,
    WikidataPerson,
    fetch_person,
    normalise_name,
    search_people,
)

TOOL = "resolved_by_tool"  # SRC-06's word for ids and years the tool found
TO_ADD = ["wikidata_qid", "lcnaf_id", "dates"]
# A source that didn't answer, or answered with an error or unreadable JSON: that teacher's
# enrichment fails, and the sync records it and goes on to the next (the list is committed).
ENRICH_ERRORS = (httpx.HTTPError, TooManyRedirectsError, HttpStatusError, WikidataError,
                 json.JSONDecodeError)
CSV_COLUMNS = ["name", "aliases", "dates", "wikidata_qid", "lcnaf_id", "evidence", "to_add"]


@dataclass
class EnrichResult:
    teacher_id: str
    outcome: str  # "accepted", "suggested", "skipped" or "not_needed"
    # None unless suggested or skipped: "no_match", "ambiguous", "list_id_differs" (an id the
    # list gave isn't the person found), "wikidata_only", "loc_only", "p244_mismatch" or
    # "years_differ".
    reason: str | None = None
    suggestion: dict | None = None


@dataclass
class _Teacher:
    """The fields F-08's `search_people` reads, from a teachers row."""

    name: str
    aliases: list[str] = field(default_factory=list)
    born: int | None = None
    died: int | None = None


def needs_enrichment(row: dict) -> bool:
    """IN-13: a teacher without a Wikidata id or without both years."""
    return not row["wikidata_qid"] or row["born"] is None or row["died"] is None


def enrich_teacher(conn: sqlite3.Connection, client: Any, teacher_id: str) -> EnrichResult:
    """SRC-06b: look in Wikidata and id.loc.gov; store ids and years only when both agree,
    otherwise keep a suggestion with its evidence. Writes only this teacher's row."""
    found = conn.execute("SELECT * FROM teachers WHERE teacher_id = ?", (teacher_id,)).fetchone()
    if found is None:
        raise KeyError(f"no teacher {teacher_id!r}")
    row = dict(found)
    if not needs_enrichment(row):
        return EnrichResult(teacher_id, "not_needed")

    teacher = _Teacher(row["name"], _json_list(row["aliases"]), row["born"], row["died"])
    names = _names(teacher)
    key_works = {normalise_name(w) for w in _json_list(row["key_works"])} - {""}

    people = search_people(client, teacher)
    loc_hits: dict[str, LocName] = {}
    for name in [teacher.name, *teacher.aliases]:
        for hit in search_loc_names(client, name):
            loc_hits.setdefault(hit.lcnaf_id, hit)
    named = [r for r in loc_hits.values() if _named_like(r, names)]

    evidence: list[str] = []
    person: WikidataPerson | None = None
    picked_none_or_both = False
    fetched = False  # the list's Q-id fetched directly: the name search missed it
    list_qid, list_lcnaf = row["wikidata_qid"], row["lcnaf_id"]  # the list's own (D-60)
    if list_qid:
        # The list named the person: only that one may be accepted.
        person = next((p for p in people if p.qid == list_qid), None)
        if people and person is None:
            evidence.append("Wikidata: people named like the teacher ("
                            + ", ".join(p.qid for p in people)
                            + f") aren't the list's {list_qid}")
        if person is None:
            # Neon 2.6: a search can miss the owner's id (a spelling, an alias), so it's
            # fetched itself and judged like a person the search found.
            person = _fetch_listed(client, list_qid, teacher, evidence)
            fetched = person is not None
    elif len(people) == 1:
        person = people[0]
    elif people:
        evidence.append("Wikidata: several people named like the teacher: "
                        + ", ".join(f"{p.qid} ({_dates(p.born, p.died) or 'no dates'})"
                                    for p in people))
        person = _pick(people, key_works)
        picked_none_or_both = person is None
        evidence.append(f"key works pick out {person.qid}" if person
                        else "key works pick out none or more than one")
    else:
        evidence.append("Wikidata: no person named like the teacher with both years")

    if person is not None:
        evidence.append(f"Wikidata: {person.qid} ({_dates(person.born, person.died)}), "
                        f"LoC id (P244) {person.lcnaf_id or 'none'}")
    if named:
        evidence.extend(f"LoC: {r.lcnaf_id} '{r.heading}'" for r in named)
    else:
        evidence.append("LoC: no name record named like the teacher with life dates")

    linked = None  # the LoC record the person's P244 names
    if person is not None and person.lcnaf_id:
        linked = loc_hits.get(person.lcnaf_id)
        if linked is None:
            try:
                linked = fetch_name(client, person.lcnaf_id)
            except NameNotFoundError:
                evidence.append(f"LoC: P244 {person.lcnaf_id} has no record")
            except ValueError:  # P244 isn't a name id we can read
                evidence.append(f"LoC: P244 {person.lcnaf_id} isn't a LoC name id")
        if linked is not None and linked not in named:
            evidence.append(f"LoC: P244 record {linked.lcnaf_id} '{linked.heading}'")

    if not people and not named and person is None:
        reason = "no_match"
    elif list_qid and people and person is None:
        reason = "list_id_differs"
    elif picked_none_or_both:
        reason = "ambiguous"
    elif not named:
        reason = "wikidata_only"
    elif person is None:
        reason = "loc_only"
    elif linked is None or not _named_like(linked, names):
        reason = "p244_mismatch"
    elif (linked.born, linked.died) != (person.born, person.died):
        reason = "years_differ"
    elif list_lcnaf and linked.lcnaf_id != list_lcnaf:
        evidence.append(f"the list's LoC id {list_lcnaf} isn't the person's {linked.lcnaf_id}")
        reason = "list_id_differs"
    else:
        _accept(conn, row, person, linked)
        return EnrichResult(teacher_id, "accepted")
    if fetched and people:
        # The list's person, fetched directly, doesn't hold up while the search found others:
        # the list's id is the question, as before.
        reason, person = "list_id_differs", None

    one_loc = named[0] if len(named) == 1 else None
    if reason == "list_id_differs":
        # Offer what the sources found, not the list's id again (the evidence names both).
        found = person or _pick(people, key_works)
        if person is not None:
            found_loc = linked
        else:
            found_loc = next((r for r in named if found and r.lcnaf_id == found.lcnaf_id),
                             one_loc)
        suggestion = _suggestion(row, teacher, found, found_loc, evidence, list_ids=False)
    else:
        suggestion = _suggestion(row, teacher, person, one_loc, evidence)
    with conn:
        conn.execute("UPDATE teachers SET suggestion = ? WHERE teacher_id = ?",
                     (json.dumps(suggestion, ensure_ascii=False), teacher_id))
    outcome = "skipped" if suggestion["skipped"] else "suggested"
    return EnrichResult(teacher_id, outcome, reason, suggestion)


def export_suggestions_csv(conn: sqlite3.Connection) -> str:
    """Rows the owner can add to `authors.csv`: each suggestion, and each teacher whose ids or
    years the tool found (SRC-06: an accepted id is offered too)."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    rows = conn.execute(
        "SELECT * FROM teachers WHERE suggestion IS NOT NULL OR ids_from = ? OR dates_from = ?"
        " ORDER BY teacher_id", (TOOL, TOOL)).fetchall()
    for found in rows:
        row = dict(found)
        if row["suggestion"] is not None:
            s = json.loads(row["suggestion"])
        else:
            s = {"name": row["name"], "aliases": _json_list(row["aliases"]),
                 "dates": _dates(row["born"], row["died"]), "wikidata_qid": row["wikidata_qid"],
                 "lcnaf_id": row["lcnaf_id"], "evidence": ["found by the tool (both agree)"],
                 "to_add": []}
        writer.writerow([s["name"], "; ".join(s.get("aliases") or []), s.get("dates") or "",
                         s.get("wikidata_qid") or "", s.get("lcnaf_id") or "",
                         "; ".join(s.get("evidence") or []), "; ".join(s.get("to_add") or [])])
    return out.getvalue()


# --- helpers ---------------------------------------------------------------------------------


def _accept(conn: sqlite3.Connection, row: dict, person: WikidataPerson, linked: LocName) -> None:
    """Fill only what's missing; the list's own ids and years are never overwritten (the caller
    checked they equal what was found). An id the tool adds beside one the list gave (the LoC
    id beside a list Q-id, IN-13, or the Q-id beside a list LoC id) makes `ids_from`
    `resolved_by_tool`; the sync keeps it while the list's id stays the same."""
    qid, lcnaf, ids_from = row["wikidata_qid"], row["lcnaf_id"], row["ids_from"]
    if not qid or not lcnaf:
        qid, lcnaf, ids_from = qid or person.qid, lcnaf or linked.lcnaf_id, TOOL
    born, died, dates_from = row["born"], row["died"], row["dates_from"]
    if born is None or died is None:
        # Any year the teacher had already agrees (search_people checked it).
        born, died, dates_from = person.born, person.died, TOOL
    with conn:
        conn.execute(
            "UPDATE teachers SET wikidata_qid = ?, lcnaf_id = ?, ids_from = ?, born = ?,"
            " died = ?, dates_from = ?, suggestion = NULL WHERE teacher_id = ?",
            (qid, lcnaf, ids_from, born, died, dates_from, row["teacher_id"]),
        )


def _fetch_listed(client: Any, qid: str, teacher: _Teacher,
                  evidence: list[str]) -> WikidataPerson | None:
    """The list's Q-id itself, when it's a human agreeing with the teacher's years, else None."""
    try:
        person = fetch_person(client, qid)
    except ItemNotFoundError:
        evidence.append(f"Wikidata: the list's {qid} has no item")
        return None
    if not person.is_human or any(
            mine is not None and mine != theirs
            for mine, theirs in ((teacher.born, person.born), (teacher.died, person.died))):
        evidence.append(f"Wikidata: the list's {qid} isn't a human with the teacher's years")
        return None
    return person


def _pick(people: list[WikidataPerson], key_works: set[str]) -> WikidataPerson | None:
    """The one person, or the one the key works pick out (SRC-06b step 4), else None."""
    if len(people) == 1:
        return people[0]
    chosen = [p for p in people
              if any(normalise_name(w.title or "") in key_works for w in p.works)]
    return chosen[0] if len(chosen) == 1 else None


def _suggestion(row: dict, teacher: _Teacher, person: WikidataPerson | None,
                loc: LocName | None, evidence: list[str], *, list_ids: bool = True) -> dict:
    """What the owner could add: the list's own ids (unless `list_ids` is false: the list's id
    is the problem), else the one candidate on each side, and the teacher's own years, else
    the Wikidata person's, else the LoC record's. A year the teacher lacks is filled from the
    first of them whose years don't contradict the ones known (Neon R2-16: `b. 1854` and a
    person 1854-1948 give "1854-1948"). Nothing is stored on the teacher."""
    born, died = teacher.born, teacher.died
    for source in (person, loc):
        if source is None or (born is not None and died is not None):
            continue
        if born not in (None, source.born) or died not in (None, source.died):
            continue  # this source's years contradict the teacher's
        born = source.born if born is None else born
        died = source.died if died is None else died
    skipped = (not row["wikidata_qid"] and not row["lcnaf_id"]
               and (row["born"] is None or row["died"] is None))
    return {
        "name": teacher.name,
        "aliases": teacher.aliases,
        "dates": _dates(born, died),
        "wikidata_qid": (list_ids and row["wikidata_qid"]) or (person.qid if person else None),
        "lcnaf_id": (list_ids and row["lcnaf_id"]) or (loc.lcnaf_id if loc else None),
        "evidence": evidence,
        "skipped": skipped,
        "to_add": list(TO_ADD) if skipped else [],
    }


def _named_like(record: LocName, names: set[str]) -> bool:
    """A LoC record with both years whose heading, as `Forename Surname`, is a teacher's name."""
    return (record.born is not None and record.died is not None
            and normalise_name(heading_name(record.heading)) in names)


def _names(teacher: _Teacher) -> set[str]:
    return {normalise_name(n) for n in [teacher.name, *teacher.aliases]} - {""}


def _dates(born: int | None, died: int | None) -> str:
    """`authors.csv`'s form: `YYYY-YYYY`, `b. YYYY`, `d. YYYY` or empty."""
    if born is not None and died is not None:
        return f"{born}-{died}"
    if born is not None:
        return f"b. {born}"
    if died is not None:
        return f"d. {died}"
    return ""


def _json_list(text: str | None) -> list[str]:
    try:
        value = json.loads(text or "[]")
    except ValueError:
        return []
    return [str(v) for v in value] if isinstance(value, list) else []
