"""B2E regression tests, part 3: a shared photograph's match provenance (Neon 2.7).

Shape (F-32's `record_original(conn, entry) -> RightsRow` and `RightsEntry`, unchanged): when an
original already in the rights log is recorded again for **another** teacher, the row stays with
the first teacher (ruling F-32) and keeps that teacher's `matched_by`, `matched_to` and
`match_evidence`; the file, licence and verification facts, and `last_checked`, still move on.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "b2e"
T0 = datetime(2026, 12, 10, 2, 0, tzinfo=UTC)
T1 = T0 + timedelta(days=7)
SHA = "cd" * 32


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


def _entry(**fields):
    from portraits.sources.rights_log import RightsEntry

    base = {
        "source": "commons",
        "source_id": "M2600001",
        "item_url": "https://commons.wikimedia.org/wiki/File:Charles_and_Myrtle_Fillmore.jpg",
        "file_url": "https://upload.wikimedia.org/wikipedia/commons/2/26/"
                    "Charles_and_Myrtle_Fillmore.jpg",
        "title": "Charles and Myrtle Fillmore",
        "licence": "Public domain",
        "licence_kind": "pd",
        "licence_tier": 1,
        "credit": "Charles and Myrtle Fillmore, c. 1890. Photographer unknown. Public domain, "
                  "via Wikimedia Commons.",
        "rights_evidence": "Public domain",
        "verdict": "tier1",
    }
    base.update(fields)
    return RightsEntry(**base)


def test_b2e_a_shared_photograph_found_for_a_second_teacher_keeps_the_first_teachers_match():
    """Neon 2.7: Myrtle's sighting doesn't overwrite Charles's match provenance."""
    from portraits.db.store import open_test_db
    from portraits.sources.rights_log import record_original

    conn = open_test_db(None)
    h.insert_teacher(conn, "charles-fillmore", "Charles Fillmore", born=1854, died=1948,
                     wikidata_qid="Q9900002611")
    h.insert_teacher(conn, "myrtle-fillmore", "Myrtle Fillmore", born=1845, died=1931,
                     wikidata_qid="Q9900002612")

    first = record_original(conn, _entry(
        teacher_id="charles-fillmore", seen_at=T0, matched_by="commons_p180",
        matched_to="Q9900002611", match_evidence="depicts (P180) Q9900002611"))
    second = record_original(conn, _entry(
        teacher_id="myrtle-fillmore", seen_at=T1, matched_by="commons_category",
        matched_to="Q9900002612", match_evidence="in the category of Q9900002612",
        sha256=SHA, width=1800, height=2400))

    assert second.candidate_id == first.candidate_id
    stored = dict(conn.execute("SELECT * FROM candidates").fetchone())
    assert conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 1
    assert stored["teacher_id"] == "charles-fillmore"
    assert (stored["matched_by"], stored["matched_to"], stored["match_evidence"]) == (
        "commons_p180", "Q9900002611", "depicts (P180) Q9900002611")
    assert (second.matched_by, second.matched_to, second.match_evidence) == (
        "commons_p180", "Q9900002611", "depicts (P180) Q9900002611")
    # The file's own facts still move on.
    assert stored["sha256"] == SHA
    assert (stored["width"], stored["height"]) == (1800, 2400)
    assert stored["last_checked"] > stored["first_seen"]
