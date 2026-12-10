"""F-38's checks, part 2: `portraits survey [--teacher ID] [--json]` (SRC-14).

Shapes this file fixes (the card names the command and its module; the rest is the test author's
plainest choice, following F-31's `portraits sync`; `SurveyReport` is fixed in test_f38_survey.py):

- `src/portraits/cli/commands/survey.py` defines F-01's `COMMAND` named `survey`, with the option
  `--teacher ID`. It's run here as `main(["survey", ..., "--json"], ctx_factory=lambda: ctx)` with
  an F-04 `Ctx` from `make_test_ctx(db=..., settings=..., env=..., http=..., clock=...,
  models=..., store=...)`:
  - its sources are `portraits.sources.registry.load_sources()`, called when the command runs
    (F-09: every module in `portraits.sources.registered`, not cached). The tests point that
    package's `__path__` at a fixture folder, so the registry holds only sources these fixtures
    answer, whether or not F-10 or F-34 are registered in the tree;
  - its teachers are the `teachers` rows with `on_list = 1` (all of them, or the one `--teacher`
    names), each passed to the sources with `teacher_id`, `name`, `aliases` (the column's JSON
    list, decoded), `born`, `died`, `wikidata_qid` and `lcnaf_id`;
  - it makes its requests through `ctx.http`, writes through `ctx.db` and takes `now` from
    `ctx.clock.now()`, then calls `run_survey`;
  - success: exit 0, one JSON object on stdout, F-01's `{"ok": true, "command": "survey",
    "result": {...}}`, whose `result` is `dataclasses.asdict(SurveyReport)`, equal to the JSON
    kept in the `runs` row's `report`;
  - `--teacher` naming no teacher on the list: exit 1, `ok` false, the error's message names the
    id, no request is made and no `runs` row is written.
- It never calls `ctx.models` or `ctx.store` (the tests pass spies that fail if called) and writes
  no other table than `runs`.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f38"
NOW = datetime(2026, 12, 9, 4, 0, tzinfo=UTC)
STAND_INS = ("f38_commons", "f38_standin")


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load("f38_recorded_transport", FIXTURES / "recorded_transport.py")


# F-04's `teachers` rows, as F-31 stores them: the five recorded teachers, and one who has left
# the list (her Wikidata id has no recording: surveying her would fail on an unmatched request).
TEACHERS = [
    ("charles-fillmore", "Charles Fillmore", ["Charles S. Fillmore"], 1854, 1948,
     "Q9900003801", "n80003801", 1),
    ("emma-curtis-hopkins", "Emma Curtis Hopkins", [], 1849, 1925, "Q9900003802",
     "n80003802", 1),
    ("ralph-waldo-trine", "Ralph Waldo Trine", ["R. W. Trine"], 1866, 1958, "Q9900003803",
     None, 1),
    ("myrtle-fillmore", "Myrtle Fillmore", ["Mary Caroline Page"], 1845, 1931, "Q9900003804",
     None, 1),
    ("clara-example", "Clara Example", [], None, None, None, None, 1),
    ("off-the-list", "Off The List", [], 1850, 1920, "Q9900003899", None, 0),
]
ON_LIST = {t[0] for t in TEACHERS if t[7]}


class Spy:
    """A port that records every call and fails it."""

    def __init__(self):
        self.calls: list[str] = []

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def call(*args, **kwargs):
            self.calls.append(name)
            raise AssertionError(f"the survey called {name}")

        return call


def _add_teachers(conn) -> None:
    for tid, name, aliases, born, died, qid, lcnaf, on_list in TEACHERS:
        conn.execute(
            "INSERT INTO teachers (teacher_id, name, aliases, born, died, wikidata_qid, "
            "lcnaf_id, ids_from, dates_from, key_works, suggestion, list_row, on_list, "
            "first_seen, last_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                tid, name, json.dumps(aliases), born, died, qid, lcnaf,
                "list" if (qid or lcnaf) else "none",
                "list" if (born or died) else "none",
                json.dumps([]), json.dumps({}),
                json.dumps({"row": 2, "commit": "1" * 40}), on_list,
                "2026-12-08T03:00:00+00:00", "2026-12-09T03:00:00+00:00",
            ),
        )
    conn.commit()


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


def _forget_stand_ins() -> None:
    for name in STAND_INS:
        sys.modules.pop(f"portraits.sources.registered.{name}", None)


@pytest.fixture
def registry(monkeypatch):
    """Point the registry's folder at the given fixture folder for one test."""
    import portraits.sources.registered as registered

    def use(folder: Path) -> None:
        _forget_stand_ins()
        monkeypatch.setattr(registered, "__path__", [str(folder)])

    yield use
    _forget_stand_ins()


@pytest.fixture
def world(tmp_path):
    from portraits.config import load_settings, read_env
    from portraits.context import FakeClock, make_test_ctx
    from portraits.db.store import open_test_db
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f38-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    settings = load_settings()
    env = read_env(env_file)
    transport = helpers.RecordedTransport(FIXTURES)
    client = make_http_client(settings, env, mode="live", transport=transport,
                              cache_dir=tmp_path / "http-cache")
    conn = open_test_db(tmp_path / "f38-cmd.db")
    _add_teachers(conn)
    models, store = Spy(), Spy()
    ctx = make_test_ctx(db=conn, settings=settings, env=env, http=client,
                        clock=FakeClock(NOW), models=models, store=store)
    return {"ctx": ctx, "conn": conn, "transport": transport, "models": models, "store": store}


