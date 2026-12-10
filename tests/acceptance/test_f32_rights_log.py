"""F-32 acceptance: the rights log (SRC-08, SRC-12).

Shapes this file fixes (the card names the module and the four functions; the rest is the test
author's plainest choice, named here):

- Module `portraits.sources.rights_log` defines:
  - `RightsEntry`: what a source hands the log for one original, built with keyword arguments.
    Its field names are F-04's `candidates` columns:
    - required: `teacher_id`, `source` (`commons`, `loc` or `wellcome`), `source_id` (the
      source's own id), `verdict` (`tier1`, `tier2`, `held` or `refused`: F-07's
      `LicenceVerdict.status`) and `seen_at` (a timezone-aware `datetime`, from `ctx.clock`);
    - optional, default None: `item_url`, `file_url`, `title`, `creator`, `date`, `licence`,
      `licence_kind`, `licence_url`, `licence_tier`, `credit`, `matched_by`, `matched_to`,
      `match_evidence`, `rights_evidence` (the rights statement quoted raw, a string),
      `verdict_reason`, `raw_record` (the source's record: a JSON-able dict), `preview_url`,
      `preview_sha256`, `width`, `height`, `format`, `sha256`.
  - `RightsRow`: one row of the log, with the same names as attributes, plus `candidate_id`,
    `first_seen` and `last_checked` (ISO 8601 text) and `outcome`. `raw_record` is the stored
    JSON parsed back.
  - `record_original(conn, entry) -> RightsRow`: writes the row into F-04's `candidates` table
    (the rights log; `raw_record` stored as JSON text) and commits.
    - **One row per original**, keyed by `(source, source_id)`. `candidate_id` is stable: the
      same pair always gives the same id, another pair another id.
    - **Its history:** the first record sets `first_seen` and `last_checked` to `seen_at`; a
      later record of the same original keeps `first_seen`, moves `last_checked` to its
      `seen_at` and updates the facts it gives. A fact the later record leaves None is kept:
      a `sha256` set once the original is downloaded isn't erased by a later sighting.
    - **SRC-08's never-blank fields:** an entry whose verdict isn't `refused` but whose
      `item_url`, `licence` or `credit` is None or blank is recorded as `refused`, with
      `licence_tier` None and a `verdict_reason` that contains the field's name as written
      here. An entry already `refused` (by its licence) keeps its own reason, credit or not.
      A `held` entry with no credit stays `held` with its own reason (ruling 2026-12-10,
      F-61: the never-blank credit applies to allowed originals).
    - An entry with no `source` or `source_id` (None or blank) can't be keyed: it raises
      `ValueError` naming the field, and writes nothing.
  - `find_refusal(conn, source, source_id) -> RightsRow | None`: the row when that original's
    verdict is `refused`; None for any other verdict (`held` included) and for an unknown one.
  - `list_held(conn) -> list[RightsRow]`: every row whose verdict is `held` (any order).
  - `export_rights_csv(conn) -> str`: the whole log as CSV text with a header row, one row per
    original, refusals included. The header has at least `candidate_id`, `teacher_id`, the
    SRC-08 fields (`source`, `source_id`, `item_url`, `file_url`, `title`, `creator`, `date`,
    `licence`, `licence_url`, `licence_tier`, `credit`, `matched_by`, `matched_to`,
    `match_evidence`, `medium`, `bytes`, `width`, `height`, `sha256`) and the SRC-12 fields
    (`rights_evidence`, `verdict`, `verdict_reason`, `outcome`, `raw_record`). None is written
    as an empty cell; `raw_record` holds the record's JSON. (`medium` and `bytes` have no column
    in `candidates`; their cells may be empty here: the pre-check and the download fill them
    in later cards.)

Test data: the originals in `tests/fixtures/f32/originals.json` (hand-made), whose rights come
from F-07's `tests/fixtures/f07/rights_strings.json`, read in place.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ORIGINALS = json.loads((FIXTURES / "f32" / "originals.json").read_text(encoding="utf-8"))
TEACHER = ORIGINALS["teacher"]

T0 = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC)
T1 = T0 + timedelta(days=7)
T2 = T0 + timedelta(days=14)
SHA = "ab" * 32

SRC08_FIELDS = [
    "source",
    "source_id",
    "item_url",
    "file_url",
    "title",
    "creator",
    "date",
    "licence",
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
    "sha256",
]
SRC12_FIELDS = ["rights_evidence", "verdict", "verdict_reason", "outcome", "raw_record"]


def _rights_strings() -> dict:
    table = json.loads((FIXTURES / "f07" / "rights_strings.json").read_text(encoding="utf-8"))
    return {e["id"]: e for e in table["entries"]}


def entry_fields(key: str, **changes) -> dict:
    """The RightsEntry keyword arguments for a fixture original, rights read from F-07's table."""
    original = ORIGINALS["originals"][key]
    rights = _rights_strings()[original["rights_id"]]
    verdict = rights["expected"]
    statement = rights["statements"][0]
    fields = {
        "teacher_id": TEACHER["teacher_id"],
        **original["entry"],
        "rights_evidence": statement,
        "licence": None if verdict == "refused" else statement,
        "licence_kind": rights["licence_kind"],
        "licence_url": rights["licence_url"],
        "licence_tier": {"tier1": 1, "tier2": 2}.get(verdict),
        "verdict": verdict,
        "verdict_reason": original["verdict_reason"],
        "seen_at": T0,
    }
    fields.update(changes)
    return fields


