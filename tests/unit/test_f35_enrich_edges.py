"""F-35 builder's unit tests: LoC headings, partial years, refused ids and the export."""

from __future__ import annotations

import csv
import importlib.util
import io
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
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


# --- Review must-fix: the list's own ids are never overwritten (D-60) ----------------------


def test_f35_a_list_lcnaf_id_that_isnt_the_persons_is_kept_and_only_suggested(tmp_path):
    conn = h.open_db(tmp_path / "db")
    h.insert_teacher(conn, "annie-rix-militz", "Annie Rix Militz", lcnaf_id="n80003599")
    before = h.teacher(conn, "annie-rix-militz")

    result = enrich_teacher(conn, h.make_client(tmp_path, h.Transport()), "annie-rix-militz")

    assert (result.outcome, result.reason) == ("suggested", "list_id_differs")
    after = h.teacher(conn, "annie-rix-militz")
    assert {k: v for k, v in after.items() if k != "suggestion"} == {
        k: v for k, v in before.items() if k != "suggestion"}
    # The suggestion offers what the sources found; the evidence names the list's id too.
    assert (result.suggestion["wikidata_qid"], result.suggestion["lcnaf_id"]) == (
        "Q9900003501", "n80003501")
    evidence = " ".join(result.suggestion["evidence"])
    assert "n80003501" in evidence and "n80003599" in evidence


def test_f35_a_list_qid_that_isnt_the_person_found_is_kept_and_only_suggested(tmp_path):
    conn = h.open_db(tmp_path / "db")
    h.insert_teacher(conn, "annie-rix-militz", "Annie Rix Militz", wikidata_qid="Q9900003502")

    result = enrich_teacher(conn, h.make_client(tmp_path, h.Transport()), "annie-rix-militz")

    assert (result.outcome, result.reason) == ("suggested", "list_id_differs")
    row = h.teacher(conn, "annie-rix-militz")
    assert (row["wikidata_qid"], row["lcnaf_id"], row["born"], row["ids_from"]) == (
        "Q9900003502", None, None, "list")
    assert (result.suggestion["wikidata_qid"], result.suggestion["lcnaf_id"]) == (
        "Q9900003501", "n80003501")
    assert "Q9900003502" in " ".join(result.suggestion["evidence"])


@pytest.mark.parametrize(
    ("qid_cell", "lcnaf_cell", "expected_ids", "ids_from"),
    [
        ("", "n80003501", ("Q9900003501", "n80003501"), "resolved_by_tool"),
        ("Q9900003501", "", ("Q9900003501", "n80003501"), "resolved_by_tool"),
    ],
    ids=["list_gives_lcnaf", "list_gives_qid"],
)
def test_f35_a_list_id_that_matches_is_kept_the_rest_is_filled_and_a_second_sync_asks_nothing(
    tmp_path, qid_cell, lcnaf_cell, expected_ids, ids_from
):
    from portraits.teachers.sync import sync_teachers

    conn = h.open_db(tmp_path / "db")
    text = h.authors_csv(
        f"Annie Rix Militz,,,US,New Thought,1,active,20,,,,{qid_cell},{lcnaf_cell}")
    sync_teachers(conn, text, client=h.make_client(tmp_path, h.Transport(), name="a"),
                  commit="1" * 40, now=NOW, enrich=True)
    row = h.teacher(conn, "annie-rix-militz")
    assert (row["wikidata_qid"], row["lcnaf_id"]) == expected_ids
    assert row["ids_from"] == ids_from
    assert (row["born"], row["died"], row["dates_from"]) == (1856, 1924, "resolved_by_tool")

    second = h.Transport()
    sync_teachers(conn, text, client=h.make_client(tmp_path, second, name="b"),
                  commit="1" * 40, now=NOW, enrich=True)
    assert second.to("id.loc.gov") == []
    assert [p for p in second.params() if p.get("action") == "wbsearchentities"] == []
    again = h.teacher(conn, "annie-rix-militz")
    assert {k: again[k] for k in row if k not in ("list_row", "last_seen")} == {
        k: row[k] for k in row if k not in ("list_row", "last_seen")}


