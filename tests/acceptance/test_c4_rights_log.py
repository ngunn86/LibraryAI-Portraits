"""C4 regression tests for Neon R2-10 (the rights log's part) and R2-18.

Gemini Neon's round 2 audit, as triaged in `brain/reviews/phases-1-4-round2-triage.md`:

- R2-10, log part (SRC-08, SRC-11, SRC-14): "`credit` joins the log's judgement fields, and a
  refusal for missing fields clears the licence fields and the credit".
- R2-18 (SRC-12): `find_refusal` looks the original up by `candidate_id`, not by scanning.

Shapes (F-32's, unchanged): `portraits.sources.rights_log.record_original(conn, entry) ->
RightsRow`, `RightsEntry`, `find_refusal(conn, source, source_id) -> RightsRow | None`,
`export_rights_csv(conn) -> str`, `candidate_id_for(source, source_id)`.

- A later record's `credit` replaces the stored one as part of the judgement, even when it is
  None: a re-check refused with no credit leaves `credit` NULL in `candidates`, in the returned
  row and in the CSV.
- A tier 1 or tier 2 entry refused by SRC-08 for a missing `item_url`, `licence` or `credit`
  is stored with `licence`, `licence_kind`, `licence_url`, `licence_tier` and `credit` all
  NULL (first sighting and re-check alike); its `verdict_reason` still names what was missing.
- `find_refusal`'s query, run under `EXPLAIN QUERY PLAN` (captured with the connection's trace
  callback, which gives the SQL with its values), searches `candidates` by its primary key
  (`candidate_id=?`) and never scans it.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "b2e"
T0 = datetime(2026, 12, 12, 2, 0, tzinfo=UTC)
T1 = T0 + timedelta(days=31)
LICENCE_FIELDS = ("licence", "licence_kind", "licence_url", "licence_tier", "credit")


def _helpers():
    name = "b2e_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "b2e_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()


@pytest.fixture
def conn():
    from portraits.db.store import open_test_db

    c = open_test_db(None)
    h.insert_teacher(c, "emmet-fox", "Emmet Fox", born=1886, died=1951,
                     wikidata_qid="Q9900003509")
    yield c
    c.close()


def _entry(**fields):
    from portraits.sources.rights_log import RightsEntry

    base = {
        "teacher_id": "emmet-fox",
        "source": "commons",
        "source_id": "M2600042",
        "seen_at": T0,
        "item_url": "https://commons.wikimedia.org/wiki/File:Emmet_Fox_1935.jpg",
        "file_url": "https://upload.wikimedia.org/wikipedia/commons/4/42/Emmet_Fox_1935.jpg",
        "title": "Emmet Fox, 1935",
        "licence": "CC BY 4.0",
        "licence_kind": "cc-by",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "licence_tier": 2,
        "credit": "Emmet Fox, 1935. Photo by A. Example, CC BY 4.0, via Wikimedia Commons.",
        "rights_evidence": "LicenseShortName: CC BY 4.0",
        "verdict": "tier2",
        "matched_by": "commons_p180",
        "matched_to": "Q9900003509",
    }
    base.update(fields)
    return RightsEntry(**base)


def _stored(conn) -> dict:
    rows = conn.execute("SELECT * FROM candidates").fetchall()
    assert len(rows) == 1
    return dict(rows[0])


def _csv_row(conn) -> dict:
    from portraits.sources.rights_log import export_rights_csv

    rows = list(csv.DictReader(io.StringIO(export_rights_csv(conn))))
    assert len(rows) == 1
    return rows[0]


# --- R2-10: the stale credit ---------------------------------------------------------------


def test_c4_a_later_refusal_clears_the_stored_credit(conn):
    """Neon R2-10 (log): logged tier 2 with a credit on day 1, re-licensed CC BY-NC on day 31
    (refused, no credit): the old credit doesn't stay in `candidates` or `rights-log.csv`."""
    from portraits.sources.rights_log import record_original

    record_original(conn, _entry())
    assert _stored(conn)["credit"] is not None

    row = record_original(conn, _entry(
        seen_at=T1, verdict="refused", verdict_reason="licence CC BY-NC 4.0 not allowed",
        licence=None, licence_kind=None, licence_url=None, licence_tier=None, credit=None,
        rights_evidence="LicenseShortName: CC BY-NC 4.0"))

    stored = _stored(conn)
    assert stored["verdict"] == "refused"
    assert {f: stored[f] for f in LICENCE_FIELDS} == dict.fromkeys(LICENCE_FIELDS)
    assert row.credit is None
    assert _csv_row(conn)["credit"] == ""