def make_entry(key: str, **changes):
    from portraits.sources.rights_log import RightsEntry

    return RightsEntry(**entry_fields(key, **changes))


def new_db(path: Path | None = None):
    from portraits.db.store import open_test_db

    conn = open_test_db(path)
    if not conn.execute(
        "SELECT 1 FROM teachers WHERE teacher_id = ?", (TEACHER["teacher_id"],)
    ).fetchone():
        cols = ", ".join(TEACHER)
        marks = ", ".join("?" for _ in TEACHER)
        conn.execute(f"INSERT INTO teachers ({cols}) VALUES ({marks})", list(TEACHER.values()))
        conn.commit()
    return conn


def count_rows(conn, where: str = "1 = 1", params: tuple = ()) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM candidates WHERE {where}", params).fetchone()[0]


def at(text: str) -> datetime:
    return datetime.fromisoformat(text)


# --- the card's examples ------------------------------------------------------------------


def test_f32_main_example_recording_the_same_original_twice_keeps_one_row_and_adds_to_its_history():
    from portraits.sources.rights_log import record_original

    conn = new_db()
    first = record_original(conn, make_entry("loc_tier1", seen_at=T0))
    second = record_original(conn, make_entry("loc_tier1", seen_at=T1))

    assert count_rows(conn) == 1
    assert second.candidate_id == first.candidate_id
    assert at(second.first_seen) == T0
    assert at(second.last_checked) == T1
    stored = conn.execute(
        "SELECT first_seen, last_checked FROM candidates WHERE candidate_id = ?",
        (first.candidate_id,),
    ).fetchone()
    assert at(stored["first_seen"]) == T0
    assert at(stored["last_checked"]) == T1


def test_f32_failure_example_a_candidate_missing_its_credit_line_is_refused_naming_the_field():
    from portraits.sources.rights_log import find_refusal, list_held, record_original

    conn = new_db()
    row = record_original(conn, make_entry("commons_tier2", credit=None))

    assert row.verdict == "refused"
    assert row.licence_tier is None
    assert "credit" in (row.verdict_reason or "")
    assert count_rows(conn) == 1
    found = find_refusal(conn, "commons", "M1000001")
    assert found is not None and found.verdict == "refused"
    assert list_held(conn) == []
    stored = conn.execute("SELECT verdict, licence_tier FROM candidates").fetchone()
    assert stored["verdict"] == "refused"
    assert stored["licence_tier"] is None


# --- one test per check -------------------------------------------------------------------