def _run(ctx, capsys, *args: str) -> tuple[int, dict]:
    from portraits.cli.__main__ import main

    capsys.readouterr()
    code = main(["survey", *args, "--json"], ctx_factory=lambda: ctx)
    out = capsys.readouterr().out
    assert out.count("\n") == 1, out
    return code, json.loads(out)


def _runs(conn) -> list:
    return conn.execute("SELECT * FROM runs ORDER BY run_id").fetchall()


# --- Check 4: every registered source, and none that isn't -----------------------------------


def test_f38_the_survey_uses_every_source_in_f09s_registry(world, registry, capsys):
    registry(FIXTURES / "registered")

    code, answer = _run(world["ctx"], capsys)

    assert code == 0, answer
    result = answer["result"]
    assert result["sources"] == ["commons", "standin"]  # load_sources() sorts by name
    assert set(result["by_source"]) == {"commons", "standin"}
    assert result["by_source"]["standin"]["candidates"] == 2
    assert result["by_source"]["commons"]["candidates"] == 5
    assert result["counts"]["candidates"] == 7
    assert {t["teacher_id"] for t in result["teachers"]} == ON_LIST  # off-the-list isn't surveyed
    assert set(result["no_candidate"]) == {"myrtle-fillmore", "clara-example"}
    assert world["transport"].unmatched == []


def test_f38_the_survey_runs_without_a_source_that_isnt_registered(
    world, registry, capsys, tmp_path
):
    # F-10 or F-34 parked: the registry holds Commons alone
    only_commons = tmp_path / "registered-commons-only"
    only_commons.mkdir()
    shutil.copy(FIXTURES / "registered" / "f38_commons.py", only_commons / "f38_commons.py")
    registry(only_commons)

    code, answer = _run(world["ctx"], capsys)

    assert code == 0, answer
    result = answer["result"]
    assert result["sources"] == ["commons"]
    assert set(result["by_source"]) == {"commons"}
    assert result["counts"]["candidates"] == 5
    assert {t["teacher_id"] for t in result["teachers"]} == ON_LIST
    assert world["transport"].unmatched == []


# --- Check 5: the runs row, and `--teacher <id> --json` --------------------------------------


def test_f38_the_report_is_kept_as_a_runs_row_and_survey_teacher_json_prints_it_as_one_json_object(  # noqa: E501
    world, registry, capsys
):
    registry(FIXTURES / "registered")
    conn = world["conn"]

    code, answer = _run(world["ctx"], capsys, "--teacher", "charles-fillmore")

    assert code == 0, answer
    assert answer["ok"] is True
    assert answer["command"] == "survey"
    result = answer["result"]
    assert [t["teacher_id"] for t in result["teachers"]] == ["charles-fillmore"]
    assert result["counts"]["teachers"] == 1
    assert result["counts"]["candidates"] == 4
    assert {k: v for k, v in result["counts"]["by_tier"].items() if v} == {
        "tier1": 3,
        "tier2": 1,
        "refused": 1,
    }
    assert len(result["pairs"]["charles-fillmore"]) == 6
    assert result["no_candidate"] == []

    rows = _runs(conn)
    assert len(rows) == 1
    assert rows[0]["kind"] == "survey"
    assert rows[0]["run_id"] == result["run_id"]
    assert datetime.fromisoformat(rows[0]["started"]) == NOW
    assert json.loads(rows[0]["report"]) == result

    # only Fillmore was searched
    urls = world["transport"].urls()
    assert any("Q9900003801" in u for u in urls)
    assert not any(q in u for u in urls for q in ("Q9900003802", "Q9900003803", "Q9900003804"))
    assert world["transport"].unmatched == []


def test_f38_survey_teacher_with_an_id_not_on_the_list_fails_naming_it_and_writes_nothing(
    world, registry, capsys
):
    registry(FIXTURES / "registered")
    conn = world["conn"]
    before = _snapshot(conn)

    for missing in ("nobody-here", "off-the-list"):
        code, answer = _run(world["ctx"], capsys, "--teacher", missing)
        assert code == 1, answer
        assert answer["ok"] is False
        assert missing in answer["error"]["message"]

    assert world["transport"].requests == []
    assert _runs(conn) == []
    assert _snapshot(conn) == before


# --- Check 2 (through the command): the clients assert it -------------------------------------


def test_f38_the_survey_command_makes_no_model_call_no_store_write_and_no_portrait(
    world, registry, capsys
):
    registry(FIXTURES / "registered")
    conn = world["conn"]
    before = _snapshot(conn)

    code, answer = _run(world["ctx"], capsys)

    assert code == 0, answer
    assert world["models"].calls == []
    assert world["store"].calls == []
    assert world["transport"].hosts() <= {"www.wikidata.org", "commons.wikimedia.org"}
    after = _snapshot(conn)
    assert {name for name in after if after[name] != before.get(name)} == {"runs"}
    assert len(after["runs"]) == 1
