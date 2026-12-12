"""F-35 acceptance tests, part 2: finding missing dates and ids (IN-04, IN-13, SRC-06b).

Shapes this file fixes (the card names the modules and functions; the rest is the plainest
choice, fixed here; part 1, test_f35_loc_names.py, fixes `fetch_name` and `search_names`):

- `portraits.teachers.enrich.enrich_teacher(conn, client, teacher_id) -> EnrichResult`:
  - `conn` is an F-04 database (`open_test_db(path)`); the teacher is read from its `teachers`
    row (F-04's columns, as F-31's sync writes them: `aliases` and `key_works` JSON lists,
    `born`/`died` integers or NULL, `ids_from`/`dates_from` `"list"` or `"none"`); `client` is
    F-06's `HttpClient`; every request goes through it (F-08's `search_people`, and part 1's
    `search_names`/`fetch_name`). It writes only that teacher's row, and commits.
  - A teacher **needing nothing** (a Wikidata id and both years) makes no request and changes
    nothing: outcome `"not_needed"`.
  - Otherwise it looks in both places: F-08's `search_people(client, teacher)` on Wikidata, and
    `search_names` on id.loc.gov for the teacher's name and each alias, exactly as the teacher
    has them (it may also call `fetch_name` on any LoC id it meets). A LoC record **named like
    the teacher** is one whose heading, reordered from `Surname, Forename` to `Forename
    Surname` and normalised as F-08 normalises names, equals the teacher's name or an alias, and
    that carries both years.
  - The Wikidata person: when `search_people` returns several, the teacher's `key_works` must
    pick out exactly one: a person one of whose `works` titles (F-08's `WikidataPerson.works`,
    P800 and P50 together) equals a key work, normalised. Otherwise nothing is accepted.
  - **Accepted** (outcome `"accepted"`) only when the one Wikidata person's LoC id (P244) is a
    LoC record named like the teacher, and their years agree. Then the row gets `wikidata_qid`
    and `lcnaf_id` with `ids_from = "resolved_by_tool"` (SRC-06's word), and, when the teacher
    had no years, `born` and `died` with `dates_from = "resolved_by_tool"`; years the list gave
    stay, with `dates_from` still `"list"`; `suggestion` is NULL.
  - **Anything less** stores no id and no year (every column but `suggestion` stays as it was)
    and keeps a suggestion: outcome `"suggested"`, or `"skipped"` when the teacher is left with
    neither a Wikidata id, nor a LoC name id, nor both years (IN-04's "none").
    `EnrichResult.reason` says why, checked in this order:
    `"no_match"` (no Wikidata person and no LoC record named like the teacher), `"ambiguous"`
    (several Wikidata people, and the key works pick out none or more than one),
    `"wikidata_only"` (a Wikidata person, no LoC record), `"loc_only"` (a LoC record, no Wikidata
    person), `"p244_mismatch"` (the person's P244 isn't a LoC record named like the teacher),
    `"years_differ"` (P244 links them, but a year differs).
  - `EnrichResult` has `teacher_id: str`, `outcome: str` (`"accepted"`, `"suggested"`,
    `"skipped"` or `"not_needed"`), `reason: str | None` (None unless suggested or skipped) and
    `suggestion: dict | None` (what was stored, or None).
- The stored suggestion (the `suggestion` column) is a JSON object with: `name` (the teacher's
  name), `aliases` (a list), `dates` (in `authors.csv`'s form: `YYYY-YYYY`, `b. YYYY`,
  `d. YYYY` or `""`), `wikidata_qid` and `lcnaf_id` (strings or null), `evidence` (a non-empty
  list of short strings, naming the ids and years each source gave), `skipped` (bool) and
  `to_add` (a list of the `authors.csv` columns the owner could fill to make the teacher
  searchable: `["wikidata_qid", "lcnaf_id", "dates"]` for a skipped teacher, `[]` otherwise).
  When only one source has data, the suggestion carries that source's id and dates.
- `portraits.teachers.enrich.export_suggestions_csv(conn) -> str`: a CSV whose header starts with
  `name,aliases,dates,wikidata_qid,lcnaf_id` (`authors.csv`'s own column names; more columns,
  such as `evidence`, may follow), and one row for each teacher whose `suggestion` isn't NULL,
  with the suggestion's values (`aliases` joined with `"; "`, null as empty). No suggestions:
  the header alone.
- The sync step: `sync_teachers(conn, csv_text, *, client, commit, now, enrich=False)` (F-31's
  function, F-35 adds the keyword-only `enrich`; the default `False` keeps F-31's locked tests,
  whose fixtures answer no enrichment request). With `enrich=True`, after the list is synced, it
  calls `enrich_teacher` for each teacher on the list still lacking a Wikidata id or a year, and
  for no other; the report's `eligibility` (F-31's) is worked out after the enrichment. A
  teacher the tool settled keeps its ids and years (and `"resolved_by_tool"`) through later
  syncs of a list that still lacks them.

The responses are hand-made in F-08's format (see tests/fixtures/f35/README.md), with made-up
ids (`Q99000035xx`, `n800035xx`).
"""

