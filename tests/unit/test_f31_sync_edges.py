"""F-31 builder's unit tests: slugs, found ids, a teacher coming back, odd GitHub answers."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime

import pytest

from portraits.db.store import open_test_db
from portraits.teachers.authors import AuthorsFileError
from portraits.teachers.github import GitHubReadError, fetch_authors_csv
from portraits.teachers.sync import slugify, sync_teachers

NOW = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)
HEADER = "name,aliases,dates,status,wikidata_qid,lcnaf_id\n"


class NoNetwork:
    def get_json(self, url, **kw):
        raise AssertionError(f"unexpected request: {url}")


class Answer:
    def __init__(self, answer):
        self.answer = answer
        self.urls: list[str] = []

    def get_json(self, url, **kw):
        self.urls.append(url)
        return self.answer


class Settings:
    def value(self, key):
        return {"sources.library_pipeline.owner": "o",
                "sources.library_pipeline.repo": "r"}[key]


def test_f31_slugify_handles_accents_punctuation_and_empty_names():
    assert slugify("Émile Coué") == "emile-coue"
    assert slugify("  RALPH  Waldo -- Trine. ") == "ralph-waldo-trine"
    assert slugify("Ørsted, H. C.") == "rsted-h-c"
    assert slugify("...") == "teacher"


def test_f31_two_new_rows_with_one_slug_get_2_and_3():
    conn = open_test_db()
    text = HEADER + "Ann Lee,,1800-1850,active,,\nAnn Lee,,1810-1860,active,,\n" \
        "Ann Lee,,1820-1870,active,,\n"
    report = sync_teachers(conn, text, client=NoNetwork(), commit="c", now=NOW)
    assert report.added == ["ann-lee", "ann-lee-2", "ann-lee-3"]
    assert [c["slug"] for c in report.slug_clashes] == ["ann-lee", "ann-lee"]


def test_f31_ids_and_years_the_tool_found_are_kept_when_the_list_gives_none():
    conn = open_test_db()
    sync_teachers(conn, HEADER + "Ann Lee,,,active,,\n", client=NoNetwork(), commit="c", now=NOW)
    conn.execute("UPDATE teachers SET wikidata_qid = 'Q5', ids_from = 'found', born = 1800,"
                 " died = 1850, dates_from = 'found'")
    conn.commit()
    report = sync_teachers(conn, HEADER + "Ann Lee,,,active,,\n", client=NoNetwork(),
                           commit="c", now=NOW)
    row = dict(conn.execute("SELECT * FROM teachers").fetchone())
    assert (row["wikidata_qid"], row["ids_from"], row["born"], row["dates_from"]) == (
        "Q5", "found", 1800, "found")
    assert report.unchanged == ["ann-lee"]
    assert report.eligibility == {"ann-lee": "qid"}


def test_f31_a_teacher_back_on_the_list_is_reported_as_updated():
    conn = open_test_db()
    text = HEADER + "Ann Lee,,1800-1850,active,,\nBo Day,,,active,,\n"
    sync_teachers(conn, text, client=NoNetwork(), commit="c", now=NOW)
    gone = sync_teachers(conn, HEADER + "Bo Day,,,active,,\n", client=NoNetwork(), commit="c",
                         now=NOW)
    assert gone.left_list == ["ann-lee"]
    back = sync_teachers(conn, text, client=NoNetwork(), commit="c", now=NOW)
    assert back.updated == ["ann-lee"] and back.added == [] and back.left_list == []


def _contents(raw: bytes, **extra) -> dict:
    return {"type": "file", "encoding": "base64", "sha": "abc",
            "content": base64.b64encode(raw).decode("ascii"), **extra}


def test_f31_fetch_reads_the_file_and_refuses_odd_answers():
    client = Answer(_contents(b"name\n"))
    assert fetch_authors_csv(client, "t", Settings()) == ("name\n", "abc")
    assert client.urls == ["https://api.github.com/repos/o/r/contents/collection/authors.csv"]

    for odd in ([], {"type": "dir"}, _contents(b"x", encoding="none"),
                {**_contents(b"x"), "sha": ""}, {**_contents(b"x"), "content": "%%%"}):
        with pytest.raises(GitHubReadError):
            fetch_authors_csv(Answer(odd), "t", Settings())

    with pytest.raises(AuthorsFileError) as caught:
        fetch_authors_csv(Answer(_contents(b"Cou\xe9")), "t", Settings())
    assert caught.value.reason == "not_utf8"


def test_f31_the_report_is_json_ready():
    import dataclasses

    conn = open_test_db()
    report = sync_teachers(conn, HEADER + "Ann Lee,,c. 1800,active,,\nBo Day,,,active,,\n",
                           client=NoNetwork(), commit="c", now=NOW)
    as_json = json.loads(json.dumps(dataclasses.asdict(report)))
    assert as_json["row_problems"] == [{"row": 2, "name": "Ann Lee", "reason": "unreadable_date"}]


def test_f31_an_active_author_whose_row_has_a_problem_stays_on_the_list():
    # Review fix: a row with a problem isn't an author no longer active (IN-12).
    conn = open_test_db()
    sync_teachers(conn, HEADER + "Ann Lee,,1800-1850,active,,\n", client=NoNetwork(),
                  commit="c", now=NOW)
    before = dict(conn.execute("SELECT * FROM teachers").fetchone())
    report = sync_teachers(conn, HEADER + "Ann Lee,,c. 1800,active,,\n", client=NoNetwork(),
                           commit="d", now=NOW)
    assert report.left_list == []
    assert [p["reason"] for p in report.row_problems] == ["unreadable_date"]
    assert dict(conn.execute("SELECT * FROM teachers").fetchone()) == before
    assert report.eligibility == {"ann-lee": "lcnaf_or_years"}


class Checks:
    """A client whose Wikidata answers are never reached: check_id is replaced in the test."""

    def get_json(self, url, **kw):
        raise AssertionError(url)


def test_f31_a_refused_wikidata_id_never_matches_another_teacher(monkeypatch):
    # Review fix: the first pass matches by a Wikidata id only once F-08 accepted it.
    import portraits.teachers.sync as sync
    from portraits.sources.wikidata import IdCheck

    verdicts = {"Ann Lee": IdCheck(True, None, None), "Bo Day": IdCheck(False, "not_human", None)}
    monkeypatch.setattr(sync, "check_id", lambda client, qid, row: verdicts[row.name])
    conn = open_test_db()
    sync_teachers(conn, HEADER + "Ann Lee,,1800-1850,active,Q7,\n", client=Checks(),
                  commit="c", now=NOW)
    # Bo Day's row carries Ann's id by mistake; Ann's own row now has none.
    text = HEADER + "Ann Lee,,1800-1850,active,,\nBo Day,,1900-1950,active,Q7,\n"
    report = sync_teachers(conn, text, client=Checks(), commit="d", now=NOW)
    rows = {r["teacher_id"]: dict(r) for r in conn.execute("SELECT * FROM teachers")}
    assert report.added == ["bo-day"] and report.renamed == []
    assert rows["ann-lee"]["name"] == "Ann Lee" and rows["bo-day"]["wikidata_qid"] is None


def test_f31_notes_hold_the_rows_stream_and_tier():
    # Ruling: IN-01's notes are stored, in the column 0003_f31_teacher_notes.sql adds.
    conn = open_test_db()
    text = "name,dates,status,stream,tier\nAnn Lee,1800-1850,active,Unity,2\nBo Day,,active,,\n"
    sync_teachers(conn, text, client=NoNetwork(), commit="c", now=NOW)
    notes = dict(conn.execute("SELECT teacher_id, notes FROM teachers").fetchall())
    assert notes == {"ann-lee": "Stream: Unity; Tier: 2", "bo-day": ""}
    again = sync_teachers(conn, text, client=NoNetwork(), commit="c", now=NOW)
    assert sorted(again.unchanged) == ["ann-lee", "bo-day"]


def _command(http, monkeypatch, tmp_path):
    """Run `portraits sync --json` with `http` as the client; returns (exit code, answer)."""
    import io
    from contextlib import redirect_stdout

    from portraits.cli.__main__ import main
    from portraits.config import Env
    from portraits.context import make_test_ctx

    ctx = make_test_ctx(http=http, env=Env.for_tests(GITHUB_TOKEN="-".join(["t", "f31"])))
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(["sync", "--json"], ctx_factory=lambda: ctx)
    return code, json.loads(out.getvalue())


class Failing:
    """Answers authors.csv, then fails every other request with `error`; or fails at once."""

    def __init__(self, error, csv_first: bool):
        self.error, self.csv_first = error, csv_first

    def get_json(self, url, **kw):
        if self.csv_first and "api.github.com" in url:
            return _contents((HEADER + "Ann Lee,,1800-1850,active,Q7,\n").encode())
        raise self.error


def test_f31_request_failures_get_the_github_and_wikidata_codes(monkeypatch, tmp_path):
    # Review nit: named error codes for a GitHub connection error and a Wikidata failure.
    import httpx

    from portraits.net.client import HttpStatusError

    code, answer = _command(Failing(httpx.ConnectTimeout("timed out"), False), monkeypatch,
                            tmp_path)
    assert code == 1 and answer["error"]["code"] == "github"

    for error in (httpx.ConnectError("no route"), HttpStatusError("https://w.example", 503)):
        code, answer = _command(Failing(error, True), monkeypatch, tmp_path)
        assert code == 1 and answer["error"]["code"] == "wikidata", error
