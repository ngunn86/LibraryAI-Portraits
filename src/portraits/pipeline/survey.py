"""The coverage survey (SRC-14): what every source would find for each teacher, kept as a run."""

from __future__ import annotations

import dataclasses
import itertools
import json
import sqlite3
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from portraits.db.store import utc_iso

TIERS = ("tier1", "tier2", "held", "refused")
CANDIDATE_VERDICTS = ("tier1", "tier2")

# What the report keeps of each file found (F-09's `FoundCandidate` names).
FOUND_FIELDS = ("source", "source_id", "matched_by", "matched_to", "verdict", "verdict_reason",
                "licence", "licence_tier", "width", "height", "bytes")


@dataclass(frozen=True)
class SurveyTeacher:
    """A `teachers` row as the sources read it."""

    teacher_id: str
    name: str
    aliases: list[str]
    born: int | None
    died: int | None
    wikidata_qid: str | None
    lcnaf_id: str | None


@dataclass
class SurveyReport:
    """The survey's report; `dataclasses.asdict()` of it is what the `runs` row keeps."""

    run_id: int
    sources: list[str]
    teachers: list[dict]
    counts: dict
    by_source: dict[str, dict]
    no_candidate: list[str]
    pairs: dict[str, list[list[dict]]]


def survey_teachers(conn: sqlite3.Connection, teacher_id: str | None = None) -> list[SurveyTeacher]:
    """The teachers on the list (`on_list = 1`), or just the one named, in id order. A teacher
    whose list Wikidata id was refused (`ids_from = 'refused'`, SRC-06a) is left out until the
    owner fixes the list."""
    sql = ("SELECT * FROM teachers WHERE on_list = 1"
           " AND (ids_from IS NULL OR ids_from != 'refused')")
    params: tuple = ()
    if teacher_id is not None:
        sql += " AND teacher_id = ?"
        params = (teacher_id,)
    rows = conn.execute(sql + " ORDER BY teacher_id", params).fetchall()
    return [
        SurveyTeacher(
            teacher_id=r["teacher_id"], name=r["name"],
            aliases=list(json.loads(r["aliases"]) if r["aliases"] else []),
            born=r["born"], died=r["died"], wikidata_qid=r["wikidata_qid"],
            lcnaf_id=r["lcnaf_id"],
        )
        for r in rows
    ]


def _is_candidate(found: dict) -> bool:
    return found["verdict"] in CANDIDATE_VERDICTS


def _tally(found_by_teacher: list[list[dict]]) -> dict:
    """`teachers_with_candidates`, `candidates`, `by_rule` and `by_tier` over the files given."""
    by_rule: Counter[str] = Counter()
    by_tier: dict[str, int] = dict.fromkeys(TIERS, 0)
    with_candidates = 0
    for found in found_by_teacher:
        candidates = [f for f in found if _is_candidate(f)]
        with_candidates += bool(candidates)
        by_rule.update(str(f["matched_by"]) for f in candidates)
        for f in found:
            tier = str(f["verdict"])
            by_tier[tier] = by_tier.get(tier, 0) + 1
    return {
        "teachers_with_candidates": with_candidates,
        "candidates": sum(by_rule.values()),
        "by_rule": dict(by_rule),
        "by_tier": by_tier,
    }


def run_survey(
    conn: sqlite3.Connection,
    sources: Sequence[Any],
    teachers: Sequence[Any],
    *,
    client: Any,
    now: datetime,
) -> SurveyReport:
    """Ask each source's `find` about each teacher, and keep the report as a `runs` row.

    Only `find` is called: no file is downloaded, no model called, and nothing but the one
    `runs` row (kind `survey`, `ended` = `now`, `counts` as in the report) is written, after
    every source has answered."""
    names = [s.name for s in sources]
    # found[teacher index][source name] = the files that source returned, once each
    found: list[dict[str, list[dict]]] = []
    for teacher in teachers:
        per_source: dict[str, list[dict]] = {}
        for source in sources:
            seen: set[str] = set()
            files = []
            for c in source.find(client, teacher):
                if c.source_id in seen:
                    continue
                seen.add(c.source_id)
                files.append({f: getattr(c, f, None) for f in FOUND_FIELDS})
            per_source[source.name] = files
        found.append(per_source)

    every = [[f for name in names for f in per_source[name]] for per_source in found]
    counts = {"teachers": len(teachers), **_tally(every)}
    by_source = {name: _tally([per_source[name] for per_source in found]) for name in names}

    no_candidate: list[str] = []
    pairs: dict[str, list[list[dict]]] = {}
    for teacher, files in zip(teachers, every, strict=True):
        candidates = [{"source": f["source"], "source_id": f["source_id"]}
                      for f in files if _is_candidate(f)]
        if not candidates:
            no_candidate.append(teacher.teacher_id)
        elif len(candidates) >= 2:
            pairs[teacher.teacher_id] = [list(p) for p in itertools.combinations(candidates, 2)]

    with conn:
        run_id = conn.execute(
            "INSERT INTO runs (kind, started, ended, counts) VALUES ('survey', ?, ?, ?)",
            (utc_iso(now), utc_iso(now), json.dumps(counts, ensure_ascii=False)),
        ).lastrowid
        report = SurveyReport(
            run_id=run_id,
            sources=names,
            teachers=[
                {"teacher_id": t.teacher_id, "name": t.name, "found": files}
                for t, files in zip(teachers, every, strict=True)
            ],
            counts=counts,
            by_source=by_source,
            no_candidate=no_candidate,
            pairs=pairs,
        )
        conn.execute(
            "UPDATE runs SET report = ? WHERE run_id = ?",
            (json.dumps(dataclasses.asdict(report), ensure_ascii=False), run_id),
        )
    return report