from __future__ import annotations

import csv
import importlib.util
import io
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f35"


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

NOW = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)
SUGGESTION_KEYS = {"name", "aliases", "dates", "wikidata_qid", "lcnaf_id", "evidence"}
ALL_TO_ADD = {"wikidata_qid", "lcnaf_id", "dates"}


@pytest.fixture
def conn(tmp_path):
    return h.open_db(tmp_path / "f35.db")


@pytest.fixture
def transport():
    return h.Transport()


@pytest.fixture
def client(tmp_path, transport):
    return h.make_client(tmp_path, transport)


def _enrich(conn, client, teacher_id):
    from portraits.teachers.enrich import enrich_teacher

    return enrich_teacher(conn, client, teacher_id)


def _without_suggestion(row: dict) -> dict:
    return {k: v for k, v in row.items() if k != "suggestion"}


def _evidence(suggestion: dict) -> str:
    assert isinstance(suggestion["evidence"], list) and suggestion["evidence"], suggestion
    assert all(isinstance(e, str) and e.strip() for e in suggestion["evidence"])
    return " ".join(suggestion["evidence"])


# --- Check 1: the main example -------------------------------------------------------------


def test_f35_an_undated_teacher_whose_one_wikidata_person_links_p244_to_a_loc_record_with_the_same_dates_gets_ids_and_dates(  # noqa: E501
    conn, client, transport
):
    h.insert_teacher(conn, "annie-rix-militz", "Annie Rix Militz")

    result = _enrich(conn, client, "annie-rix-militz")

    assert result.teacher_id == "annie-rix-militz"
    assert result.outcome == "accepted"
    assert result.reason is None
    row = h.teacher(conn, "annie-rix-militz")
    assert row["wikidata_qid"] == "Q9900003501"
    assert row["lcnaf_id"] == "n80003501"
    assert (row["born"], row["died"]) == (1856, 1924)
    assert row["ids_from"] == "resolved_by_tool"
    assert row["dates_from"] == "resolved_by_tool"
    assert row["suggestion"] is None

    # Both places were asked, through the client, with GETs only.
    assert transport.to("www.wikidata.org") and transport.to("id.loc.gov")
    assert {r.url.host for r in transport.requests} <= set(h.HOSTS)
    assert all(r.method == "GET" for r in transport.requests)
    assert transport.unexpected == []


def test_f35_a_dated_teacher_whose_sources_agree_gets_the_ids_and_keeps_the_lists_years(
    conn, client
):
    h.insert_teacher(conn, "horatio-w-dresser", "Horatio W. Dresser", born=1866, died=1954)

    result = _enrich(conn, client, "horatio-w-dresser")

    assert result.outcome == "accepted"
    row = h.teacher(conn, "horatio-w-dresser")
    assert (row["wikidata_qid"], row["lcnaf_id"]) == ("Q9900003502", "n80003502")
    assert row["ids_from"] == "resolved_by_tool"
    assert (row["born"], row["died"]) == (1866, 1954)
    assert row["dates_from"] == "list"
    assert row["suggestion"] is None


def test_f35_a_teacher_needing_nothing_makes_no_request_and_changes_nothing(
    conn, client, transport
):
    h.insert_teacher(conn, "horatio-w-dresser", "Horatio W. Dresser", born=1866, died=1954,
                     wikidata_qid="Q9900003502")
    before = h.snapshot(conn)

    result = _enrich(conn, client, "horatio-w-dresser")

    assert result.outcome == "not_needed"
    assert transport.count == 0
    assert h.snapshot(conn) == before


# --- Check 2: two people share the name ----------------------------------------------------