# --- R2-10: a refusal for missing fields ---------------------------------------------------


@pytest.mark.parametrize(
    ("missing", "named"),
    [({"item_url": None}, "item_url"), ({"credit": None}, "credit"),
     ({"licence": None}, "licence")],
    ids=["no_item_url", "no_credit", "no_licence"],
)
def test_c4_a_refusal_for_missing_fields_clears_the_licence_fields_and_the_credit(
    conn, missing, named
):
    """Neon R2-10 (log): SRC-08 refuses a tier 2 entry with a blank field; the refused row
    keeps no licence, licence kind, licence URL, tier or credit."""
    from portraits.sources.rights_log import record_original

    row = record_original(conn, _entry(**missing))

    stored = _stored(conn)
    assert stored["verdict"] == "refused"
    assert named in stored["verdict_reason"]
    assert {f: stored[f] for f in LICENCE_FIELDS} == dict.fromkeys(LICENCE_FIELDS)
    assert {f: getattr(row, f) for f in LICENCE_FIELDS} == dict.fromkeys(LICENCE_FIELDS)
    exported = _csv_row(conn)
    assert {f: exported[f] for f in LICENCE_FIELDS} == dict.fromkeys(LICENCE_FIELDS, "")


def test_c4_a_recheck_refused_for_a_missing_field_clears_what_the_first_sighting_allowed(conn):
    """Neon R2-10 (log): an allowed row re-checked with its item URL gone is refused, and its
    earlier licence and credit go with the refusal."""
    from portraits.sources.rights_log import record_original

    record_original(conn, _entry())
    record_original(conn, _entry(seen_at=T1, item_url=None))

    stored = _stored(conn)
    assert stored["verdict"] == "refused"
    assert "item_url" in stored["verdict_reason"]
    assert {f: stored[f] for f in LICENCE_FIELDS} == dict.fromkeys(LICENCE_FIELDS)


# --- R2-18: find_refusal by the primary key ------------------------------------------------


def test_c4_find_refusal_finds_only_a_refused_original(conn):
    """Neon R2-18: the lookup by `candidate_id` gives the same answers as before."""
    from portraits.sources.rights_log import candidate_id_for, find_refusal, record_original

    record_original(conn, _entry(source_id="M1"))
    record_original(conn, _entry(source_id="M2", verdict="refused", licence=None,
                                 licence_kind=None, licence_url=None, licence_tier=None,
                                 credit=None, verdict_reason="licence not allowed"))
    record_original(conn, _entry(source="loc", source_id="M2",
                                 item_url="https://www.loc.gov/item/2026000002/"))

    found = find_refusal(conn, "commons", "M2")
    assert found is not None
    assert found.candidate_id == candidate_id_for("commons", "M2")
    assert found.verdict == "refused"
    assert find_refusal(conn, "commons", "M1") is None
    assert find_refusal(conn, "loc", "M2") is None
    assert find_refusal(conn, "commons", "M9") is None


def test_c4_find_refusal_searches_by_the_primary_key_without_scanning_candidates(conn):
    """Neon R2-18: `find_refusal` uses `candidates`' primary key instead of a full scan."""
    from portraits.sources.rights_log import find_refusal, record_original

    record_original(conn, _entry(source_id="M2", verdict="refused", licence=None,
                                 licence_kind=None, licence_url=None, licence_tier=None,
                                 credit=None, verdict_reason="licence not allowed"))
    seen: list[str] = []
    conn.set_trace_callback(seen.append)
    try:
        assert find_refusal(conn, "commons", "M2") is not None
    finally:
        conn.set_trace_callback(None)

    queries = [s for s in seen
               if s.lstrip().upper().startswith("SELECT") and "candidates" in s.lower()]
    assert queries, f"find_refusal ran no query on candidates: {seen}"
    for sql in queries:
        plan = [r[3] for r in conn.execute(f"EXPLAIN QUERY PLAN {sql}").fetchall()]
        assert not any(p.upper().startswith("SCAN CANDIDATES") for p in plan), plan
        assert any("candidate_id=?" in p for p in plan), plan
