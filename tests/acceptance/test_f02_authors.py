"""F-02 acceptance tests: the authors list reader and its row checks (IN-01, IN-02, IN-03, IN-05).

Shapes these tests fix (the card names the module and the two functions; the rest is
the plainest choice, fixed here):

- Module `portraits.teachers.authors` exports `parse_authors`, `parse_dates`, `AuthorsRead`,
  `AuthorRow`, `RowProblem` and `AuthorsFileError`.
- `parse_authors(csv_text: str | bytes) -> AuthorsRead`. A `str` is read as is; `bytes` are
  decoded as strict UTF-8 (the card's "not UTF-8" refusal can only be seen on bytes, so the
  function accepts both). Columns are found by header name, never by position; extra columns
  are ignored. It is pure: no file, network or database access.
- `AuthorsRead` has `rows: list[AuthorRow]` and `problems: list[RowProblem]`, each in file order.
- `AuthorRow` is a dataclass with these fields (and no `stream` or `tier` field of its own):
  - `row: int`: the row's number as a spreadsheet shows it: the header is row 1, the first
    data row is row 2 (CSV records, not physical lines);
  - `name: str` (stripped);
  - `aliases: list[str]`: the `aliases` cell split on `;`, each stripped, empty ones dropped;
  - `born: int | None`, `died: int | None`;
  - `wikidata_qid: str | None`, `lcnaf_id: str | None`: from the optional columns; `None`
    when the column is missing or the cell is blank;
  - `key_works: list[str]`: the `key_works` cell split on `;` (a `;` inside parentheses doesn't
    split), each title without its parenthesised year or edition note, stripped, empty dropped;
  - `notes: str`: made from the row's `stream` and `tier` only (its exact wording is the
    builder's), so stream and tier reach a teacher only through `notes` (IN-05).
- Only `active` rows become `AuthorRow`s, and only active rows are checked: a bad
  proposed, undecided or excluded row is neither loaded nor reported.
- An active row with a problem is left out of `rows` and reported once as a `RowProblem`, a
  dataclass with `row: int` (same numbering), `name: str` (the row's name, `""` if missing)
  and `reason: str`, one of: `missing_name`, `unreadable_date`, `death_before_birth`,
  `lifespan_over_120`, `future_year`, `bad_wikidata_qid`, `bad_lcnaf_id`.
- Good ids match `^Q[1-9][0-9]*$` and `^n[a-z]?[0-9]+$`.
- `AuthorsFileError` (an `Exception`) has `.reason`, one of `not_utf8`, `no_header`,
  `missing_column`, `no_active_rows`; for `missing_column` its message names the column.
- `parse_dates(text: str) -> tuple[int | None, int | None] | None`: `(born, died)`; only
  `YYYY-YYYY`, `d. YYYY`, `b. YYYY` and blank are readable; anything else is `None`.
"""

from __future__ import annotations

import csv
import dataclasses
import io
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "f02"

REAL_HEADER = (
    "name,aliases,dates,country,stream,tier,status,score,cited_in,key_works,notes"
)


def _text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _records(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text)))


def _write(records: list[list[str]]) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(records)
    return out.getvalue()


def _edit_cell(text: str, row_name: str, column: str, value: str) -> str:
    records = _records(text)
    col = records[0].index(column)
    hits = [r for r in records[1:] if r[0] == row_name]
    assert len(hits) == 1, f"fixture should hold exactly one row named {row_name!r}"
    hits[0][col] = value
    return _write(records)


def _drop_column(text: str, column: str) -> str:
    records = _records(text)
    col = records[0].index(column)
    return _write([r[:col] + r[col + 1 :] for r in records])


def _one_row(dates: str = "1850-1920", qid: str = "", lcnaf: str = "") -> str:
    """A list with one active row, plus the optional id columns."""
    return _write(
        [
            REAL_HEADER.split(",") + ["wikidata_qid", "lcnaf_id"],
            ["Test Teacher", "", dates, "US", "New Thought", "3", "active", "3", "", "", "",
             qid, lcnaf],
        ]
    )


def _by_name(read) -> dict:
    return {r.name: r for r in read.rows}


# --- Check 1: the 12-row fixture with the real header -----------------------------------


