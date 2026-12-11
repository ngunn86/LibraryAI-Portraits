"""F-31 acceptance tests, part 1: `sync_teachers` (IN-01, IN-03, IN-04, IN-12; SRC-06a via F-08).

Shapes this file fixes (the card names the module and the function; the rest is the plainest
choice, fixed here; part 2, test_f31_github.py, fixes the GitHub read and the command):

- `portraits.teachers.sync.sync_teachers(conn, csv_text, *, client, commit, now) -> SyncReport`.
  - `conn`: an F-04 database connection (`open_test_db(...)`); `csv_text`: the file as `str`, or
    `bytes` (passed to F-02's `parse_authors`, so a non-UTF-8 file is refused); `client`: F-06's
    `HttpClient`, through which F-08's `check_id` checks the list's Wikidata ids; `commit`: the
    version the text was read at (the GitHub contents answer's `sha`, part 2); `now`: an aware
    `datetime`.
  - A broken file (F-02's whole-file refusals: `not_utf8`, `no_header`, `missing_column`,
    `no_active_rows`) raises F-02's `AuthorsFileError` before any request is made and before
    anything is written: every table stays exactly as it was (IN-03).
- `SyncReport` is a dataclass whose `dataclasses.asdict()` is JSON-serialisable, with:
  - `commit: str`;
  - `added: list[str]`: the new teachers' ids, in file order;
  - `renamed: list[dict]`: `{"teacher_id", "old_name", "new_name"}` for each matched teacher
    whose stored name changed;
  - `updated: list[str]`: matched teachers, same name, whose other list fields changed
    (aliases, years, ids, key works);
  - `unchanged: list[str]`: matched teachers with no list field changed (a different row number
    or commit alone doesn't count as a change);
  - `left_list: list[str]`: teachers whose `on_list` went from 1 to 0 in this sync;
  - `row_problems: list[dict]`: F-02's row problems as `{"row", "name", "reason"}`;
  - `refused_ids: list[dict]`: `{"row", "teacher_id", "name", "field", "value", "reason"}`,
    `field` being `"wikidata_qid"`, `reason` F-08's `IdCheck.reason` (`not_found`, `not_human`,
    `years_disagree`);
  - `slug_clashes: list[dict]`: `{"teacher_id", "name", "slug"}`: the id given (`<slug>-2`) and
    the slug that was taken;
  - `eligibility: dict[str, str]`: for every teacher on the list after the sync, IN-04's
    `"qid"` (a list Wikidata id that F-08 accepted), `"lcnaf_or_years"` (no accepted Wikidata
    id, and a LoC name id or both years) or `"none"`. A teacher whose list Wikidata id was
    refused is `"none"`: SRC-06a skips and lists them ("the Wikidata id may be wrong"), even
    with years. (F-04's `teachers` table has no eligibility column and F-31 owns no migration,
    so the report is where it's tested; storing it is the builder's choice.)
- The `teachers` row (F-04's columns):
  - `teacher_id`: made once from the name: Unicode-decomposed, accents dropped, lower case,
    every run of other characters than `a-z0-9` as one `-`, trimmed of `-`
    (`"Émile Coué"` → `emile-coue`); a slug already taken gets `-2`;
  - `name` exactly as the list has it; `aliases` and `key_works`: JSON lists (F-02's split);
    `born`, `died`: integers or NULL;
  - `wikidata_qid`: the list's id when F-08 accepts it, else NULL; `lcnaf_id`: the list's id;
    `ids_from`: `"list"` when either id is stored from the list, else `"none"`;
    `dates_from`: `"list"` when the list gives either year, else `"none"`;
  - `list_row`: a JSON object `{"row": <F-02's row number>, "commit": <commit>}`;
  - `on_list`: 1 while active on the list, 0 once not (never deleted);
  - `first_seen`: ISO 8601 of the sync's `now` that added it, never changed; `last_seen`:
    ISO 8601 of the latest sync's `now` that found it on the list.
- Matching rows to existing teachers, never by position: (1) the same `wikidata_qid` or
  `lcnaf_id`; (2) the same normalised name (F-08's normalisation: accents dropped, case-folded,
  punctuation as spaces, spaces collapsed); (3) a name or alias of the row equal (normalised) to
  a name or alias of the teacher, with equal years wherever both have one.

The Wikidata answers are hand-made in F-08's format (see tests/fixtures/f31/README.md).
"""

