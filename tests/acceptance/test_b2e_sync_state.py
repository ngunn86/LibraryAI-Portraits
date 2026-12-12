"""B2E regression tests, part 1: the sync's stored state (Neon 2.6, parts 1, 2 and 4).

Shapes (F-31's and F-35's, unchanged; the triage's accepted fix for 2.6 adds one value):

- `portraits.teachers.sync.sync_teachers(conn, csv_text, *, client, commit, now, enrich=False)`.
- Part 1: a teacher who no longer needs enrichment (a Wikidata id and both years) after a sync
  has `suggestion` NULL, whether or not the sync enriches, and isn't exported by
  `portraits.teachers.enrich.export_suggestions_csv(conn)`.
- Part 2: when the list gives both years, `dates_from` is `"list"` (not `"resolved_by_tool"`),
  even when they equal the years the tool found.
- Part 4 (*claude*, the triage): a list Wikidata id refused by SRC-06a is stored as
  `ids_from = "refused"` (no new column), and
  `portraits.pipeline.survey.survey_teachers(conn, teacher_id=None)` leaves that teacher out
  until the owner fixes the list (gives an accepted id, or removes the wrong one).

Responses: F-35's hand-made files, plus `tests/fixtures/b2e/` (see its README).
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
NOW = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)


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
def conn(tmp_path):
    return h.open_db(tmp_path / "b2e.db")


def _exported_names(conn) -> set[str]:
    from portraits.teachers.enrich import export_suggestions_csv

    rows = list(csv.reader(io.StringIO(export_suggestions_csv(conn))))
    return {r[0] for r in rows[1:] if r}


def _survey_ids(conn, teacher_id=None) -> list[str]:
    from portraits.pipeline.survey import survey_teachers

    return [t.teacher_id for t in survey_teachers(conn, teacher_id)]


# --- Part 1: a stale suggestion -----------------------------------------------------------


@pytest.mark.parametrize("enrich_again", [True, False], ids=["enrich", "no_enrich"])
def test_b2e_a_teacher_no_longer_needing_enrichment_has_its_suggestion_cleared(
    tmp_path, conn, enrich_again
):
    """Neon 2.6 (part 1): the owner adds the suggested Q-id; the old suggestion goes."""
    first = h.authors_csv("Emmet Fox,,1886-1951,IE,New Thought,1,active,18,,,,,")
    h.sync(conn, first, tmp_path, name="first", commit="1" * 40, now=NOW, enrich=True)
    assert h.teacher(conn, "emmet-fox")["suggestion"] is not None  # wikidata_only
    assert "Emmet Fox" in _exported_names(conn)

    fixed = h.authors_csv("Emmet Fox,,1886-1951,IE,New Thought,1,active,18,,,,Q9900003509,")
    report, transport = h.sync(conn, fixed, tmp_path, name="second", commit="2" * 40,
                               now=NOW + timedelta(days=1), enrich=enrich_again)

    row = h.teacher(conn, "emmet-fox")
    assert row["wikidata_qid"] == "Q9900003509" and row["ids_from"] == "list"
    assert (row["born"], row["died"], row["dates_from"]) == (1886, 1951, "list")
    assert row["suggestion"] is None
    assert "Emmet Fox" not in _exported_names(conn)
    assert report.eligibility["emmet-fox"] == "qid"
    assert transport.unexpected == []


# --- Part 2: dates_from stuck at resolved_by_tool -----------------------------------------


def test_b2e_dates_from_returns_to_list_when_the_owner_gives_both_years(tmp_path, conn):
    """Neon 2.6 (part 2): the owner copies the tool's years into the list."""
    h.sync(conn, h.authors_csv("Annie Rix Militz,,,US,New Thought,1,active,20,,,,,"),
           tmp_path, name="first", commit="1" * 40, now=NOW, enrich=True)
    found = h.teacher(conn, "annie-rix-militz")
    assert found["dates_from"] == "resolved_by_tool"

    _, transport = h.sync(
        conn, h.authors_csv("Annie Rix Militz,,1856-1924,US,New Thought,1,active,20,,,,,"),
        tmp_path, name="second", commit="2" * 40, now=NOW + timedelta(days=1), enrich=True)

    row = h.teacher(conn, "annie-rix-militz")
    assert (row["born"], row["died"]) == (1856, 1924)
    assert row["dates_from"] == "list"
    # The ids the tool found stay the tool's: the list still doesn't give them.
    assert (row["wikidata_qid"], row["lcnaf_id"]) == ("Q9900003501", "n80003501")
    assert row["ids_from"] == "resolved_by_tool"
    assert transport.unexpected == []