def test_f32_the_same_original_twice_keeps_one_row_keyed_by_source_source_id_and_sha256():
    from portraits.sources.rights_log import record_original

    conn = new_db()
    first = record_original(conn, make_entry("loc_tier1", seen_at=T0, sha256=None))
    assert first.sha256 is None

    # Downloaded: the same original now carries its SHA-256, on the same row.
    downloaded = record_original(conn, make_entry("loc_tier1", seen_at=T1, sha256=SHA))
    assert downloaded.candidate_id == first.candidate_id
    assert downloaded.sha256 == SHA

    # A later sighting without a download keeps the SHA-256 and the first sighting.
    later = record_original(conn, make_entry("loc_tier1", seen_at=T2, sha256=None))
    assert later.candidate_id == first.candidate_id
    assert later.sha256 == SHA
    assert at(later.first_seen) == T0
    assert at(later.last_checked) == T2
    assert count_rows(conn) == 1
    assert count_rows(conn, "sha256 = ?", (SHA,)) == 1

    # Another source id, or the same id at another source, is another original.
    other_id = record_original(conn, make_entry("loc_tier1", source_id="2004672144"))
    other_source = record_original(
        conn, make_entry("commons_tier2", source_id="2004672143", seen_at=T0)
    )
    ids = {first.candidate_id, other_id.candidate_id, other_source.candidate_id}
    assert len(ids) == 3
    assert count_rows(conn) == 3


def test_f32_a_refused_original_keeps_its_reason_and_find_refusal_finds_it_for_a_later_run(
    tmp_path,
):
    from portraits.sources.rights_log import find_refusal, record_original

    path = tmp_path / "rights.db"
    conn = new_db(path)
    reason = ORIGINALS["originals"]["commons_refused"]["verdict_reason"]
    record_original(conn, make_entry("commons_refused"))
    record_original(conn, make_entry("loc_tier1"))
    record_original(conn, make_entry("commons_held"))
    conn.close()

    # A later run, on its own connection.
    later = new_db(path)
    found = find_refusal(later, "commons", "M1000003")
    assert found is not None
    assert found.verdict == "refused"
    assert found.verdict_reason == reason
    assert found.rights_evidence == "CC BY-NC 2.0"
    assert found.licence is None and found.licence_tier is None
    assert found.raw_record == ORIGINALS["originals"]["commons_refused"]["entry"]["raw_record"]

    assert find_refusal(later, "loc", "2004672143") is None  # tier 1: not a refusal
    assert find_refusal(later, "commons", "M1000002") is None  # held: not a refusal
    assert find_refusal(later, "commons", "M9999999") is None  # never seen
    assert find_refusal(later, "loc", "M1000003") is None  # the id at another source


def test_f32_a_held_original_keeps_its_verdict_and_appears_in_list_held():
    from portraits.sources.rights_log import list_held, record_original

    conn = new_db()
    for key in ("loc_tier1", "commons_tier2", "commons_held", "commons_refused", "wellcome_tier1"):
        record_original(conn, make_entry(key))

    held = list_held(conn)
    assert [(r.source, r.source_id) for r in held] == [("commons", "M1000002")]
    row = held[0]
    assert row.verdict == "held"
    assert row.verdict_reason == ORIGINALS["originals"]["commons_held"]["verdict_reason"]
    assert row.licence == "CC BY-SA 1.0"
    assert row.rights_evidence == "CC BY-SA 1.0"
    assert row.licence_tier is None
    assert row.credit == ORIGINALS["originals"]["commons_held"]["entry"]["credit"]

    # Recorded again, it stays held and still appears once.
    record_original(conn, make_entry("commons_held", seen_at=T1))
    held = list_held(conn)
    assert [(r.source_id, r.verdict) for r in held] == [("M1000002", "held")]


@pytest.mark.parametrize("field", ["item_url", "licence", "credit"])
@pytest.mark.parametrize("missing", [None, "", "   "])
def test_f32_a_candidate_missing_its_item_link_licence_or_credit_line_is_refused_naming_the_field(
    field, missing
):
    from portraits.sources.rights_log import find_refusal, list_held, record_original

    conn = new_db()
    row = record_original(conn, make_entry("commons_tier2", **{field: missing}))
    assert row.verdict == "refused"
    assert row.licence_tier is None
    assert field in (row.verdict_reason or "")
    assert find_refusal(conn, "commons", "M1000001") is not None

    held = record_original(conn, make_entry("commons_held", **{field: missing}))
    if field == "credit":
        # A held original with no credit stays held, with its reason (ruling 2026-12-10, F-61).
        assert held.verdict == "held"
        assert held.verdict_reason == ORIGINALS["originals"]["commons_held"]["verdict_reason"]
        assert [r.source_id for r in list_held(conn)] == ["M1000002"]
        assert find_refusal(conn, "commons", "M1000002") is None
        assert count_rows(conn, "verdict = 'refused'") == 1
    else:
        # A held original missing its item link or licence is refused, and is no longer held.
        assert held.verdict == "refused"
        assert field in (held.verdict_reason or "")
        assert list_held(conn) == []
        assert count_rows(conn, "verdict = 'refused'") == 2


