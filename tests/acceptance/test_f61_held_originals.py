"""F-61 acceptance: a held original stays held without a credit (SRC-02, SRC-08).

Checks covered (one test each, named with the check's words), plus the card's main and failure
examples:

- a held original with no credit is stored as `held` with its reason, and `list_held` returns
  it; `find_refusal` returns None for it;
- an allowed (tier 1 or tier 2) original with no credit is still stored as `refused`, naming the
  missing field.

Shapes this file fixes (nothing new: F-07's and F-32's names, as built):

- The verdict comes from F-07's `portraits.sources.licences.classify_licence(RightsEvidence(
  source=..., statements=(...,), licence_url=...))`; its `status`, `tier`, `licence`,
  `licence_kind` and `reason` fill the entry's `verdict`, `licence_tier`, `licence`,
  `licence_kind` and `verdict_reason`. "CC BY-SA 1.0" is held (SRC-02).
- F-32's `portraits.sources.rights_log`: `RightsEntry`, `record_original(conn, entry) ->
  RightsRow`, `list_held(conn)`, `find_refusal(conn, source, source_id)`; the database from
  `portraits.db.store.open_test_db()`.
- **The rule after F-61:** a `held` entry whose `credit` is None or blank is stored as `held`,
  keeping its own `verdict_reason` (the classifier's reason) and its licence; its `credit` is
  stored as None. A credit is needed only to use an original, and a held one isn't used until
  the owner allows it. An allowed entry (`tier1`, `tier2`) with no credit is still stored as
  `refused`, `licence_tier` None, with a `verdict_reason` containing the word `credit`
  (SRC-08). This card changes nothing for a missing `item_url` or `licence`.

Test data: the teacher and the held and allowed originals of F-32's
`tests/fixtures/f32/originals.json`, read in place; their rights are classified here by F-07's
classifier, not read from the fixture's verdicts.

Note for the conductor: F-32's locked test
`test_f32_a_candidate_missing_its_item_link_licence_or_credit_line_is_refused_naming_the_field`
asserts that a held original missing its credit is refused; with `field="credit"` it contradicts
this card and needs a ruling (and its test author) once F-61 is built.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
F32 = json.loads((FIXTURES / "f32" / "originals.json").read_text(encoding="utf-8"))
TEACHER = F32["teacher"]

T0 = datetime(2026, 12, 10, 2, 0, 0, tzinfo=UTC)
T1 = T0 + timedelta(days=7)

# The rights each original gives, as its source would hand them to F-07's classifier.
RIGHTS = {
    "commons_held": ("commons", "CC BY-SA 1.0", "https://creativecommons.org/licenses/by-sa/1.0"),
    "commons_tier2": ("commons", "CC BY-SA 3.0", "https://creativecommons.org/licenses/by-sa/3.0"),
    "loc_tier1": ("loc", "No known restrictions on publication.", None),
}


def new_db():
    from portraits.db.store import open_test_db

    conn = open_test_db()
    cols = ", ".join(TEACHER)
    marks = ", ".join("?" for _ in TEACHER)
    conn.execute(f"INSERT INTO teachers ({cols}) VALUES ({marks})", list(TEACHER.values()))
    conn.commit()
    return conn


def classify(key: str):
    from portraits.sources.licences import RightsEvidence, classify_licence

    source, statement, url = RIGHTS[key]
    return classify_licence(RightsEvidence(source=source, statements=(statement,), licence_url=url))


def make_entry(key: str, **changes):
    from portraits.sources.rights_log import RightsEntry

    verdict = classify(key)
    fields = {
        "teacher_id": TEACHER["teacher_id"],
        **F32["originals"][key]["entry"],
        "rights_evidence": RIGHTS[key][1],
        "verdict": verdict.status,
        "licence_tier": verdict.tier,
        "licence": verdict.licence,
        "licence_kind": verdict.licence_kind,
        "licence_url": RIGHTS[key][2],
        "verdict_reason": verdict.reason,
        "seen_at": T0,
    }
    fields.update(changes)
    return RightsEntry(**fields)


def stored(conn, source: str, source_id: str):
    return conn.execute(
        "SELECT verdict, verdict_reason, licence, licence_tier, credit FROM candidates "
        "WHERE source = ? AND source_id = ?",
        (source, source_id),
    ).fetchone()


def test_f61_the_classifier_holds_cc_by_sa_1_0():
    verdict = classify("commons_held")
    assert verdict.status == "held"
    assert verdict.tier is None
    assert verdict.reason  # a held verdict says why


# --- the card's main example and its first check ----------------------------------------


@pytest.mark.parametrize("missing", [None, "", "   "])
def test_f61_a_held_original_with_no_credit_is_stored_as_held_with_its_reason_and_listed_held(
    missing,
):
    from portraits.sources.rights_log import find_refusal, list_held, record_original

    conn = new_db()
    reason = classify("commons_held").reason
    row = record_original(conn, make_entry("commons_held", credit=missing))

    assert row.verdict == "held"
    assert row.verdict_reason == reason
    assert row.licence == "CC BY-SA 1.0"
    assert row.licence_tier is None
    assert row.credit is None

    db = stored(conn, "commons", "M1000002")
    assert db["verdict"] == "held"
    assert db["verdict_reason"] == reason
    assert db["licence"] == "CC BY-SA 1.0"
    assert db["credit"] is None

    held = list_held(conn)
    assert [(r.source, r.source_id, r.verdict) for r in held] == [("commons", "M1000002", "held")]
    assert held[0].verdict_reason == reason
    assert find_refusal(conn, "commons", "M1000002") is None
    refused = conn.execute("SELECT COUNT(*) FROM candidates WHERE verdict = 'refused'")
    assert refused.fetchone()[0] == 0


def test_f61_failure_example_a_held_original_never_turns_into_refused_for_a_missing_credit():
    from portraits.sources.rights_log import find_refusal, list_held, record_original

    conn = new_db()
    reason = classify("commons_held").reason
    # First seen with its credit, then seen again without one: still held, still one row.
    record_original(conn, make_entry("commons_held"))
    again = record_original(conn, make_entry("commons_held", credit=None, seen_at=T1))

    assert again.verdict == "held"
    assert again.verdict_reason == reason
    assert find_refusal(conn, "commons", "M1000002") is None
    assert [r.source_id for r in list_held(conn)] == ["M1000002"]
    assert conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 1


# --- the second check -------------------------------------------------------------------


@pytest.mark.parametrize("key, source, source_id, tier", [
    ("loc_tier1", "loc", "2004672143", 1),
    ("commons_tier2", "commons", "M1000001", 2),
])
@pytest.mark.parametrize("missing", [None, ""])
def test_f61_an_allowed_original_with_no_credit_is_still_stored_as_refused_naming_the_missing_field(
    key, source, source_id, tier, missing,
):
    from portraits.sources.rights_log import find_refusal, list_held, record_original

    assert classify(key).tier == tier  # allowed by its licence

    conn = new_db()
    row = record_original(conn, make_entry(key, credit=missing))

    assert row.verdict == "refused"
    assert row.licence_tier is None
    assert "credit" in (row.verdict_reason or "")
    db = stored(conn, source, source_id)
    assert db["verdict"] == "refused"
    assert db["licence_tier"] is None
    assert "credit" in (db["verdict_reason"] or "")
    found = find_refusal(conn, source, source_id)
    assert found is not None and found.verdict == "refused"
    assert list_held(conn) == []


def test_f61_held_and_allowed_originals_without_credits_side_by_side():
    from portraits.sources.rights_log import find_refusal, list_held, record_original

    conn = new_db()
    record_original(conn, make_entry("commons_tier2", credit=None))
    record_original(conn, make_entry("commons_held", credit=None))
    record_original(conn, make_entry("loc_tier1"))  # credited: allowed and kept

    assert [r.source_id for r in list_held(conn)] == ["M1000002"]
    assert find_refusal(conn, "commons", "M1000001") is not None
    assert find_refusal(conn, "commons", "M1000002") is None
    assert find_refusal(conn, "loc", "2004672143") is None
    assert stored(conn, "loc", "2004672143")["verdict"] == "tier1"