from __future__ import annotations

import base64
import dataclasses
import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f31"


def _helpers():
    name = "f31_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "f31_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()

NOW = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)
C1 = "1" * 40
C2 = "2" * 40

ON_LIST = [
    "charles-fillmore",
    "emma-curtis-hopkins",
    "bertha-example",
    "clara-example",
    "ralph-waldo-trine",
    "myrtle-fillmore",
    "wrong-years",
    "not-a-person",
    "gone-missing",
    "emile-coue",
]


@pytest.fixture
def conn(tmp_path):
    from portraits.db.store import open_test_db

    return open_test_db(tmp_path / "f31.db")


@pytest.fixture
def transport():
    return h.Transport()


@pytest.fixture
def client(tmp_path, monkeypatch, transport):
    c, _, _ = h.make_client(tmp_path, monkeypatch, transport)
    return c


def _sync(conn, text, client, commit=C1, now=NOW):
    from portraits.teachers.sync import sync_teachers

    return sync_teachers(conn, text, client=client, commit=commit, now=now)


def _when(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _json_report(report) -> dict:
    assert dataclasses.is_dataclass(report)
    as_dict = dataclasses.asdict(report)
    return json.loads(json.dumps(as_dict))


# --- Check 1: the main example -------------------------------------------------------------


def test_f31_a_github_contents_response_syncs_to_the_expected_teachers_with_the_commit_stored(
    conn, client, transport
):
    # The CSV, as GitHub's contents response carries it (base64), is the one synced.
    contents = json.loads((FIXTURES / "github_contents_authors.json").read_text("utf-8"))
    text = base64.b64decode(contents["content"]).decode("utf-8")
    assert text == h.main_csv()
    commit = contents["sha"]

    report = _sync(conn, text, client, commit=commit)

    assert report.commit == commit
    assert report.added == ON_LIST
    assert report.renamed == [] and report.updated == [] and report.left_list == []
    assert report.unchanged == []
    assert [(p["row"], p["name"], p["reason"]) for p in _json_report(report)["row_problems"]] == [
        (13, "Bad Row", "unreadable_date")
    ]

    rows = h.teachers(conn)
    assert sorted(rows) == sorted(ON_LIST)  # not the excluded, proposed or bad rows

    fillmore = rows["charles-fillmore"]
    assert fillmore["name"] == "Charles Fillmore"
    assert json.loads(fillmore["aliases"]) == ["Charles S. Fillmore", "C. Fillmore"]
    assert (fillmore["born"], fillmore["died"]) == (1854, 1948)
    assert fillmore["wikidata_qid"] == "Q9900003101"
    assert fillmore["lcnaf_id"] == "n80003101"
    assert fillmore["ids_from"] == "list"
    assert fillmore["dates_from"] == "list"
    assert json.loads(fillmore["key_works"]) == ["Christian Healing", "Prosperity"]
    assert fillmore["on_list"] == 1
    assert _when(fillmore["first_seen"]) == NOW
    assert _when(fillmore["last_seen"]) == NOW

    hopkins = rows["emma-curtis-hopkins"]
    assert (hopkins["born"], hopkins["died"]) == (None, 1925)
    assert hopkins["wikidata_qid"] is None and hopkins["lcnaf_id"] == "nr80003102"
    assert hopkins["ids_from"] == "list"

    clara = rows["clara-example"]
    assert (clara["born"], clara["died"]) == (None, None)
    assert clara["ids_from"] == "none" and clara["dates_from"] == "none"
    assert json.loads(clara["aliases"]) == [] and json.loads(clara["key_works"]) == []

    assert rows["emile-coue"]["name"] == "Émile Coué"

    # The commit is stored on each row read, with the row it came from.
    expected_rows = {
        "charles-fillmore": 2, "emma-curtis-hopkins": 4, "bertha-example": 5,
        "clara-example": 6, "ralph-waldo-trine": 7, "myrtle-fillmore": 8, "wrong-years": 10,
        "not-a-person": 11, "gone-missing": 12, "emile-coue": 14,
    }
    for tid, row in rows.items():
        assert json.loads(row["list_row"]) == {"row": expected_rows[tid], "commit": commit}, tid

    # The report is JSON-ready.
    assert _json_report(report)["added"] == ON_LIST


# --- Check 2: a second sync changes nothing ------------------------------------------------


def test_f31_a_second_sync_with_the_same_file_changes_nothing(conn, client):
    _sync(conn, h.main_csv(), client)
    before = h.snapshot(conn)
    events = conn.execute("SELECT COUNT(*) FROM portrait_events").fetchone()[0]

    report = _sync(conn, h.main_csv(), client)

    assert h.snapshot(conn) == before  # no new rows, no changed fields, in any table
    assert conn.execute("SELECT COUNT(*) FROM portrait_events").fetchone()[0] == events == 0
    assert report.added == [] and report.renamed == [] and report.updated == []
    assert report.left_list == [] and report.slug_clashes == []
    assert sorted(report.unchanged) == sorted(ON_LIST)


def test_f31_a_later_sync_moves_only_last_seen(conn, client):
    _sync(conn, h.main_csv(), client)
    before = h.teachers(conn)
    later = NOW + timedelta(days=1)

    _sync(conn, h.main_csv(), client, now=later)

    after = h.teachers(conn)
    assert sorted(after) == sorted(before)
    for tid in before:
        old, new = dict(before[tid]), dict(after[tid])
        assert _when(new.pop("last_seen")) == later
        old.pop("last_seen")
        assert new == old, tid  # first_seen included


# --- Check 3: a renamed author keeps their id ----------------------------------------------


def test_f31_a_renamed_author_keeps_their_teacher_id_matched_by_id_then_name_then_alias(
    conn, client
):
    _sync(conn, h.main_csv(), client, commit=C1)
    text = h.main_csv()
    # (1) by id: a new name, no alias in common, the same LoC name id
    text = h.edit(text, "Emma Curtis Hopkins", name="Emma C. Hopkins", aliases="")
    # (2) by normalised name only
    text = h.edit(text, "Ralph Waldo Trine", name="RALPH WALDO TRINE.", aliases="")
    # (3) the row's name is one of the teacher's aliases, and the years are equal
    text = h.edit(text, "Myrtle Fillmore", name="Myrtle Page Fillmore", aliases="")
    # not matched: a shared alias, but a birth year that disagrees
    text = h.edit(text, "Bertha Example", name="B. Example", aliases="", dates="1880-1950")

    report = _sync(conn, text, client, commit=C2)

    rows = h.teachers(conn)
    assert rows["emma-curtis-hopkins"]["name"] == "Emma C. Hopkins"
    assert rows["ralph-waldo-trine"]["name"] == "RALPH WALDO TRINE."
    assert rows["myrtle-fillmore"]["name"] == "Myrtle Page Fillmore"
    for tid in ("emma-curtis-hopkins", "ralph-waldo-trine", "myrtle-fillmore"):
        assert rows[tid]["on_list"] == 1
        assert json.loads(rows[tid]["list_row"])["commit"] == C2
        assert _when(rows[tid]["first_seen"]) == NOW

    renamed = {r["teacher_id"]: (r["old_name"], r["new_name"]) for r in report.renamed}
    assert renamed == {
        "emma-curtis-hopkins": ("Emma Curtis Hopkins", "Emma C. Hopkins"),
        "ralph-waldo-trine": ("Ralph Waldo Trine", "RALPH WALDO TRINE."),
        "myrtle-fillmore": ("Myrtle Fillmore", "Myrtle Page Fillmore"),
    }
    # The years disagree, so "B. Example" is someone new, and Bertha has left the list.
    assert report.added == ["b-example"]
    assert report.left_list == ["bertha-example"]
    assert rows["bertha-example"]["on_list"] == 0
    assert rows["b-example"]["born"] == 1880
    assert len(rows) == len(ON_LIST) + 1


def test_f31_inserting_a_row_above_changes_nothing(conn, client):
    _sync(conn, h.main_csv(), client)
    before = h.teachers(conn)

    text = h.insert_row(h.main_csv(), 0, name="Zelda Newcomer", dates="1880-1950",
                        status="active", stream="New Thought", tier="3")
    report = _sync(conn, text, client)

    assert report.added == ["zelda-newcomer"]
    assert report.renamed == [] and report.updated == [] and report.left_list == []
    assert sorted(report.unchanged) == sorted(ON_LIST)
    after = h.teachers(conn)
    for tid, old in before.items():
        new = dict(after[tid])
        old = dict(old)
        old_row, new_row = json.loads(old.pop("list_row")), json.loads(new.pop("list_row"))
        assert new_row == {"row": old_row["row"] + 1, "commit": old_row["commit"]}, tid
        assert new == old, tid


def test_f31_a_changed_year_on_the_same_name_is_updated_not_renamed(conn, client):
    _sync(conn, h.main_csv(), client)
    report = _sync(conn, h.edit(h.main_csv(), "Bertha Example", dates="1870-1944"), client)

    assert report.updated == ["bertha-example"]
    assert report.renamed == [] and report.added == []
    row = h.teachers(conn)["bertha-example"]
    assert (row["born"], row["died"]) == (1870, 1944)


# --- Check 4: a clashing slug --------------------------------------------------------------


def test_f31_a_clashing_slug_gets_2_and_is_reported(conn, client):
    anna = {"name": "Anna Example", "dates": "1850-1910", "status": "active"}
    _sync(conn, h.small_csv(anna), client, commit=C1)
    assert sorted(h.teachers(conn)) == ["anna-example"]

    # Renamed: she keeps "anna-example" (her old name is now an alias).
    renamed = {**anna, "name": "Anna B. Example", "aliases": "Anna Example"}
    _sync(conn, h.small_csv(renamed), client, commit=C2)
    assert h.teachers(conn)["anna-example"]["name"] == "Anna B. Example"

    # Someone else called Anna Example, with other years: the slug is taken.
    other = {"name": "Anna Example", "dates": "1890-1960", "status": "active"}
    report = _sync(conn, h.small_csv(renamed, other), client, commit="3" * 40)

    rows = h.teachers(conn)
    assert sorted(rows) == ["anna-example", "anna-example-2"]
    assert rows["anna-example"]["name"] == "Anna B. Example"
    assert rows["anna-example-2"]["name"] == "Anna Example"
    assert (rows["anna-example-2"]["born"], rows["anna-example-2"]["died"]) == (1890, 1960)
    assert report.added == ["anna-example-2"]
    assert report.slug_clashes == [
        {"teacher_id": "anna-example-2", "name": "Anna Example", "slug": "anna-example"}
    ]


# --- Check 5: an author no longer active ---------------------------------------------------


@pytest.mark.parametrize("how", ["status_changed", "row_removed"])
def test_f31_an_author_no_longer_active_gets_on_list_false_and_their_portraits_are_untouched(
    conn, client, how
):
    _sync(conn, h.main_csv(), client)
    h.add_portrait(conn, "ralph-waldo-trine")
    kept = ("photographs", "candidates", "portraits", "files", "portrait_events")
    portraits_before = {t: h.table(conn, t) for t in kept}
    trine_before = h.teachers(conn)["ralph-waldo-trine"]

    if how == "status_changed":
        text = h.edit(h.main_csv(), "Ralph Waldo Trine", status="excluded")
    else:
        text = h.drop_row(h.main_csv(), "Ralph Waldo Trine")
    report = _sync(conn, text, client, commit=C2, now=NOW + timedelta(days=1))

    assert report.left_list == ["ralph-waldo-trine"]
    assert "ralph-waldo-trine" not in report.eligibility
    trine = h.teachers(conn)["ralph-waldo-trine"]  # never deleted
    assert trine["on_list"] == 0
    for field in ("name", "aliases", "born", "died", "first_seen", "last_seen"):
        assert trine[field] == trine_before[field], field
    assert {t: h.table(conn, t) for t in kept} == portraits_before

    # Back on the list: the same id, on the list again, nothing added.
    back = _sync(conn, h.main_csv(), client, commit="3" * 40, now=NOW + timedelta(days=2))
    assert back.added == []
    assert h.teachers(conn)["ralph-waldo-trine"]["on_list"] == 1
    assert {t: h.table(conn, t) for t in kept} == portraits_before


# --- Check 6: ids from the optional columns ------------------------------------------------


def test_f31_ids_from_the_optional_columns_are_stored_with_ids_from_list_and_checked_with_f08(
    conn, client, transport
):
    report = _sync(conn, h.main_csv(), client)
    rows = h.teachers(conn)

    assert rows["charles-fillmore"]["wikidata_qid"] == "Q9900003101"
    assert rows["charles-fillmore"]["ids_from"] == "list"

    refused = {r["teacher_id"]: r for r in _json_report(report)["refused_ids"]}
    assert sorted(refused) == ["gone-missing", "not-a-person", "wrong-years"]
    expected = {
        "wrong-years": (10, "Wrong Years", "Q9900003103", "years_disagree"),
        "not-a-person": (11, "Not A Person", "Q9900003104", "not_human"),
        "gone-missing": (12, "Gone Missing", "Q9900003199", "not_found"),
    }
    for tid, (row, name, value, reason) in expected.items():
        r = refused[tid]
        assert (r["row"], r["name"], r["field"], r["value"], r["reason"]) == (
            row, name, "wikidata_qid", value, reason
        )
        # Refused for that row only: the teacher is synced, without the id.
        assert rows[tid]["wikidata_qid"] is None
        assert rows[tid]["ids_from"] == "refused"
        assert rows[tid]["on_list"] == 1

    # The ids were checked on Wikidata, through the client, and only there.
    wikidata = transport.to("www.wikidata.org")
    assert wikidata, "no Wikidata request was made"
    asked = " ".join(str(r.url) for r in wikidata)
    for qid in ("Q9900003101", "Q9900003103", "Q9900003104", "Q9900003199"):
        assert qid in asked
    assert transport.unexpected == []
    assert all(r.method == "GET" for r in transport.requests)


# --- Check 7: eligibility ------------------------------------------------------------------


def test_f31_each_teachers_eligibility_is_set_qid_lcnaf_or_years_or_none(conn, client):
    report = _sync(conn, h.main_csv(), client)

    assert report.eligibility == {
        "charles-fillmore": "qid",  # an accepted Wikidata id
        "emma-curtis-hopkins": "lcnaf_or_years",  # a LoC name id, one year only
        "bertha-example": "none",  # a birth year only
        "clara-example": "none",  # nothing
        "ralph-waldo-trine": "lcnaf_or_years",  # both years
        "myrtle-fillmore": "lcnaf_or_years",
        "wrong-years": "none",  # a refused id: skipped and listed (SRC-06a)
        "not-a-person": "none",
        "gone-missing": "none",
        "emile-coue": "lcnaf_or_years",
    }


# --- Check 8: a broken file ----------------------------------------------------------------


def _broken_files() -> dict[str, tuple[str | bytes, str]]:
    text = h.main_csv()
    header = h.records(text)[0]
    col = header.index("status")
    no_status = h.write_csv([r[:col] + r[col + 1 :] for r in h.records(text)])
    no_active = h.write_csv(
        [header] + [r[:col] + ["proposed"] + r[col + 1 :] for r in h.records(text)[1:]]
    )
    return {
        "not_utf8": (text.encode("utf-8").replace("Coué".encode(), "Cou\xe9".encode("latin-1")),
                     "not_utf8"),
        "no_header": ("", "no_header"),
        "missing_column": (no_status, "missing_column"),
        "no_active_rows": (no_active, "no_active_rows"),
    }


@pytest.mark.parametrize("case", ["not_utf8", "no_header", "missing_column", "no_active_rows"])
def test_f31_a_broken_file_leaves_the_existing_teachers_exactly_as_they_were(
    conn, client, transport, case
):
    from portraits.teachers.authors import AuthorsFileError

    _sync(conn, h.main_csv(), client)
    before = h.snapshot(conn)
    requests_before = transport.count

    broken, reason = _broken_files()[case]
    with pytest.raises(AuthorsFileError) as caught:
        _sync(conn, broken, client, commit=C2, now=NOW + timedelta(days=1))

    assert caught.value.reason == reason
    assert h.snapshot(conn) == before
    assert transport.count == requests_before  # stopped before any search