@pytest.mark.parametrize("field", ["source", "source_id"])
@pytest.mark.parametrize("missing", [None, ""])
def test_f32_a_candidate_missing_its_source_is_refused_naming_the_field_and_nothing_is_written(
    field, missing
):
    from portraits.sources.rights_log import record_original

    conn = new_db()
    with pytest.raises(ValueError, match=field):
        record_original(conn, make_entry("commons_tier2", **{field: missing}))
    assert count_rows(conn) == 0


def test_f32_every_src08_field_given_is_kept_in_the_rights_log():
    from portraits.sources.rights_log import record_original

    conn = new_db()
    for key in ORIGINALS["originals"]:
        fields = entry_fields(key, sha256=SHA if key == "loc_tier1" else None)
        row = record_original(conn, make_entry(key, sha256=fields["sha256"]))
        stored = conn.execute(
            "SELECT * FROM candidates WHERE candidate_id = ?", (row.candidate_id,)
        ).fetchone()
        assert stored is not None
        for name, value in fields.items():
            if name == "seen_at":
                continue
            if name == "raw_record":
                assert json.loads(stored["raw_record"]) == value, key
                assert row.raw_record == value, key
                continue
            assert stored[name] == value, f"{key}.{name}: stored {stored[name]!r}"
            assert getattr(row, name) == value, f"{key}.{name} on the row"
    assert count_rows(conn) == len(ORIGINALS["originals"])


def test_f32_the_csv_export_has_every_src08_and_src12_field_with_the_raw_record_kept_beside_it():
    from portraits.sources.rights_log import export_rights_csv, record_original

    conn = new_db()
    for key in ORIGINALS["originals"]:
        record_original(conn, make_entry(key, sha256=SHA if key == "loc_tier1" else None))
    record_original(conn, make_entry("loc_tier1", seen_at=T1))  # seen again: still one row
    record_original(
        conn, make_entry("commons_tier2", source_id="M1000009", credit=None)
    )  # refused for its missing credit

    text = export_rights_csv(conn)
    assert isinstance(text, str)
    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = reader.fieldnames or []
    missing = [
        f for f in ["candidate_id", "teacher_id", *SRC08_FIELDS, *SRC12_FIELDS] if f not in header
    ]
    assert missing == [], f"the CSV lacks {missing}"

    rows = list(reader)
    assert len(rows) == len(ORIGINALS["originals"]) + 1
    by_key = {(r["source"], r["source_id"]): r for r in rows}
    assert len(by_key) == len(rows)

    for key in ORIGINALS["originals"]:
        fields = entry_fields(key, sha256=SHA if key == "loc_tier1" else None)
        got = by_key[(fields["source"], fields["source_id"])]
        assert got["teacher_id"] == TEACHER["teacher_id"]
        assert json.loads(got["raw_record"]) == fields["raw_record"], key
        for name in (
            "item_url",
            "file_url",
            "title",
            "creator",
            "date",
            "licence",
            "licence_url",
            "credit",
            "matched_by",
            "matched_to",
            "match_evidence",
            "rights_evidence",
            "verdict",
            "verdict_reason",
            "sha256",
        ):
            want = "" if fields[name] is None else str(fields[name])
            assert got[name] == want, f"{key}.{name}: {got[name]!r}"
        for name in ("licence_tier", "width", "height"):
            want = "" if fields[name] is None else str(fields[name])
            assert got[name] == want, f"{key}.{name}: {got[name]!r}"

    refused = by_key[("commons", "M1000009")]
    assert refused["verdict"] == "refused"
    assert "credit" in refused["verdict_reason"]
    assert refused["licence_tier"] == ""
    # The LoC advisory, with its quotes, commas and brackets, comes back as given.
    assert (
        by_key[("loc", "2004672143")]["rights_evidence"]
        == _rights_strings()["s08"]["statements"][0]
    )
