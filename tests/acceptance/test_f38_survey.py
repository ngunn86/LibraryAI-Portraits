"""F-38's checks, part 1: `run_survey` on five recorded teachers (SRC-14; for TRI-02 and PIP-20).

Shapes this file fixes (the card names the module, the function, its arguments, `SurveyReport` and
the `runs` row of kind `survey`; the rest is the test author's plainest choice):

- `portraits.pipeline.survey.run_survey(conn, sources, teachers, *, client, now) -> SurveyReport`:
  - `conn`: an F-04 connection (`open_test_db(...)`); `client`: F-06's `HttpClient`, handed to
    each source's `find(client, teacher)`; `now`: an aware `datetime`;
  - `sources`: F-09's `RegisteredSource` objects (`name`, `hosts`, `find`, `fetch_by_id`), used in
    the order given; the survey calls only `find`, once per teacher and source;
  - `teachers`: objects with `teacher_id` and F-09's teacher fields (`name`, `aliases`, `born`,
    `died`, `wikidata_qid`, `lcnaf_id`), surveyed in the order given;
  - it reads what each source finds only through the attributes F-09's `FoundCandidate` fixes:
    `source`, `source_id`, `matched_by`, `verdict` (`tier1`, `tier2`, `held`, `refused`),
    `licence_tier`, `width`, `height`, `bytes` (`tests/fixtures/f38/registered/f38_standin.py`
    returns a look-alike with those attributes, not F-09's class).
- **A candidate** is a file found with verdict `tier1` or `tier2`. Held and refused files are
  counted under `by_tier` and listed under the teacher's `found`, but are never candidates: not in
  `candidates`, `by_rule`, `teachers_with_candidates` or `pairs`.
- `SurveyReport` is a dataclass whose `dataclasses.asdict()` is JSON-serialisable, with:
  - `run_id: int`: the `runs` row it was kept in;
  - `sources: list[str]`: the names of the sources used, in the order given;
  - `teachers: list[dict]`, one per teacher in the order given: `{"teacher_id", "name", "found"}`,
    `found` being one dict per file any source returned (every verdict), each with at least
    `source`, `source_id`, `matched_by`, `verdict`, `licence_tier`, `width`, `height`, `bytes`;
  - `counts: dict`: `{"teachers", "teachers_with_candidates", "candidates", "by_rule",
    "by_tier"}` over every source; `by_rule` maps a rule (`matched_by`) to its number of
    candidates; `by_tier` maps `tier1`, `tier2`, `held` and `refused` to the number of files
    found with that verdict (a zero entry in either may be present or left out);
  - `by_source: dict[str, dict]`: for each source used, `{"teachers_with_candidates",
    "candidates", "by_rule", "by_tier"}`, as `counts` but for that source alone;
  - `no_candidate: list[str]`: the ids of the teachers with no candidate from any source, in the
    teachers' order;
  - `pairs: dict[str, list[list[dict]]]`: for exactly the teachers with two or more candidates,
    keyed by `teacher_id`: every unordered pair of that teacher's candidates, once each, each pair
    a list of two `{"source", "source_id"}` dicts (the pairs PIP-20's thresholds are checked on).
- The `runs` row (F-04's columns): `kind` `survey`, `started` the ISO 8601 of `now`, and `report`
  the JSON of `dataclasses.asdict(report)`. The survey writes nothing else: every other table is
  left as it was.

The five teachers (`tests/fixtures/f38/README.md` has the table): Charles Fillmore (P18, three
tagged images, a refused one and a PDF on Commons; a `name_dates` record on the stand-in), Emma
Curtis Hopkins (a tier 2 P18 and a held CC BY-SA 1.0 file; an `lcnaf_id` record), Ralph Waldo Trine
(no P18, one tagged image), Myrtle Fillmore (nothing on Commons; a refused record) and Clara Example
(no ids, no years: Commons makes no request for her, as F-09 fixes).

The responses are hand-made (see `tests/fixtures/f38/README.md`): the workspace couldn't reach
the sources. Their request forms are F-08's and F-09's (test_f09_commons.py's docstring).
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f38"
NOW = datetime(2026, 12, 9, 4, 0, tzinfo=UTC)


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load("f38_recorded_transport", FIXTURES / "recorded_transport.py")
Teacher = helpers.Teacher

FILLMORE = Teacher("charles-fillmore", "Charles Fillmore", ["Charles S. Fillmore"], 1854, 1948,
                   "Q9900003801", "n80003801")
HOPKINS = Teacher("emma-curtis-hopkins", "Emma Curtis Hopkins", [], 1849, 1925, "Q9900003802",
                  "n80003802")
TRINE = Teacher("ralph-waldo-trine", "Ralph Waldo Trine", ["R. W. Trine"], 1866, 1958,
                "Q9900003803", None)
MYRTLE = Teacher("myrtle-fillmore", "Myrtle Fillmore", ["Mary Caroline Page"], 1845, 1931,
                 "Q9900003804", None)
CLARA = Teacher("clara-example", "Clara Example", [], None, None, None, None)
FIVE = [FILLMORE, HOPKINS, TRINE, MYRTLE, CLARA]

F_P18 = "File:Charles Fillmore 1910.jpg"
F_DESK = "File:Charles Fillmore at his desk.jpg"
F_PAIR = "File:Charles and Myrtle Fillmore 1890s.jpg"
F_NC = "File:Charles Fillmore NC.jpg"
F_PDF = "File:Charles Fillmore Christian Healing.pdf"
E_P18 = "File:Emma Curtis Hopkins portrait.jpg"
E_SA1 = "File:Emma Curtis Hopkins 1888 BY-SA-1.jpg"
T_FILE = "File:Ralph Waldo Trine 1900.jpg"

# Every file found: (source, source_id, matched_by, verdict, licence_tier), by teacher.
FOUND = {
    "charles-fillmore": {
        ("commons", F_P18, "wikidata_p18", "tier1", 1),
        ("commons", F_DESK, "commons_p180", "tier1", 1),
        ("commons", F_PAIR, "commons_p180", "tier2", 2),
        ("commons", F_NC, "commons_p180", "refused", None),
        ("standin", "standin-101", "name_dates", "tier1", 1),
    },
    "emma-curtis-hopkins": {
        ("commons", E_P18, "wikidata_p18", "tier2", 2),
        ("commons", E_SA1, "commons_p180", "held", None),
        ("standin", "standin-102", "lcnaf_id", "tier1", 1),
    },
    "ralph-waldo-trine": {("commons", T_FILE, "commons_p180", "tier1", 1)},
    "myrtle-fillmore": {("standin", "standin-103", "name_dates", "refused", None)},
    "clara-example": set(),
}

# Each candidate's size: (width, height, bytes).
SIZES = {
    F_P18: (2400, 3000, 1534567),
    F_DESK: (1200, 1500, 640000),
    F_PAIR: (1500, 1100, 720000),
    "standin-101": (3000, 4000, 2100000),
    E_P18: (1000, 1400, 410000),
    "standin-102": (2000, 2600, 1300000),
    T_FILE: (1100, 1500, 380000),
}


@pytest.fixture
def transport():
    return helpers.RecordedTransport(FIXTURES)


@pytest.fixture
def client(tmp_path, transport):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f38-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=transport,
        cache_dir=tmp_path / "http-cache",
    )


@pytest.fixture
def conn(tmp_path):
    from portraits.db.store import open_test_db

    return open_test_db(tmp_path / "f38.db")


@pytest.fixture
def sources():
    from portraits.sources.registered import commons

    standin = _load("f38_standin_direct", FIXTURES / "registered" / "f38_standin.py")
    return [commons.SOURCE, standin.SOURCE]


def _survey(conn, sources, teachers, client):
    from portraits.pipeline.survey import run_survey

    return run_survey(conn, sources, teachers, client=client, now=NOW)


def _as_json(report) -> dict:
    assert dataclasses.is_dataclass(report)
    return json.loads(json.dumps(dataclasses.asdict(report)))


def _nonzero(counts: dict) -> dict:
    return {k: v for k, v in counts.items() if v}


def _snapshot(conn) -> dict[str, list]:
    names = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    ]
    return {
        n: sorted((tuple(r) for r in conn.execute(f"SELECT * FROM {n}").fetchall()), key=repr)
        for n in sorted(names)
    }


def _pair_set(pairs: list) -> set[frozenset]:
    out = set()
    for pair in pairs:
        assert len(pair) == 2, pair
        out.add(frozenset((p["source"], p["source_id"]) for p in pair))
    return out


# --- Check 1: the counts by source, rule and licence tier (the main example) -----------------


def test_f38_on_the_recorded_responses_for_five_teachers_the_counts_by_source_rule_and_licence_tier_match(  # noqa: E501
    conn, sources, client, transport
):
    report = _as_json(_survey(conn, sources, FIVE, client))

    assert report["sources"] == ["commons", "standin"]

    counts = report["counts"]
    assert counts["teachers"] == 5
    assert counts["teachers_with_candidates"] == 3
    assert counts["candidates"] == 7
    assert _nonzero(counts["by_rule"]) == {
        "wikidata_p18": 2,
        "commons_p180": 3,
        "name_dates": 1,
        "lcnaf_id": 1,
    }
    assert _nonzero(counts["by_tier"]) == {"tier1": 5, "tier2": 2, "held": 1, "refused": 2}

    assert set(report["by_source"]) == {"commons", "standin"}
    commons = report["by_source"]["commons"]
    assert commons["teachers_with_candidates"] == 3
    assert commons["candidates"] == 5
    assert _nonzero(commons["by_rule"]) == {"wikidata_p18": 2, "commons_p180": 3}
    assert _nonzero(commons["by_tier"]) == {"tier1": 3, "tier2": 2, "held": 1, "refused": 1}
    standin = report["by_source"]["standin"]
    assert standin["teachers_with_candidates"] == 2
    assert standin["candidates"] == 2
    assert _nonzero(standin["by_rule"]) == {"name_dates": 1, "lcnaf_id": 1}
    assert _nonzero(standin["by_tier"]) == {"tier1": 2, "refused": 1}

    assert transport.unmatched == []


def test_f38_each_teacher_lists_every_file_found_with_its_rule_tier_and_size(
    conn, sources, client
):
    report = _as_json(_survey(conn, sources, FIVE, client))

    assert [t["teacher_id"] for t in report["teachers"]] == [t.teacher_id for t in FIVE]
    assert [t["name"] for t in report["teachers"]] == [t.name for t in FIVE]
    for entry in report["teachers"]:
        found = {
            (f["source"], f["source_id"], f["matched_by"], f["verdict"], f["licence_tier"])
            for f in entry["found"]
        }
        assert found == FOUND[entry["teacher_id"]], entry["teacher_id"]
        assert len(entry["found"]) == len(found), entry["teacher_id"]  # each file once
        for f in entry["found"]:
            if f["verdict"] in ("tier1", "tier2"):
                assert (f["width"], f["height"], f["bytes"]) == SIZES[f["source_id"]], f
    # the PDF tagged as depicting Fillmore isn't an image: F-09 leaves it out
    every = {f["source_id"] for t in report["teachers"] for f in t["found"]}
    assert F_PDF not in every


def test_f38_the_survey_makes_exactly_the_recorded_requests(conn, sources, client, transport):
    _survey(conn, sources, FIVE, client)
    listed = json.loads((FIXTURES / "record.json").read_text(encoding="utf-8"))["urls"]
    made = {helpers.normalise_url(u) for u in transport.urls()}
    assert made == {helpers.normalise_url(u) for u in listed}
    assert transport.unmatched == []


# --- Check 2: no download, no model call, no portrait ----------------------------------------


def test_f38_no_file_download_model_call_or_portrait_is_made(conn, sources, client, transport):
    archive = Path(os.environ["PORTRAITS_ARCHIVE"])  # tests/conftest.py points it into tmp_path
    before = _snapshot(conn)

    _survey(conn, sources, FIVE, client)

    # every request asked a source's API; none fetched a file
    assert transport.hosts() <= {"www.wikidata.org", "commons.wikimedia.org"}
    for url in transport.urls():
        assert "upload.wikimedia.org" not in url, url
        assert "tile.loc.gov" not in url, url
        assert "iiif.wellcomecollection.org" not in url, url
    assert all(r.method == "GET" for r in transport.requests)

    # nothing but the run's own row was written: no candidate, photograph, portrait, file,
    # package or spend line
    after = _snapshot(conn)
    changed = {name for name in after if after[name] != before.get(name)}
    assert changed == {"runs"}
    assert len(after["runs"]) == len(before["runs"]) + 1
    assert not archive.exists() or not any(archive.rglob("*"))


# --- Check 3: the teachers with no candidate, and the pairs worth comparing -------------------


def test_f38_the_report_lists_the_teachers_with_no_candidate_and_the_pairs_worth_comparing(
    conn, sources, client
):
    report = _as_json(_survey(conn, sources, FIVE, client))

    # Myrtle Fillmore has only a refused record; Clara Example has nothing at all
    assert report["no_candidate"] == ["myrtle-fillmore", "clara-example"]

    # the pairs, for exactly the teachers with two or more candidates
    assert set(report["pairs"]) == {"charles-fillmore", "emma-curtis-hopkins"}

    fillmore = [("commons", F_P18), ("commons", F_DESK), ("commons", F_PAIR),
                ("standin", "standin-101")]
    expected = {
        frozenset((fillmore[i], fillmore[j]))
        for i in range(len(fillmore))
        for j in range(i + 1, len(fillmore))
    }
    assert len(report["pairs"]["charles-fillmore"]) == 6  # each unordered pair once
    assert _pair_set(report["pairs"]["charles-fillmore"]) == expected

    assert len(report["pairs"]["emma-curtis-hopkins"]) == 1
    assert _pair_set(report["pairs"]["emma-curtis-hopkins"]) == {
        frozenset({("commons", E_P18), ("standin", "standin-102")})
    }


def test_f38_held_and_refused_files_are_never_candidates_or_paired(conn, sources, client):
    report = _as_json(_survey(conn, sources, FIVE, client))
    paired = {
        (p["source"], p["source_id"])
        for pairs in report["pairs"].values()
        for pair in pairs
        for p in pair
    }
    for not_a_candidate in (("commons", F_NC), ("commons", E_SA1), ("standin", "standin-103")):
        assert not_a_candidate not in paired, not_a_candidate
    # a teacher with one candidate has no pair, and isn't among those with none
    assert "ralph-waldo-trine" not in report["pairs"]
    assert "ralph-waldo-trine" not in report["no_candidate"]


# --- Check 4 (direct): a source that isn't registered isn't needed --------------------------


def test_f38_the_survey_runs_with_only_the_sources_it_is_given(conn, client, transport):
    from portraits.sources.registered import commons

    report = _as_json(_survey(conn, [commons.SOURCE], FIVE, client))

    assert report["sources"] == ["commons"]
    assert set(report["by_source"]) == {"commons"}
    assert report["counts"]["candidates"] == 5
    assert _nonzero(report["counts"]["by_rule"]) == {"wikidata_p18": 2, "commons_p180": 3}
    assert report["no_candidate"] == ["myrtle-fillmore", "clara-example"]
    assert set(report["pairs"]) == {"charles-fillmore"}  # Hopkins has one candidate here
    assert transport.unmatched == []


# --- Check 5 (direct): the report is kept as a `runs` row of kind `survey` -------------------


def test_f38_the_report_is_kept_as_a_runs_row_of_kind_survey(conn, sources, client):
    report = _survey(conn, sources, FIVE, client)
    as_json = _as_json(report)

    rows = conn.execute("SELECT * FROM runs").fetchall()
    assert len(rows) == 1
    row = rows[0]
    assert row["run_id"] == report.run_id == as_json["run_id"]
    assert row["kind"] == "survey"
    assert datetime.fromisoformat(row["started"]) == NOW
    assert json.loads(row["report"]) == as_json

    # a second survey keeps a second row; the first is left as it was
    second = _survey(conn, sources, [TRINE], client)
    rows = conn.execute("SELECT * FROM runs ORDER BY run_id").fetchall()
    assert [r["run_id"] for r in rows] == [report.run_id, second.run_id]
    assert json.loads(rows[0]["report"]) == as_json
    assert json.loads(rows[1]["report"])["counts"]["teachers"] == 1