def test_f35_when_two_people_share_the_name_the_key_works_pick_out_exactly_one_and_it_is_accepted(
    conn, client
):
    # The theologian (P800 "Christian Healing") and the linguist, whose alias is the same name.
    h.insert_teacher(conn, "charles-fillmore", "Charles Fillmore",
                     key_works=["Christian Healing"])

    result = _enrich(conn, client, "charles-fillmore")

    assert result.outcome == "accepted"
    row = h.teacher(conn, "charles-fillmore")
    assert (row["wikidata_qid"], row["lcnaf_id"]) == ("Q9900003507", "n80003507")
    assert (row["born"], row["died"]) == (1854, 1948)
    assert row["ids_from"] == "resolved_by_tool" and row["dates_from"] == "resolved_by_tool"


@pytest.mark.parametrize(
    "key_works",
    [
        [],  # no key works: picks out none
        ["The Atom-Smashing Power of Mind"],  # a title neither person has: none
        ["Christian Healing", "Frames and the Semantics of Understanding"],  # both
    ],
    ids=["no_key_works", "picks_none", "picks_both"],
)
def test_f35_when_the_key_works_pick_out_none_or_both_nothing_is_stored_and_a_suggestion_is_kept(
    conn, client, key_works
):
    h.insert_teacher(conn, "charles-fillmore", "Charles Fillmore", key_works=key_works)
    before = h.teacher(conn, "charles-fillmore")
    others = {k: v for k, v in h.snapshot(conn).items() if k != "teachers"}

    result = _enrich(conn, client, "charles-fillmore")

    assert result.outcome == "skipped"  # undated, no ids: still nothing to search by
    assert result.reason == "ambiguous"
    after = h.teacher(conn, "charles-fillmore")
    assert _without_suggestion(after) == _without_suggestion(before)
    assert {k: v for k, v in h.snapshot(conn).items() if k != "teachers"} == others
    stored = h.suggestion(conn, "charles-fillmore")
    assert SUGGESTION_KEYS <= set(stored)
    assert stored == result.suggestion
    _evidence(stored)


# --- Check 3: disagreement, or only one source --------------------------------------------


@pytest.mark.parametrize(
    ("teacher_id", "name", "years", "reason", "outcome"),
    [
        ("nona-l-brooks", "Nona L. Brooks", (None, None), "p244_mismatch", "skipped"),
        ("fenwicke-l-holmes", "Fenwicke L. Holmes", (None, None), "years_differ", "skipped"),
        ("christian-d-larson", "Christian D. Larson", (None, None), "wikidata_only", "skipped"),
        ("elizabeth-towne", "Elizabeth Towne", (None, None), "loc_only", "skipped"),
        ("emmet-fox", "Emmet Fox", (1886, 1951), "wikidata_only", "suggested"),
    ],
)
def test_f35_a_disagreement_or_only_one_source_with_data_stores_no_id_or_date_and_keeps_a_suggestion(  # noqa: E501
    conn, client, transport, teacher_id, name, years, reason, outcome
):
    h.insert_teacher(conn, teacher_id, name, born=years[0], died=years[1])
    before = h.teacher(conn, teacher_id)
    others = {k: v for k, v in h.snapshot(conn).items() if k != "teachers"}

    result = _enrich(conn, client, teacher_id)

    assert (result.outcome, result.reason) == (outcome, reason)
    after = h.teacher(conn, teacher_id)
    assert _without_suggestion(after) == _without_suggestion(before)  # no id, no year
    assert {k: v for k, v in h.snapshot(conn).items() if k != "teachers"} == others
    stored = h.suggestion(conn, teacher_id)
    assert stored is not None and stored == result.suggestion
    assert SUGGESTION_KEYS <= set(stored)
    _evidence(stored)
    assert transport.unexpected == []


def test_f35_the_evidence_names_what_each_source_said(conn, client):
    h.insert_teacher(conn, "nona-l-brooks", "Nona L. Brooks")
    h.insert_teacher(conn, "fenwicke-l-holmes", "Fenwicke L. Holmes")

    _enrich(conn, client, "nona-l-brooks")
    _enrich(conn, client, "fenwicke-l-holmes")

    # P244 points elsewhere: both LoC ids are named.
    brooks = _evidence(h.suggestion(conn, "nona-l-brooks"))
    assert "n80003599" in brooks and "n80003503" in brooks
    assert "Q9900003503" in brooks
    # The death years differ: both are named.
    holmes = _evidence(h.suggestion(conn, "fenwicke-l-holmes"))
    assert "1973" in holmes and "1972" in holmes