def test_f02_twelve_row_fixture_yields_exactly_the_active_rows_with_aliases_split():
    from portraits.teachers.authors import AuthorsRead, parse_authors

    text = _text("authors_12.csv")
    assert text.splitlines()[0] == REAL_HEADER  # the real file's header, unchanged

    read = parse_authors(text)
    assert isinstance(read, AuthorsRead)

    assert [(r.row, r.name) for r in read.rows] == [
        (2, "Charles Fillmore"),
        (4, "Emma Curtis Hopkins"),
        (6, "Bertha Example"),
        (7, "Clara Example"),
        (9, "Ralph Waldo Trine"),
        (11, "Myrtle Fillmore"),
        (12, "Frank Example"),
    ]
    # The unreadable dates sit on proposed and excluded rows, which are never checked.
    assert read.problems == []

    rows = _by_name(read)
    assert rows["Charles Fillmore"].aliases == ["Charles S. Fillmore", "C. Fillmore"]
    assert rows["Emma Curtis Hopkins"].aliases == ["E. C. Hopkins", "Mrs. Hopkins"]
    assert rows["Myrtle Fillmore"].aliases == ["Mary Caroline Page", "Myrtle Page Fillmore"]
    assert rows["Frank Example"].aliases == ["F. Example"]
    assert rows["Clara Example"].aliases == []

    assert (rows["Charles Fillmore"].born, rows["Charles Fillmore"].died) == (1854, 1948)
    assert (rows["Emma Curtis Hopkins"].born, rows["Emma Curtis Hopkins"].died) == (None, 1925)
    assert (rows["Bertha Example"].born, rows["Bertha Example"].died) == (1870, None)
    assert (rows["Clara Example"].born, rows["Clara Example"].died) == (None, None)

    # The real header has no id columns.
    assert all(r.wikidata_qid is None and r.lcnaf_id is None for r in read.rows)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1854-1948", (1854, 1948)),
        ("d. 1925", (None, 1925)),
        ("b. 1870", (1870, None)),
        ("", (None, None)),
        ("c. 1850", None),
        ("1850s", None),
        ("about 1880", None),
        ("1854/1948", None),
    ],
)
def test_f02_parse_dates_reads_only_the_four_forms(text, expected):
    from portraits.teachers.authors import parse_dates

    assert parse_dates(text) == expected


# --- Check 2: each row problem reported with its row number, the rest load --------------


def test_f02_each_row_problem_is_reported_with_its_row_number_while_the_other_rows_load():
    from portraits.teachers.authors import RowProblem, parse_authors

    read = parse_authors(_text("row_problems.csv"))

    assert [(r.row, r.name) for r in read.rows] == [(2, "Good One"), (10, "Good Two")]
    assert all(isinstance(p, RowProblem) for p in read.problems)
    assert [(p.row, p.name, p.reason) for p in read.problems] == [
        (3, "", "missing_name"),
        (4, "Bad Date", "unreadable_date"),
        (5, "Backwards", "death_before_birth"),
        (6, "Long Life", "lifespan_over_120"),
        (7, "Future Year", "future_year"),
        (8, "Bad Qid", "bad_wikidata_qid"),
        (9, "Bad Lcnaf", "bad_lcnaf_id"),
    ]
    # The proposed row with impossible dates (row 11) is neither loaded nor reported.
    assert 11 not in {p.row for p in read.problems}


def test_f02_death_before_birth_is_reported_and_the_other_rows_load():
    """The card's failure example, on the main fixture."""
    from portraits.teachers.authors import parse_authors

    text = _edit_cell(_text("authors_12.csv"), "Ralph Waldo Trine", "dates", "1958-1866")
    read = parse_authors(text)

    assert [(p.row, p.name, p.reason) for p in read.problems] == [
        (9, "Ralph Waldo Trine", "death_before_birth")
    ]
    assert [r.name for r in read.rows] == [
        "Charles Fillmore",
        "Emma Curtis Hopkins",
        "Bertha Example",
        "Clara Example",
        "Myrtle Fillmore",
        "Frank Example",
    ]


@pytest.mark.parametrize("qid", ["Q0123", "q123", "Q", "123", "Q12a", "Q 12"])
def test_f02_malformed_wikidata_qid_is_reported(qid):
    from portraits.teachers.authors import parse_authors

    read = parse_authors(_one_row(qid=qid))
    assert read.rows == []
    assert [(p.row, p.reason) for p in read.problems] == [(2, "bad_wikidata_qid")]