# --- Review should-fix: the list's years contradict what the tool found ---------------------


def test_f35_list_years_that_contradict_the_tools_drop_its_ids_and_search_again(tmp_path):
    from portraits.teachers.sync import sync_teachers

    conn = h.open_db(tmp_path / "db")
    undated = h.authors_csv("Annie Rix Militz,,,US,New Thought,1,active,20,,,,,")
    sync_teachers(conn, undated, client=h.make_client(tmp_path, h.Transport(), name="a"),
                  commit="1" * 40, now=NOW, enrich=True)
    assert h.teacher(conn, "annie-rix-militz")["ids_from"] == "resolved_by_tool"

    other = h.authors_csv("Annie Rix Militz,,1860-1930,US,New Thought,1,active,20,,,,,")
    report = sync_teachers(conn, other, client=h.make_client(tmp_path, h.Transport(), name="b"),
                           commit="2" * 40, now=NOW, enrich=True)

    row = h.teacher(conn, "annie-rix-militz")
    assert (row["wikidata_qid"], row["lcnaf_id"], row["ids_from"]) == (None, None, "none")
    assert (row["born"], row["died"], row["dates_from"]) == (1860, 1930, "list")
    assert report.eligibility["annie-rix-militz"] == "lcnaf_or_years"


# --- Review should-fix: one teacher's failure doesn't stop the rest ---------------------------


class _LocDownForMilitz(h.Transport):
    """id.loc.gov can't be reached when Militz is searched for."""

    def _handle(self, request):
        if request.url.host == "id.loc.gov" and "Militz" in str(request.url):
            with self._lock:
                self.requests.append(request)
            raise httpx.ConnectError("refused", request=request)
        return super()._handle(request)


def test_f35_a_source_failing_for_one_teacher_is_reported_and_the_others_are_enriched(tmp_path):
    from portraits.teachers.sync import sync_teachers

    conn = h.open_db(tmp_path / "db")
    text = h.authors_csv(
        "Annie Rix Militz,,,US,New Thought,1,active,20,,,,,",
        "Horatio W. Dresser,,1866-1954,US,New Thought,1,active,18,,,,,",
    )
    report = sync_teachers(conn, text, client=h.make_client(tmp_path, _LocDownForMilitz()),
                           commit="1" * 40, now=NOW, enrich=True)

    assert [f["teacher_id"] for f in report.enrich_failures] == ["annie-rix-militz"]
    assert report.enrich_failures[0]["error"]
    militz = h.teacher(conn, "annie-rix-militz")
    assert (militz["wikidata_qid"], militz["born"], militz["suggestion"]) == (None, None, None)
    assert report.eligibility["annie-rix-militz"] == "none"
    dresser = h.teacher(conn, "horatio-w-dresser")
    assert (dresser["wikidata_qid"], dresser["ids_from"]) == ("Q9900003502", "resolved_by_tool")
    assert report.eligibility["horatio-w-dresser"] == "qid"


def test_f35_a_list_that_later_gives_both_ids_gives_its_own(tmp_path):
    from portraits.teachers.sync import sync_teachers

    conn = h.open_db(tmp_path / "db")
    qid_only = h.authors_csv("Annie Rix Militz,,,US,New Thought,1,active,20,,,,Q9900003501,")
    sync_teachers(conn, qid_only, client=h.make_client(tmp_path, h.Transport(), name="a"),
                  commit="1" * 40, now=NOW, enrich=True)
    both = h.authors_csv(
        "Annie Rix Militz,,,US,New Thought,1,active,20,,,,Q9900003501,n80003501")
    sync_teachers(conn, both, client=h.make_client(tmp_path, h.Transport(), name="b"),
                  commit="2" * 40, now=NOW, enrich=True)

    row = h.teacher(conn, "annie-rix-militz")
    assert (row["wikidata_qid"], row["lcnaf_id"], row["ids_from"]) == (
        "Q9900003501", "n80003501", "list")
    assert (row["born"], row["died"], row["dates_from"]) == (1856, 1924, "resolved_by_tool")