def test_f35_with_only_one_source_the_suggestion_carries_that_sources_id_and_dates(conn, client):
    h.insert_teacher(conn, "elizabeth-towne", "Elizabeth Towne")
    h.insert_teacher(conn, "christian-d-larson", "Christian D. Larson")

    _enrich(conn, client, "elizabeth-towne")
    _enrich(conn, client, "christian-d-larson")

    towne = h.suggestion(conn, "elizabeth-towne")
    assert (towne["wikidata_qid"], towne["lcnaf_id"], towne["dates"]) == (
        None, "n80003506", "1865-1960"
    )
    larson = h.suggestion(conn, "christian-d-larson")
    assert (larson["wikidata_qid"], larson["lcnaf_id"], larson["dates"]) == (
        "Q9900003505", None, "1874-1962"
    )


# --- Check 4: the suggestion and its CSV ---------------------------------------------------


def test_f35_a_stored_suggestion_has_its_fields_and_export_suggestions_csv_gives_one_row_per_suggestion(  # noqa: E501
    conn, client
):
    from portraits.teachers.enrich import export_suggestions_csv

    h.insert_teacher(conn, "nona-l-brooks", "Nona L. Brooks", aliases=["Nona Lovell Brooks"])
    h.insert_teacher(conn, "elizabeth-towne", "Elizabeth Towne")
    h.insert_teacher(conn, "emmet-fox", "Emmet Fox", born=1886, died=1951)
    h.insert_teacher(conn, "zebulon-q-nonesuch", "Zebulon Q. Nonesuch")
    h.insert_teacher(conn, "annie-rix-militz", "Annie Rix Militz")  # accepted: no suggestion
    # Brooks's alias is searched too, on both sides; it finds nothing (recorded empty answers).

    suggested = ["nona-l-brooks", "elizabeth-towne", "emmet-fox", "zebulon-q-nonesuch"]
    for tid in [*suggested, "annie-rix-militz"]:
        _enrich(conn, client, tid)

    stored = {tid: h.suggestion(conn, tid) for tid in suggested}
    for tid, s in stored.items():
        assert SUGGESTION_KEYS <= set(s), tid
        assert s["name"] == h.teacher(conn, tid)["name"]
        assert isinstance(s["aliases"], list)
        assert s["dates"] == "" or s["dates"][:1].isdigit() or s["dates"][:3] in ("b. ", "d. ")
    assert stored["nona-l-brooks"]["aliases"] == ["Nona Lovell Brooks"]
    assert stored["emmet-fox"]["dates"] == "1886-1951"

    text = export_suggestions_csv(conn)
    rows = list(csv.reader(io.StringIO(text)))
    header = rows[0]
    assert header[:5] == ["name", "aliases", "dates", "wikidata_qid", "lcnaf_id"]
    body = [dict(zip(header, r, strict=True)) for r in rows[1:]]
    by_name = {}
    for r in body:
        assert r["name"] not in by_name, f"two rows for {r['name']}"
        by_name[r["name"]] = r
    for tid, s in stored.items():
        r = by_name[s["name"]]
        assert r["aliases"] == "; ".join(s["aliases"]), tid
        assert r["dates"] == s["dates"], tid
        assert r["wikidata_qid"] == (s["wikidata_qid"] or ""), tid
        assert r["lcnaf_id"] == (s["lcnaf_id"] or ""), tid
    assert by_name["Elizabeth Towne"]["lcnaf_id"] == "n80003506"
    assert by_name["Elizabeth Towne"]["dates"] == "1865-1960"
    assert by_name["Nona L. Brooks"]["aliases"] == "Nona Lovell Brooks"
    # Only teachers with a suggestion (the accepted one may be offered too: SRC-06).
    assert set(by_name) <= {s["name"] for s in stored.values()} | {"Annie Rix Militz"}


def test_f35_with_no_suggestions_the_csv_is_the_header_alone(conn):
    from portraits.teachers.enrich import export_suggestions_csv

    h.insert_teacher(conn, "horatio-w-dresser", "Horatio W. Dresser", born=1866, died=1954,
                     wikidata_qid="Q9900003502", lcnaf_id="n80003502")

    rows = [r for r in csv.reader(io.StringIO(export_suggestions_csv(conn))) if r]
    assert len(rows) == 1
    assert rows[0][:5] == ["name", "aliases", "dates", "wikidata_qid", "lcnaf_id"]