def test_b2e_a_teacher_whose_list_gives_both_ids_and_both_years_is_no_longer_exported(
    tmp_path, conn
):
    """Neon 2.6 (part 2): once the list gives everything, the teacher leaves the CSV."""
    h.sync(conn, h.authors_csv("Annie Rix Militz,,,US,New Thought,1,active,20,,,,,"),
           tmp_path, name="first", commit="1" * 40, now=NOW, enrich=True)
    assert "Annie Rix Militz" in _exported_names(conn)

    full = h.authors_csv(
        "Annie Rix Militz,,1856-1924,US,New Thought,1,active,20,,,,Q9900003501,n80003501")
    _, transport = h.sync(conn, full, tmp_path, name="second", commit="2" * 40,
                          now=NOW + timedelta(days=1), enrich=True)

    row = h.teacher(conn, "annie-rix-militz")
    assert (row["ids_from"], row["dates_from"]) == ("list", "list")
    assert "Annie Rix Militz" not in _exported_names(conn)
    assert transport.unexpected == []


# --- Part 4: a refused list Q-id -----------------------------------------------------------

# Dresser's real years and LoC id, but Militz's Q-id (1856-1924): SRC-06a refuses it.
WRONG = "Horatio W. Dresser,,1866-1954,US,New Thought,1,active,18,,,,Q9900003501,n80003502"
OTHER = "Emmet Fox,,1886-1951,IE,New Thought,1,active,18,,,,Q9900003509,"


def test_b2e_a_refused_list_qid_is_stored_as_ids_from_refused_and_the_survey_skips_the_teacher(
    tmp_path, conn
):
    """Neon 2.6 (part 4): the refusal outlives the sync's own report."""
    report, _ = h.sync(conn, h.authors_csv(WRONG, OTHER), tmp_path, name="first",
                       commit="1" * 40, now=NOW, enrich=True)
    assert [r["teacher_id"] for r in report.refused_ids] == ["horatio-w-dresser"]

    row = h.teacher(conn, "horatio-w-dresser")
    assert row["ids_from"] == "refused"
    assert row["wikidata_qid"] is None
    assert row["on_list"] == 1
    assert _survey_ids(conn) == ["emmet-fox"]
    assert _survey_ids(conn, "horatio-w-dresser") == []

    # The same wrong id on the next sync: still refused, still skipped.
    h.sync(conn, h.authors_csv(WRONG, OTHER), tmp_path, name="second", commit="2" * 40,
           now=NOW + timedelta(days=1), enrich=True)
    assert h.teacher(conn, "horatio-w-dresser")["ids_from"] == "refused"
    assert _survey_ids(conn) == ["emmet-fox"]


@pytest.mark.parametrize(
    ("fixed_row", "qid"),
    [
        ("Horatio W. Dresser,,1866-1954,US,New Thought,1,active,18,,,,Q9900003502,n80003502",
         "Q9900003502"),
        ("Horatio W. Dresser,,1866-1954,US,New Thought,1,active,18,,,,,n80003502", None),
    ],
    ids=["right_qid_given", "wrong_qid_removed"],
)
def test_b2e_once_the_owner_fixes_a_refused_qid_the_teacher_is_surveyed_again(
    tmp_path, conn, fixed_row, qid
):
    """Neon 2.6 (part 4): skipped only until the owner fixes `authors.csv`."""
    h.sync(conn, h.authors_csv(WRONG, OTHER), tmp_path, name="first", commit="1" * 40,
           now=NOW, enrich=False)
    assert h.teacher(conn, "horatio-w-dresser")["ids_from"] == "refused"

    report, transport = h.sync(conn, h.authors_csv(fixed_row, OTHER), tmp_path, name="second",
                               commit="2" * 40, now=NOW + timedelta(days=1), enrich=False)

    row = h.teacher(conn, "horatio-w-dresser")
    assert report.refused_ids == []
    assert row["ids_from"] == "list"
    assert (row["wikidata_qid"], row["lcnaf_id"]) == (qid, "n80003502")
    assert _survey_ids(conn) == ["emmet-fox", "horatio-w-dresser"]
    assert transport.unexpected == []