@pytest.mark.parametrize("lcnaf", ["79021164", "N79021164", "n 79021164", "nr-97012345",
                                   "sh85012345", "n79021164a", "nrr123"])
def test_f02_malformed_lcnaf_id_is_reported(lcnaf):
    from portraits.teachers.authors import parse_authors

    read = parse_authors(_one_row(lcnaf=lcnaf))
    assert read.rows == []
    assert [(p.row, p.reason) for p in read.problems] == [(2, "bad_lcnaf_id")]


@pytest.mark.parametrize(
    ("dates", "reason"),
    [("d. 2999", "future_year"), ("2990-2999", "future_year"), ("1800-1950", "lifespan_over_120")],
)
def test_f02_impossible_dates_are_reported(dates, reason):
    from portraits.teachers.authors import parse_authors

    read = parse_authors(_one_row(dates=dates))
    assert read.rows == []
    assert [(p.row, p.reason) for p in read.problems] == [(2, reason)]


# --- Check 3: the optional id columns ---------------------------------------------------


def test_f02_file_without_the_optional_id_columns_reads_as_before_and_with_them_good_ids_are_read():
    from portraits.teachers.authors import parse_authors

    # Without the columns (the real header today) and with them present but blank:
    # the same rows, field for field.
    without = parse_authors(_text("authors_12.csv"))
    records = _records(_text("authors_12.csv"))
    blank_ids = _write([records[0] + ["wikidata_qid", "lcnaf_id"]]
                       + [r + ["", ""] for r in records[1:]])
    with_blank = parse_authors(blank_ids)
    assert [dataclasses.asdict(r) for r in with_blank.rows] == [
        dataclasses.asdict(r) for r in without.rows
    ]
    assert with_blank.problems == []

    # With good ids.
    read = parse_authors(_text("with_ids.csv"))
    assert read.problems == []
    ids = {r.name: (r.wikidata_qid, r.lcnaf_id) for r in read.rows}
    assert ids == {
        "Charles Fillmore": ("Q1063398", "n79021164"),
        "Emma Curtis Hopkins": ("Q5372394", "nr97012345"),
        "Bertha Example": ("Q42", "no2001012345"),
        "Clara Example": (None, None),
    }


def test_f02_columns_are_read_by_name_not_position():
    from portraits.teachers.authors import parse_authors

    records = _records(_text("with_ids.csv"))
    order = list(reversed(range(len(records[0]))))
    shuffled = _write([[r[i] for i in order] for r in records])

    original = parse_authors(_text("with_ids.csv"))
    moved = parse_authors(shuffled)
    assert [dataclasses.asdict(r) for r in moved.rows] == [
        dataclasses.asdict(r) for r in original.rows
    ]


# --- Check 4: key works -----------------------------------------------------------------


def test_f02_key_works_is_split_into_titles_without_bracketed_years_and_edition_notes():
    from portraits.teachers.authors import parse_authors

    read = parse_authors(_text("key_works.csv"))
    assert read.problems == []
    works = {r.name: r.key_works for r in read.rows}
    assert works == {
        "Phineas P. Quimby": ["The Quimby Manuscripts"],
        "Horatio W. Dresser": ["The Power of Silence", "The Perfect Whole", "In Search of a Soul"],
        "Nona L. Brooks": ["Truth and Health", "Divine Science: New Light upon Old Truths"],
        "Henry Wood": ["Mental Healing", "Practical Health"],
        "Plain Titles": ["Divine Love and Wisdom", "Heaven and Hell"],
        "No Works": [],
    }


# --- Check 5: whole-file refusals -------------------------------------------------------


def test_f02_whole_file_refusal_not_utf8_raises_authors_file_error_naming_the_reason():
    from portraits.teachers.authors import AuthorsFileError, parse_authors

    with pytest.raises(AuthorsFileError) as err:
        parse_authors((FIXTURES / "not_utf8.csv").read_bytes())
    assert err.value.reason == "not_utf8"

    # Good UTF-8 bytes read the same as the text.
    as_bytes = parse_authors((FIXTURES / "authors_12.csv").read_bytes())
    as_text = parse_authors(_text("authors_12.csv"))
    assert [dataclasses.asdict(r) for r in as_bytes.rows] == [
        dataclasses.asdict(r) for r in as_text.rows
    ]