# --- Check 5: skipped ----------------------------------------------------------------------


def test_f35_a_teacher_left_with_no_id_and_no_dates_is_marked_skipped_saying_what_to_add(
    conn, client, transport
):
    h.insert_teacher(conn, "zebulon-q-nonesuch", "Zebulon Q. Nonesuch")
    before = h.teacher(conn, "zebulon-q-nonesuch")

    result = _enrich(conn, client, "zebulon-q-nonesuch")

    assert (result.outcome, result.reason) == ("skipped", "no_match")
    assert _without_suggestion(h.teacher(conn, "zebulon-q-nonesuch")) == _without_suggestion(
        before
    )
    stored = h.suggestion(conn, "zebulon-q-nonesuch")
    assert stored["skipped"] is True
    assert set(stored["to_add"]) == ALL_TO_ADD
    assert (stored["wikidata_qid"], stored["lcnaf_id"], stored["dates"]) == (None, None, "")
    _evidence(stored)
    assert transport.to("www.wikidata.org") and transport.to("id.loc.gov")  # both were asked


def test_f35_a_dated_teacher_with_a_suggestion_is_not_skipped(conn, client):
    h.insert_teacher(conn, "emmet-fox", "Emmet Fox", born=1886, died=1951)

    result = _enrich(conn, client, "emmet-fox")

    assert result.outcome == "suggested"
    stored = h.suggestion(conn, "emmet-fox")
    assert stored["skipped"] is False
    assert stored["to_add"] == []


# --- Check 6: the sync step ----------------------------------------------------------------


def _sync(conn, text, client, *, commit, now):
    from portraits.teachers.sync import sync_teachers

    return sync_teachers(conn, text, client=client, commit=commit, now=now, enrich=True)


def _named(transport, name: str) -> list[str]:
    """Requests that searched for `name` (Wikidata's name search or LoC's suggest2)."""
    hits = []
    for request, params in zip(transport.requests, transport.params(), strict=True):
        if params.get("search") == name or params.get("q") == name:
            hits.append(str(request.url))
    return hits


def test_f35_the_sync_enriches_only_teachers_still_lacking_an_id_or_dates_and_a_second_sync_makes_no_request_for_teachers_already_settled(  # noqa: E501
    tmp_path, conn
):
    text = h.authors_csv(
        "Annie Rix Militz,,,US,New Thought,1,active,20,,,,,",
        "Horatio W. Dresser,,1866-1954,US,New Thought,1,active,18,,,,Q9900003502,n80003502",
    )

    first = h.Transport()
    report = _sync(conn, text, h.make_client(tmp_path, first, name="first"),
                   commit="1" * 40, now=NOW)

    # The undated teacher was enriched and accepted; the settled one wasn't searched for.
    militz = h.teacher(conn, "annie-rix-militz")
    assert (militz["wikidata_qid"], militz["lcnaf_id"]) == ("Q9900003501", "n80003501")
    assert (militz["born"], militz["died"]) == (1856, 1924)
    assert militz["ids_from"] == "resolved_by_tool"
    assert militz["dates_from"] == "resolved_by_tool"
    assert _named(first, "Annie Rix Militz")
    assert _named(first, "Horatio W. Dresser") == []
    assert first.to("id.loc.gov")
    dresser = h.teacher(conn, "horatio-w-dresser")
    assert dresser["ids_from"] == "list" and dresser["dates_from"] == "list"
    assert dresser["suggestion"] is None
    # Eligibility (IN-04) is set after the enrichment.
    assert report.eligibility["annie-rix-militz"] == "qid"
    assert first.unexpected == []

    # A second sync of the same list, with an empty cache: nothing is searched again.
    second = h.Transport()
    _sync(conn, text, h.make_client(tmp_path, second, name="second"),
          commit="1" * 40, now=NOW + timedelta(days=1))

    assert second.to("id.loc.gov") == []
    assert [p for p in second.params() if p.get("action") == "wbsearchentities"] == []
    assert not any("Q9900003501" in u or "Militz" in u for u in second.urls())
    assert second.unexpected == []
    # The settled teacher keeps what the tool found, though the list still lacks it.
    again = h.teacher(conn, "annie-rix-militz")
    for field in ("wikidata_qid", "lcnaf_id", "born", "died", "ids_from", "dates_from"):
        assert again[field] == militz[field], field
