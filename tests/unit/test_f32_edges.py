"""F-32 builder's unit tests: the rights log's edge cases."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from portraits.db.store import open_test_db
from portraits.sources.rights_log import (
    RightsEntry,
    export_rights_csv,
    find_refusal,
    record_original,
)

T0 = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC)


def _db():
    conn = open_test_db()
    conn.execute("INSERT INTO teachers (teacher_id, name) VALUES ('t1', 'T One')")
    conn.commit()
    return conn


def _entry(**changes) -> RightsEntry:
    fields = {
        "teacher_id": "t1",
        "source": "commons",
        "source_id": "M1",
        "verdict": "tier1",
        "seen_at": T0,
        "item_url": "https://commons.wikimedia.org/wiki/File:X.jpg",
        "licence": "Public domain",
        "licence_tier": 1,
        "credit": "X, 1900. Photographer unknown. Wikimedia Commons. Public domain.",
        "title": "X",
    }
    fields.update(changes)
    return RightsEntry(**fields)


def test_f32_unit_a_later_good_record_replaces_a_refusal_for_a_missing_field():
    conn = _db()
    record_original(conn, _entry(credit=None))
    assert find_refusal(conn, "commons", "M1") is not None
    row = record_original(conn, _entry(seen_at=T0 + timedelta(days=1)))
    assert row.verdict == "tier1"
    assert row.verdict_reason is None
    assert row.licence_tier == 1
    assert row.credit is not None
    assert find_refusal(conn, "commons", "M1") is None


def test_f32_unit_every_missing_field_is_named_in_the_reason():
    conn = _db()
    row = record_original(conn, _entry(item_url=" ", licence=None, credit=""))
    for name in ("item_url", "licence", "credit"):
        assert name in row.verdict_reason


def test_f32_unit_a_blank_fact_never_overwrites_a_stored_one():
    conn = _db()
    record_original(conn, _entry())
    row = record_original(conn, _entry(title="   ", seen_at=T0 + timedelta(days=1)))
    assert row.title == "X"


def test_f32_unit_an_unknown_verdict_or_a_naive_time_writes_nothing():
    conn = _db()
    with pytest.raises(ValueError):
        record_original(conn, _entry(verdict="maybe"))
    with pytest.raises(ValueError):
        record_original(conn, _entry(seen_at=datetime(2026, 12, 9)))
    assert conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 0


def test_f32_unit_an_out_of_order_sighting_does_not_move_last_checked_back():
    conn = _db()
    record_original(conn, _entry(seen_at=T0 + timedelta(days=2)))
    row = record_original(conn, _entry(seen_at=T0))
    assert datetime.fromisoformat(row.last_checked) == T0 + timedelta(days=2)


def test_f32_unit_an_empty_log_exports_just_the_header():
    text = export_rights_csv(_db())
    assert text.count("\n") == 1
    assert text.startswith("candidate_id,teacher_id,source,source_id,")


def test_f32_unit_medium_and_bytes_are_kept_and_exported():
    import csv
    import io

    conn = _db()
    record_original(conn, _entry())
    row = record_original(
        conn, _entry(medium="photograph", bytes=812345, seen_at=T0 + timedelta(days=1))
    )
    assert (row.medium, row.bytes) == ("photograph", 812345)
    later = record_original(conn, _entry(seen_at=T0 + timedelta(days=2)))
    assert (later.medium, later.bytes) == ("photograph", 812345)
    stored = conn.execute("SELECT medium, bytes FROM candidates").fetchone()
    assert (stored["medium"], stored["bytes"]) == ("photograph", 812345)
    (got,) = csv.DictReader(io.StringIO(export_rights_csv(conn), newline=""))
    assert (got["medium"], got["bytes"]) == ("photograph", "812345")


def test_f32_unit_a_row_keeps_the_teacher_it_was_first_found_for():
    conn = _db()
    conn.execute("INSERT INTO teachers (teacher_id, name) VALUES ('t2', 'T Two')")
    conn.commit()
    record_original(conn, _entry())
    row = record_original(conn, _entry(teacher_id="t2", seen_at=T0 + timedelta(days=1)))
    assert row.teacher_id == "t1"


def test_f32_unit_a_refusal_on_update_does_not_keep_the_earlier_licence():
    conn = _db()
    record_original(conn, _entry(licence_kind="public_domain", licence_url="https://x.example/pd"))
    row = record_original(
        conn,
        _entry(
            verdict="refused",
            licence=None,
            licence_tier=None,
            verdict_reason="non-commercial licence is refused (SRC-02)",
            seen_at=T0 + timedelta(days=1),
        ),
    )
    assert row.verdict == "refused"
    assert (row.licence, row.licence_kind, row.licence_url, row.licence_tier) == (None,) * 4


def test_f32_unit_an_unknown_source_writes_nothing():
    conn = _db()
    with pytest.raises(ValueError, match="source"):
        record_original(conn, _entry(source="flickr"))
    assert conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 0
