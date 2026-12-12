"""C4 regression tests for Neon R2-16: a stale suggestion and a half-known date (IN-13, SRC-06a).

Gemini Neon's round 2 audit, finding R2-16, as triaged in
`brain/reviews/phases-1-4-round2-triage.md`: "Clear the suggestion when refused; fill whichever
year is missing".

Shapes (F-31's and F-35's, unchanged):

- `portraits.teachers.sync.sync_teachers(conn, csv_text, *, client, commit, now, enrich)`:
  when the list's Wikidata id is refused by SRC-06a (`ids_from = "refused"`), the teacher's
  earlier `suggestion` is set to NULL, with or without `enrich`, and
  `portraits.teachers.enrich.export_suggestions_csv(conn)` no longer lists the teacher.
- `portraits.teachers.enrich.enrich_teacher(conn, client, teacher_id)`: a suggestion's `dates`
  (`authors.csv`'s form) fill whichever of the teacher's years is missing from the person (or
  LoC record) found, so a teacher with only `b. 1886` or only `d. 1951` whose single-source
  Wikidata hit is 1886-1951 (`wikidata_only`) is suggested `"1886-1951"`.

Responses: F-35's hand-made files (Emmet Fox: Q9900003509, 1886-1951, no P244, nothing at
id.loc.gov; Annie Rix Militz: Q9900003501, 1856-1924), read through `tests/fixtures/b2e/`.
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
NOW = datetime(2026, 12, 12, 3, 0, tzinfo=UTC)

# Emmet Fox's years, but Militz's Q-id: SRC-06a refuses it.
FOX = "Emmet Fox,,1886-1951,IE,New Thought,1,active,18,,,,,"
FOX_WRONG_QID = "Emmet Fox,,1886-1951,IE,New Thought,1,active,18,,,,Q9900003501,"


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
    c = h.open_db(tmp_path / "c4.db")
    yield c
    c.close()


def _exported(conn) -> dict[str, dict]:
    from portraits.teachers.enrich import export_suggestions_csv

    return {r["name"]: r for r in csv.DictReader(io.StringIO(export_suggestions_csv(conn)))}


@pytest.mark.parametrize("enrich_again", [True, False], ids=["enrich", "no_enrich"])
def test_c4_a_refused_list_qid_clears_the_earlier_suggestion(tmp_path, conn, enrich_again):
    """Neon R2-16 (part 1): a teacher suggested earlier, then given a refused Q-id in the
    list, keeps no stale suggestion and leaves `suggested-authors.csv`."""
    h.sync(conn, h.authors_csv(FOX), tmp_path, name="first", commit="1" * 40, now=NOW,
           enrich=True)
    assert h.teacher(conn, "emmet-fox")["suggestion"] is not None  # wikidata_only
    assert "Emmet Fox" in _exported(conn)

    report, transport = h.sync(conn, h.authors_csv(FOX_WRONG_QID), tmp_path, name="second",
                               commit="2" * 40, now=NOW + timedelta(days=1),
                               enrich=enrich_again)

    assert [r["teacher_id"] for r in report.refused_ids] == ["emmet-fox"]
    row = h.teacher(conn, "emmet-fox")
    assert row["ids_from"] == "refused"
    assert row["suggestion"] is None
    assert "Emmet Fox" not in _exported(conn)
    assert transport.unexpected == []


@pytest.mark.parametrize(("born", "died"), [(1886, None), (None, 1951)],
                         ids=["born_only", "died_only"])
def test_c4_a_suggestion_fills_whichever_year_is_missing(tmp_path, conn, born, died):
    """Neon R2-16 (part 2): a teacher with one year and a single-source Wikidata hit is
    suggested both years ("1886-1951"), not just the one the list had."""
    from portraits.teachers.enrich import enrich_teacher

    h.insert_teacher(conn, "emmet-fox", "Emmet Fox", born=born, died=died)
    transport = h.Transport()
    client = h.make_client(tmp_path, transport, name="enrich")

    result = enrich_teacher(conn, client, "emmet-fox")

    # No id and one year: the teacher is skipped (IN-04), with a suggestion for the owner.
    assert (result.outcome, result.reason) == ("skipped", "wikidata_only")
    assert result.suggestion["dates"] == "1886-1951"
    assert h.f35.suggestion(conn, "emmet-fox")["dates"] == "1886-1951"
    assert _exported(conn)["Emmet Fox"]["dates"] == "1886-1951"
    # Nothing is stored on the teacher: the list's one year stays as it was.
    row = h.teacher(conn, "emmet-fox")
    assert (row["born"], row["died"]) == (born, died)
    assert transport.unexpected == []
