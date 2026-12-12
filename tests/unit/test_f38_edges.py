"""F-38's own edge cases: a failing source keeps nothing, and repeats from one source count once."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from portraits.context import FakeClock, make_test_ctx
from portraits.db.store import open_test_db
from portraits.pipeline.survey import SurveyTeacher, run_survey

NOW = datetime(2026, 12, 9, 4, 0, tzinfo=UTC)
TEACHER = SurveyTeacher("t-1", "Test Teacher", [], 1850, 1920, None, None)


@dataclass
class Found:
    source: str
    source_id: str
    matched_by: str = "name_dates"
    verdict: str = "tier1"
    licence_tier: int | None = 1
    width: int = 1000
    height: int = 1200
    bytes: int = 500000


@dataclass
class Source:
    name: str
    answers: list

    def find(self, client, teacher):
        if isinstance(self.answers, Exception):
            raise self.answers
        return list(self.answers)


def test_f38_a_source_found_twice_counts_once_and_makes_no_pair_with_itself():
    conn = open_test_db()
    source = Source("one", [Found("one", "a"), Found("one", "a"), Found("one", "b")])
    report = run_survey(conn, [source], [TEACHER], client=None, now=NOW)
    assert report.counts["candidates"] == 2
    assert [f["source_id"] for f in report.teachers[0]["found"]] == ["a", "b"]
    assert report.pairs == {"t-1": [[{"source": "one", "source_id": "a"},
                                     {"source": "one", "source_id": "b"}]]}


def test_f38_a_failing_source_keeps_no_runs_row():
    conn = open_test_db()
    good = Source("good", [Found("good", "a")])
    bad = Source("bad", httpx.ConnectError("no route"))
    try:
        run_survey(conn, [good, bad], [TEACHER], client=None, now=NOW)
    except httpx.ConnectError:
        pass
    else:
        raise AssertionError("the source's error was swallowed")
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


def test_f38_the_command_answers_a_failing_source_as_an_error(monkeypatch, capsys):
    from portraits.cli import __main__ as cli
    from portraits.cli.commands import survey as command

    conn = open_test_db()
    conn.execute(
        "INSERT INTO teachers (teacher_id, name, aliases, on_list) VALUES (?, ?, ?, 1)",
        ("t-1", "Test Teacher", json.dumps([])),
    )
    conn.commit()
    bad = Source("bad", httpx.ConnectError("no route"))
    monkeypatch.setattr(command, "load_sources", lambda: [bad])
    ctx = make_test_ctx(db=conn, clock=FakeClock(NOW))

    code = cli.main(["survey", "--json"], ctx_factory=lambda: ctx)
    answer = json.loads(capsys.readouterr().out)
    assert code == 1
    assert answer["error"]["code"] == "source"
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


def test_f38_the_command_answers_a_wikidata_error_as_a_source_error(monkeypatch, capsys):
    from portraits.cli import __main__ as cli
    from portraits.cli.commands import survey as command
    from portraits.sources.wikidata import WikidataError

    conn = open_test_db()
    conn.execute(
        "INSERT INTO teachers (teacher_id, name, aliases, on_list) VALUES (?, ?, ?, 1)",
        ("t-1", "Test Teacher", json.dumps([])),
    )
    conn.commit()
    monkeypatch.setattr(command, "load_sources",
                        lambda: [Source("bad", WikidataError("unexpected answer"))])
    ctx = make_test_ctx(db=conn, clock=FakeClock(NOW))

    code = cli.main(["survey", "--json"], ctx_factory=lambda: ctx)
    answer = json.loads(capsys.readouterr().out)
    assert code == 1
    assert answer["error"]["code"] == "source"
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


def test_f38_the_runs_row_keeps_ended_and_the_counts():
    conn = open_test_db()
    report = run_survey(conn, [Source("one", [Found("one", "a")])], [TEACHER], client=None,
                        now=NOW)
    row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (report.run_id,)).fetchone()
    assert datetime.fromisoformat(row["ended"]) == NOW
    assert json.loads(row["counts"]) == report.counts