@pytest.mark.parametrize("text", ["", "\n", "\n\n  \n"])
def test_f02_whole_file_refusal_no_header_raises_authors_file_error(text):
    from portraits.teachers.authors import AuthorsFileError, parse_authors

    with pytest.raises(AuthorsFileError) as err:
        parse_authors(text)
    assert err.value.reason == "no_header"


def test_f02_whole_file_refusal_empty_fixture_is_no_header():
    from portraits.teachers.authors import AuthorsFileError, parse_authors

    with pytest.raises(AuthorsFileError) as err:
        parse_authors(_text("empty.csv"))
    assert err.value.reason == "no_header"


def test_f02_whole_file_refusal_a_data_row_where_the_header_should_be():
    from portraits.teachers.authors import AuthorsFileError, parse_authors

    headless = "\n".join(_text("authors_12.csv").splitlines()[1:]) + "\n"
    with pytest.raises(AuthorsFileError) as err:
        parse_authors(headless)
    assert err.value.reason in {"no_header", "missing_column"}


def test_f02_whole_file_refusal_missing_status_column_names_it():
    from portraits.teachers.authors import AuthorsFileError, parse_authors

    with pytest.raises(AuthorsFileError) as err:
        parse_authors(_text("missing_status.csv"))
    assert err.value.reason == "missing_column"
    assert "status" in str(err.value)


@pytest.mark.parametrize("column", ["name", "status", "dates"])
def test_f02_whole_file_refusal_missing_required_column_names_it(column):
    from portraits.teachers.authors import AuthorsFileError, parse_authors

    with pytest.raises(AuthorsFileError) as err:
        parse_authors(_drop_column(_text("authors_12.csv"), column))
    assert err.value.reason == "missing_column"
    assert column in str(err.value)


def test_f02_whole_file_refusal_no_active_rows():
    from portraits.teachers.authors import AuthorsFileError, parse_authors

    with pytest.raises(AuthorsFileError) as err:
        parse_authors(_text("no_active.csv"))
    assert err.value.reason == "no_active_rows"


def test_f02_optional_columns_missing_is_not_a_refusal():
    from portraits.teachers.authors import parse_authors

    text = _text("authors_12.csv")
    for column in ("aliases", "key_works", "country", "score", "cited_in", "notes"):
        text = _drop_column(text, column)
    read = parse_authors(text)
    assert len(read.rows) == 7
    assert read.problems == []


# --- Check 6: stream and tier change only notes -----------------------------------------


@pytest.mark.parametrize(("column", "value"), [("stream", "New Thought"), ("tier", "3")])
def test_f02_changing_a_rows_stream_or_tier_changes_only_its_notes(column, value):
    from portraits.teachers.authors import AuthorRow, parse_authors

    assert dataclasses.is_dataclass(AuthorRow)
    names = {f.name for f in dataclasses.fields(AuthorRow)}
    assert {"row", "name", "aliases", "born", "died", "wikidata_qid", "lcnaf_id",
            "key_works", "notes"} <= names
    assert "stream" not in names and "tier" not in names

    before = parse_authors(_text("authors_12.csv"))
    after = parse_authors(_edit_cell(_text("authors_12.csv"), "Charles Fillmore", column, value))

    assert after.problems == before.problems == []
    assert len(after.rows) == len(before.rows)
    for old, new in zip(before.rows, after.rows, strict=True):
        old_d, new_d = dataclasses.asdict(old), dataclasses.asdict(new)
        if old.name == "Charles Fillmore":
            assert old_d.pop("notes") != new_d.pop("notes")
        assert old_d == new_d


def test_f02_notes_come_from_stream_and_tier_not_the_csv_notes_column():
    from portraits.teachers.authors import parse_authors

    before = parse_authors(_text("authors_12.csv"))
    after = parse_authors(
        _edit_cell(_text("authors_12.csv"), "Charles Fillmore", "notes", "Something else entirely.")
    )
    assert [dataclasses.asdict(r) for r in after.rows] == [
        dataclasses.asdict(r) for r in before.rows
    ]
