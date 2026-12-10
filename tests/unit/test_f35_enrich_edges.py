"""F-35 builder's unit tests: LoC headings, partial years, refused ids and the export."""

from __future__ import annotations

import csv
import importlib.util
import io
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from portraits.sources.loc_names import _name, heading_name
from portraits.teachers.enrich import enrich_teacher, export_suggestions_csv

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f35"
NOW = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)


def _helpers():
    name = "f35_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "f35_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()


@pytest.mark.parametrize(
    ("heading", "plain", "years"),
    [
        ("Militz, Annie Rix, 1856-1924", "Annie Rix Militz", (1856, 1924)),
        ("Fillmore, Charles J., 1929-2014", "Charles J. Fillmore", (1929, 2014)),
        ("Fillmore, Charles W.", "Charles W. Fillmore", (None, None)),
        ("Towne, Elizabeth, 1865-", "Elizabeth Towne", (1865, None)),
        ("Plato", "Plato", (None, None)),
    ],
)
def test_f35_headings_give_a_plain_name_and_their_years(heading, plain, years):
    assert heading_name(heading) == plain
    record = _name("n1", heading)
    assert (record.born, record.died) == years


def test_f35_a_teacher_with_one_year_gets_both_marked_as_found_by_the_tool(tmp_path):
    conn = h.open_db(tmp_path / "db")
    h.insert_teacher(conn, "annie-rix-militz", "Annie Rix Militz", born=1856)
    client = h.make_client(tmp_path, h.Transport())

    assert enrich_teacher(conn, client, "annie-rix-militz").outcome == "accepted"
    row = h.teacher(conn, "annie-rix-militz")
    assert (row["born"], row["died"], row["dates_from"]) == (1856, 1924, "resolved_by_tool")


def test_f35_a_list_giving_part_of_what_the_tool_found_keeps_the_tools_values(tmp_path):
    from portraits.teachers.sync import sync_teachers

    conn = h.open_db(tmp_path / "db")
    undated = h.authors_csv("Annie Rix Militz,,,US,New Thought,1,active,20,,,,,")
    sync_teachers(conn, undated, client=h.make_client(tmp_path, h.Transport(), name="a"),
                  commit="1" * 40, now=NOW, enrich=True)
    partial = h.authors_csv("Annie Rix Militz,,b. 1856,US,New Thought,1,active,20,,,,,n80003501")
    second = h.Transport()
    report = sync_teachers(conn, partial, client=h.make_client(tmp_path, second, name="b"),
                           commit="2" * 40, now=NOW, enrich=True)

    row = h.teacher(conn, "annie-rix-militz")
    assert (row["wikidata_qid"], row["lcnaf_id"], row["ids_from"]) == (
        "Q9900003501", "n80003501", "resolved_by_tool")
    assert (row["born"], row["died"], row["dates_from"]) == (1856, 1924, "resolved_by_tool")
    assert second.count == 0
    assert report.eligibility["annie-rix-militz"] == "qid"


def test_f35_a_teacher_whose_list_id_was_refused_is_not_enriched(tmp_path):
    from portraits.teachers.sync import sync_teachers

    conn = h.open_db(tmp_path / "db")
    # Brooks's list id is Militz's item, whose years differ: refused (SRC-06a).
    text = h.authors_csv(
        "Nona L. Brooks,,1861-1945,US,New Thought,1,active,20,,,,Q9900003501,")
    transport = h.Transport()
    report = sync_teachers(conn, text, client=h.make_client(tmp_path, transport),
                           commit="1" * 40, now=NOW, enrich=True)

    assert report.refused_ids and report.eligibility["nona-l-brooks"] == "none"
    assert transport.to("id.loc.gov") == []
    assert h.teacher(conn, "nona-l-brooks")["suggestion"] is None


def test_f35_the_export_offers_teachers_the_tool_settled(tmp_path):
    conn = h.open_db(tmp_path / "db")
    h.insert_teacher(conn, "annie-rix-militz", "Annie Rix Militz")
    enrich_teacher(conn, h.make_client(tmp_path, h.Transport()), "annie-rix-militz")

    rows = list(csv.DictReader(io.StringIO(export_suggestions_csv(conn))))
    assert [(r["name"], r["dates"], r["wikidata_qid"], r["lcnaf_id"]) for r in rows] == [
        ("Annie Rix Militz", "1856-1924", "Q9900003501", "n80003501")]


def test_f35_an_unknown_teacher_raises(tmp_path):
    conn = h.open_db(tmp_path / "db")
    with pytest.raises(KeyError):
        enrich_teacher(conn, None, "nobody")
