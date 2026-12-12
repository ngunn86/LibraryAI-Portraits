"""F-26: the end-to-end offline run, Phase 5's gate (AC-01, AC-02, AC-03, RUN-07; SRC-08,
SRC-12, IN-11, OUT-15, OUT-16).

One story, run through the real commands (`portraits sync`, `run --nightly`, `poll`, `deliver`,
`status`, each `main([...], ctx_factory=...)` in this process with `--json`), against the
library stand-in (F-05, `tools/library_standin.py`) on loopback, with F-23's stub world for the
sources and models (see `tests/fixtures/f26/README.md` and `f26_helpers.py`):

1. `sync`: `authors_f26.csv` (six active teachers and one excluded row) through GitHub's
   replayed contents answer; each Wikidata id checked through replayed entities;
2. night 1, `run --nightly` at 2026-12-09 02:00 UTC: four teachers with candidates get
   portraits (3 + 2 + 3 + 1); Malinda Cramer has only a refused file, Annie Rix Militz nothing;
   the night's deliver step makes a package for each portrait; the stand-in takes them all;
3. the stand-in's admin approves Fillmore's P18 portrait, sets it as main, turns down Hopkins's
   1910 portrait as `not_this_teacher`, asks `try_again` on Holmes's 1950 portrait (a note about
   the cut-out: restoration) and `try_link` with a link outside SRC-04's forms (`bad_link`);
4. night 2, 35 days later (every teacher due): the poll applies the five items once, the request
   is worked before any teacher, the full teachers get nothing new, the turned-down photograph is
   never tried again, and the remake's package and the two answers reach the stand-in;
5. the stand-in serves the same items again (a 410 on the stored cursor): all duplicates;
6. night 3, 35 days later: nothing new; then `deliver` and `status`.

The story runs once per module, stage by stage, as far as each test needs (`story(stage)`), so
every test passes alone; its files are in one temporary folder, read only by the tests (F-23's
module-scoped world is the precedent). The cap test builds its own world.

Shapes fixed here (taken from the cards and their locked tests; where they're silent, the
plainest form):
- `run --nightly --json` answers `{"ok": true, "command": "run", "result": {"steps": [...],
  "report": {...}}}` (F-25); the steps are named, in order, `sync`, `poll`, `queue`, `run`,
  `deliver`, `backup` (F-25, with F-45's `poll` and F-58's `deliver`; others may sit between);
  the report has `stopped_by` (None, or the cap's name: `month` here) and `errors` (a list);
- `poll --json`'s `result` is F-45's `PollReport` (`applied`, `duplicates`, `conflicts`,
  `invalid`, `cursor`, `error`); `deliver --json`'s is F-58's `DeliverReport` (`made`,
  `answers`, `skipped`, `failed`, `changed`); `sync --json`'s is F-31's `SyncReport` (`added`);
- records: F-04's tables (`teachers`, `portraits` with `status`, `main`, `replaced_by`,
  `request_id`, `candidate_id`, `photograph_id`; `photographs.set_aside_reason`; `candidates`
  (the rights log) with `verdict`; `library_decisions`, `requests`, `changes` of kind
  `answered`, `portrait_events` with `actor` `library` and the item's id in `detail`; `jobs`);
- the job kinds: the run calls `portraits.pipeline.jobs.teacher.process_teacher` for a teacher
  and `portraits.pipeline.requests.handle_request` for a library request (F-25, F-45);
- packages in `<archive>/Outgoing/<teacher_id>/<portrait_id>-v<N>/`, answers in
  `<archive>/Outgoing/_answers/<item_id>.json` (F-58); the stand-in's `IntakeReport` (`taken`,
  `skipped`, `refused`, `answers`, `waiting`), `status(portrait_id)`, `main`, `closed_by` (F-05).

Gaps noted for the conductor, not tested: no card writes `System/rights-log.csv` after a run
(SRC-12); the rights log is checked in the database and through F-32's `export_rights_csv`.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.loopback

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f26" / "f26_helpers.py"


def _load_helpers():
    if "f26_helpers" in sys.modules:
        return sys.modules["f26_helpers"]
    spec = importlib.util.spec_from_file_location("f26_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["f26_helpers"] = module
    spec.loader.exec_module(module)
    return module


H = _load_helpers()
FILLMORE, HOPKINS, HOLMES, BROOKS, CRAMER, MILITZ = (
    H.FILLMORE, H.HOPKINS, H.HOLMES, H.BROOKS, H.CRAMER, H.MILITZ)
SIX = set(H.TEACHERS)
WITH_CANDIDATES = {FILLMORE: 3, HOPKINS: 2, HOLMES: 3, BROOKS: 1}
SETTLED = ("done", "refused", "conflict")
DAY = 86400.0


class _Split:
    """A monkeypatch for `make_scenario`: attributes on `keep` (undone when the module ends),
    environment variables on `env` (the test's own, undone when the test ends)."""

    def __init__(self, keep, env) -> None:
        self.setattr, self.setitem, self.delattr = keep.setattr, keep.setitem, keep.delattr
        self.setenv, self.delenv = env.setenv, env.delenv


def _steps(answer: dict) -> list[str]:
    return [s if isinstance(s, str) else s["name"] for s in answer["result"]["steps"]]


def _in_order(names: list[str], wanted: list[str]) -> bool:
    found = [names.index(n) for n in wanted if n in names]
    return len(found) == len(wanted) and found == sorted(found)


def _night(sc, stage: str, advance_days: float = 0.0) -> None:
    if advance_days:
        sc.world.clock.advance(advance_days * DAY)
    sc.mark_events(stage)
    sc.marks[f"packages-before:{stage}"] = sorted(sc.packages())
    sc.marks[f"answers-before:{stage}"] = sorted(sc.answers())
    sc.marks[f"candidates-before:{stage}"] = [r["candidate_id"] for r in sc.candidates()]
    sc.marks[f"portraits-before:{stage}"] = sc.portraits()
    sc.marks[stage] = sc.cli("run", "--nightly")


def _state(sc) -> dict:
    out = {}
    for table in ("portraits", "photographs", "library_decisions", "requests", "changes",
                  "portrait_events", "jobs", "candidates", "packages"):
        rows = sc.db.execute(f"SELECT * FROM {table}").fetchall()  # noqa: S608 - fixed names
        out[table] = sorted((tuple(r) for r in rows), key=repr)
    return out


def _stamp(sc) -> str:
    return sc.world.clock.now().strftime("%Y-%m-%dT%H:%M:%SZ")


# --- the stages -----------------------------------------------------------------------------


def _stage_sync(sc) -> None:
    sc.marks["sync"] = sc.cli("sync")


def _stage_night1(sc) -> None:
    _night(sc, "night1")


def _stage_intake1(sc) -> None:
    sc.marks["intake1"] = sc.standin.intake(sc.outgoing)


def _stage_decide(sc) -> None:
    sc.marks["state-before:decide"] = _state(sc)
    approve = sc.portrait_of("cf-p18")
    turned = sc.portrait_of("eh-1910")
    remade = sc.portrait_of("eo-1950")
    linked = sc.portrait_of("nb-p18")
    s, at = sc.standin, _stamp(sc)
    ids = {
        "approve": s.add_decision("approve", FILLMORE, approve, package=f"{approve}-v1",
                                  at=at)["id"],
        "set_main": s.add_decision("set_main", FILLMORE, approve, at=at)["id"],
        "turn_down": s.add_decision("turn_down", HOPKINS, turned, reason="not_this_teacher",
                                    at=at)["id"],
        "try_again": s.add_request("try_again", HOLMES, remade, note=H.NOTE, at=at)["id"],
        "try_link": s.add_request("try_link", BROOKS, linked, link=H.BAD_LINK, at=at)["id"],
    }
    sc.marks["ids"] = ids
    sc.marks["pids"] = {"approve": approve, "turned": turned, "remade": remade,
                        "linked": linked}
    sc.marks["state-after:decide"] = _state(sc)


def _stage_night2(sc) -> None:
    _night(sc, "night2", 35)


def _stage_intake2(sc) -> None:
    sc.marks["intake2"] = sc.standin.intake(sc.outgoing)


def _stage_repoll(sc) -> None:
    sc.marks["state-before:repoll"] = _state(sc)
    cursor = sc.db.execute(
        "SELECT value FROM app_settings WHERE key = 'outbox_cursor'").fetchone()[0]
    sc.standin.too_old.add(cursor)
    sc.marks["repoll"] = sc.cli("poll")
    sc.marks["state-after:repoll"] = _state(sc)


def _stage_night3(sc) -> None:
    _night(sc, "night3", 35)
    sc.marks["deliver3"] = sc.cli("deliver")
    sc.marks["intake3"] = sc.standin.intake(sc.outgoing)
    sc.marks["status"] = sc.cli("status")


STAGES = [
    ("sync", _stage_sync),
    ("night1", _stage_night1),
    ("intake1", _stage_intake1),
    ("decide", _stage_decide),
    ("night2", _stage_night2),
    ("intake2", _stage_intake2),
    ("repoll", _stage_repoll),
    ("night3", _stage_night3),
]


@pytest.fixture(scope="module")
def _holder(tmp_path_factory):
    keep = pytest.MonkeyPatch()
    holder = {"keep": keep, "sc": None, "done": [], "failed": None,
              "tmp": tmp_path_factory.mktemp("f26-story")}
    yield holder
    try:
        if holder["sc"] is not None:
            H.finish_scenario(holder["sc"])
    finally:
        keep.undo()
        H.f23().forget_fakes()


@pytest.fixture
def story(_holder, monkeypatch):
    """`story(stage)`: the shared scenario, run up to and including `stage`."""

    def upto(stage: str):
        if holder_failed := _holder["failed"]:
            pytest.fail(f"an earlier stage failed: {holder_failed}")
        if _holder["sc"] is None:
            _holder["sc"] = H.make_scenario(_holder["tmp"] / "world",
                                            _Split(_holder["keep"], monkeypatch),
                                            H.main_teachers(), refused=True)
        sc = _holder["sc"]
        sc.env_vars(monkeypatch)
        for name, fn in STAGES:
            if name in _holder["done"]:
                if name == stage:
                    break
                continue
            sc.stage = name
            try:
                fn(sc)
            except BaseException as e:
                _holder["failed"] = f"{name}: {type(e).__name__}: {e}"
                raise
            _holder["done"].append(name)
            if name == stage:
                break
        return sc

    return upto


# --- the checks -----------------------------------------------------------------------------


def test_f26_six_teachers_sync_and_run_nightly_publishes_portraits_for_those_with_candidates_each_record_complete_and_the_standin_takes_every_package(  # noqa: E501
    story,
):
    from portraits.delivery.contract import validate_package_folder

    sc = story("intake1")

    # AC-01: the six active rows sync; the excluded row doesn't
    code, answer = sc.marks["sync"]
    assert code == 0 and answer["ok"], answer
    assert set(answer["result"]["added"]) == SIX
    rows = sc.rows("SELECT teacher_id, on_list, ids_from FROM teachers")
    assert {r["teacher_id"] for r in rows} == SIX
    assert all(r["on_list"] == 1 and r["ids_from"] == "list" for r in rows)

    # night 1: the nightly's steps, in order, and a clean report
    code, answer = sc.marks["night1"]
    assert code == 0 and answer["ok"], answer
    assert _in_order(_steps(answer), ["sync", "poll", "queue", "run", "deliver", "backup"])
    report = answer["result"]["report"]
    assert report["stopped_by"] is None
    assert report["errors"] == []

    # portraits for the teachers with candidates, none for the others
    made = sc.portraits()
    counts = {t: sum(1 for p in made if p["teacher_id"] == t) for t in SIX}
    assert counts == {**dict.fromkeys(SIX, 0), **WITH_CANDIDATES}
    assert {p["status"] for p in made} == {"waiting"}

    # one package per portrait, each valid, each record complete (SRC-08), files matching
    packages = sc.packages()
    assert set(packages) == {f"{p['portrait_id']}-v1" for p in made}
    for name, manifest in packages.items():
        folder = sc.package_folder(name)
        assert validate_package_folder(folder) == [], name
        assert H.record_problems(manifest) == [], name
        pid = manifest["portrait"]["portrait_id"]
        assert manifest["teacher"]["teacher_id"] == pid.rsplit("-", 1)[0]
        assert manifest["teacher"]["ids_from"] == "list"
        assert manifest["supersedes"] is None and manifest["request_id"] is None
        assert manifest["portrait"]["replaces"] is None
        assert manifest["portrait"]["replaces_waiting"] is None
        for f in manifest["files"]:
            data = (folder / f["name"]).read_bytes()
            assert hashlib.sha256(data).hexdigest() == f["sha256"], (name, f["name"])
            assert len(data) == f["bytes"], (name, f["name"])
        record = sc.world.record(pid)
        assert record["source"] == manifest["source"], name

    # the stand-in takes every package, refusing none
    intake = sc.marks["intake1"]
    assert sorted(intake.taken) == sorted(packages)
    assert intake.refused == {} and intake.skipped == [] and intake.waiting == []
    assert sorted(q["portrait_id"] for q in intake.queue) == sorted(
        p["portrait_id"] for p in made)


def test_f26_the_standin_approves_one_turns_one_down_as_not_this_teacher_sets_a_main_and_sends_a_try_again_and_a_try_link(  # noqa: E501
    story,
):
    from portraits.delivery.contract import check_against_contract

    sc = story("decide")
    ids, pids = sc.marks["ids"], sc.marks["pids"]

    page = sc.standin.page(None, 100)
    assert check_against_contract("outbox", page) == []
    items = page["items"]
    assert [i["kind"] for i in items] == [
        "approve", "set_main", "turn_down", "try_again", "try_link"]
    assert [i["id"] for i in items] == [ids[k] for k in (
        "approve", "set_main", "turn_down", "try_again", "try_link")]
    by_kind = {i["kind"]: i for i in items}
    assert by_kind["approve"]["package"] == f"{pids['approve']}-v1"
    assert by_kind["turn_down"]["reason"] == "not_this_teacher"
    assert by_kind["try_again"]["note"] == H.NOTE
    assert by_kind["try_link"]["link"] == H.BAD_LINK

    # the library's own records
    assert sc.standin.status(pids["approve"]) == "approved"
    assert sc.standin.main[FILLMORE] == pids["approve"]
    assert sc.standin.status(pids["turned"]) == "turned_down"

    # the library never reaches the tool: nothing changed on the tool's side
    assert sc.marks["state-before:decide"] == sc.marks["state-after:decide"]


def test_f26_the_next_nightly_polls_applies_each_once_handles_the_requests_first_skips_the_full_teacher_never_retries_the_turned_down_photograph_and_the_standin_matches_answers_and_packages(  # noqa: E501
    story,
):
    from portraits.delivery.contract import check_against_contract

    sc = story("repoll")
    ids, pids = sc.marks["ids"], sc.marks["pids"]
    code, answer = sc.marks["night2"]
    assert code == 0 and answer["ok"], answer
    assert _in_order(_steps(answer), ["sync", "poll", "queue", "run", "deliver", "backup"])
    assert answer["result"]["report"]["errors"] == []

    # each item applied once
    decisions = sc.rows("SELECT decision_id, status FROM library_decisions")
    assert sorted(d["decision_id"] for d in decisions) == sorted(
        ids[k] for k in ("approve", "set_main", "turn_down"))
    assert sorted(r["request_id"] for r in sc.rows("SELECT request_id FROM requests")) == sorted(
        [ids["try_again"], ids["try_link"]])
    for kind in ("approve", "set_main", "turn_down"):
        events = sc.rows("SELECT * FROM portrait_events WHERE actor = 'library'"
                         " AND detail LIKE ?", (f"%{ids[kind]}%",))
        assert len(events) == 1, (kind, events)
    approved = sc.rows("SELECT * FROM portraits WHERE portrait_id = ?", (pids["approve"],))[0]
    assert approved["status"] == "approved" and approved["main"] == 1
    turned = sc.rows("SELECT * FROM portraits WHERE portrait_id = ?", (pids["turned"],))[0]
    assert turned["status"] == "turned_down" and not turned["main"]
    assert sc.world.is_photo_set_aside("eh-1910")

    # served again (a 410 on the stored cursor, then from the oldest): all duplicates
    code, again = sc.marks["repoll"]
    assert code == 0 and again["ok"], again
    assert again["result"]["duplicates"] == 5
    assert again["result"]["applied"] == 0 and again["result"]["conflicts"] == 0
    assert sc.marks["state-before:repoll"] == sc.marks["state-after:repoll"]

    # the request first, before any teacher; the teachers were due and worked
    night2 = [(kind, ref) for stage, kind, ref in sc.jobs if stage == "night2"]
    assert night2 and night2[0] == ("request", ids["try_again"]), night2
    assert ("teacher", FILLMORE) in night2 and ("teacher", HOPKINS) in night2

    # the try_link was refused when applied, so it never needed the run
    link = sc.rows("SELECT * FROM requests WHERE request_id = ?", (ids["try_link"],))[0]
    assert link["status"] == "refused" and link["refused_reason"] == "bad_link"
    assert ("request", ids["try_link"]) not in night2

    # the try_again: a remake of the same original, with the note, replacing the waiting one
    again_row = sc.rows("SELECT * FROM requests WHERE request_id = ?", (ids["try_again"],))[0]
    assert again_row["status"] == "done"
    new = again_row["result_portrait_id"]
    old = sc.rows("SELECT * FROM portraits WHERE portrait_id = ?", (pids["remade"],))[0]
    assert old["status"] == "replaced" and old["replaced_by"] == new
    new_row = sc.rows("SELECT * FROM portraits WHERE portrait_id = ?", (new,))[0]
    assert new_row["status"] == "waiting" and new_row["request_id"] == ids["try_again"]
    assert sc.world.key_of_portrait(new) == "eo-1950"
    assert any(H.NOTE in n for n in sc.models.notes)
    assert any(getattr(r, "note", None) == H.NOTE for r in sc.world.requests("draft_check"))

    # the full teacher: nothing drafted, nothing new; the turned-down photograph never again
    events = sc.events_after("night2")
    assert [e for e in events
            if e[0] in ("download", "draft_check") and str(e[1]).startswith("cf-")] == []
    assert [e for e in events
            if e[0] in ("precheck", "download", "draft_check") and e[1] == "eh-1910"] == []
    before = sc.marks["portraits-before:night2"]
    assert [p["portrait_id"] for p in sc.portraits(FILLMORE)] == [
        p["portrait_id"] for p in before if p["teacher_id"] == FILLMORE]
    assert [p["portrait_id"] for p in sc.portraits(HOPKINS)] == [
        p["portrait_id"] for p in before if p["teacher_id"] == HOPKINS]

    # the night's packages: only the remake's, carrying replaces_waiting and the request_id
    packages = sc.packages()
    made = sorted(set(packages) - set(sc.marks["packages-before:night2"]))
    assert made == [f"{new}-v1"]
    remake = packages[f"{new}-v1"]["portrait"]
    assert remake["replaces_waiting"] == pids["remade"] and remake["replaces"] is None
    assert packages[f"{new}-v1"]["request_id"] == ids["try_again"]
    assert remake["attempt"] > packages[f"{pids['remade']}-v1"]["portrait"]["attempt"]

    # the answers: one per settled request, none for the applied decisions
    answers = sc.answers()
    assert sorted(answers) == sorted([ids["try_again"], ids["try_link"]])
    for doc in answers.values():
        assert check_against_contract("answer", doc) == []
    assert answers[ids["try_again"]]["outcome"] == "done"
    assert answers[ids["try_again"]]["result_portrait_id"] == new
    assert answers[ids["try_link"]]["outcome"] == "refused"
    assert answers[ids["try_link"]]["refused_reason"] == "bad_link"

    # seam (F-58/F-45): an answered entry only once its item is settled
    checks = [c for c in sc.request_checks if c["request_id"] == ids["try_again"]]
    assert checks and checks[0]["status"] not in SETTLED and checks[0]["answered"] == 0
    for kind, item_id in ids.items():
        n = sc.db.execute("SELECT COUNT(*) FROM changes WHERE kind = 'answered' AND item_id = ?",
                          (item_id,)).fetchone()[0]
        assert n == (1 if kind in ("try_again", "try_link") else 0), kind

    # seam (F-05 ruling): no package carries a request_id the library never sent
    sent = {i["id"]: i for i in sc.standin.page(None, 500)["items"]}
    for name, manifest in packages.items():
        rid = manifest["request_id"]
        if rid is not None:
            assert rid in sent and sent[rid]["kind"] in ("try_again", "another_original",
                                                         "try_link"), name
            assert sent[rid]["teacher_id"] == manifest["teacher"]["teacher_id"], name

    # the stand-in matches them to its items
    intake = sc.marks["intake2"]
    assert intake.taken == [f"{new}-v1"]
    assert intake.refused == {} and intake.waiting == []
    assert sorted(intake.answers) == sorted([ids["try_again"], ids["try_link"]])
    assert sc.standin.closed_by[ids["try_again"]] == f"{new}-v1"
    assert sc.standin.status(pids["remade"]) == "replaced"
    assert sc.standin.status(new) == "waiting"


def test_f26_the_rights_log_has_one_row_per_original_considered_and_a_second_run_adds_no_duplicates_and_no_packages(  # noqa: E501
    story,
):
    from portraits.sources.rights_log import candidate_id_for, export_rights_csv

    sc = story("night3")

    expected = {candidate_id_for(c.spec.source, c.source_id) for c in sc.world.copies.values()}
    expected.add(candidate_id_for("loc", H.REFUSED_ID))
    after_night1 = sc.marks["candidates-before:night2"]
    assert sorted(after_night1) == sorted(expected)
    rows = sc.candidates()
    assert len({(r["source"], r["source_id"]) for r in rows}) == len(rows)
    refused = [r for r in rows if r["source_id"] == H.REFUSED_ID]
    assert len(refused) == 1 and refused[0]["verdict"] == "refused"
    assert refused[0]["teacher_id"] == CRAMER
    for r in rows:
        if r["verdict"] in ("tier1", "tier2"):
            assert r["licence"] and r["credit"] and r["item_url"], r["candidate_id"]
    exported = list(csv.DictReader(io.StringIO(export_rights_csv(sc.db))))
    assert len(exported) == len(rows)

    # nights 2 and 3 found the same originals again: no new row
    assert sorted(r["candidate_id"] for r in rows) == sorted(expected)
    assert sc.marks["candidates-before:night3"] == [r["candidate_id"] for r in rows]

    # night 3 (nothing new from the library): no package, no answer, no portrait
    code, answer = sc.marks["night3"]
    assert code == 0 and answer["ok"], answer
    assert answer["result"]["report"]["errors"] == []
    assert sorted(sc.packages()) == sc.marks["packages-before:night3"]
    assert sorted(sc.answers()) == sc.marks["answers-before:night3"]
    assert [p["portrait_id"] for p in sc.portraits()] == [
        p["portrait_id"] for p in sc.marks["portraits-before:night3"]]
    code, delivered = sc.marks["deliver3"]
    assert code == 0 and delivered["ok"], delivered
    assert delivered["result"]["made"] == [] and delivered["result"]["answers"] == []
    intake = sc.marks["intake3"]
    assert intake.taken == [] and intake.answers == [] and intake.refused == {}


def test_f26_every_network_request_went_to_a_replayed_source_githubs_replay_or_the_standin_on_loopback(  # noqa: E501
    story,
):
    from urllib.parse import urlsplit

    sc = story("night3")
    W = H.f23()

    replayed = [c for c in sc.http.calls if c["route"] == "replay"]
    assert {urlsplit(c["url"]).hostname for c in replayed} == set(H.REPLAY_HOSTS)
    github = [c for c in replayed if c["url"] == H.GITHUB_URL]
    assert len(github) >= 4  # the sync and three nightlies
    assert all(H.github_token() in c["headers"].get("authorization", "") for c in github)
    live_hosts = {urlsplit(c["url"]).hostname for c in sc.http.calls if c["route"] == "live"}
    assert live_hosts <= {H.LIBRARY_HOST, "127.0.0.1", *H.SOURCE_HOSTS}, live_hosts

    standin = [s for s in sc.transport.seen if s["route"] == "standin"]
    assert len(standin) >= 3
    for s in standin:
        assert urlsplit(s["url"]).path == H.OUTBOX_PATH, s["url"]
        assert s["headers"].get("authorization") == f"Bearer {H.portraits_key()}"
    for s in sc.transport.seen:
        if s["route"] == "world":
            assert s["url"] in sc.world.server.files or s["url"].startswith(W.COMFY), s["url"]
            assert not any(v in json.dumps(s["headers"]) for v in H.secrets().values())
    assert sc.world.server.unmatched == []

    # every socket this process opened went to the stand-in on loopback
    port = urlsplit(sc.standin.url).port
    assert sc.connections
    for address in sc.connections:
        assert tuple(address[:2]) == ("127.0.0.1", port), address


def test_f26_a_scan_of_every_file_package_log_line_and_json_output_the_run_produced_finds_none_of_the_fake_secrets(  # noqa: E501
    story,
):
    sc = story("night3")

    # the secrets were used where they belong
    code, status = sc.marks["status"]
    assert code == 0 and status["ok"], status
    assert sc.marks["sync"][0] == 0
    assert any(s["route"] == "standin" for s in sc.transport.seen)
    commands = {o["argv"][0] for o in sc.outputs}
    assert {"sync", "run", "poll", "deliver", "status"} <= commands
    # both logs are scanned: the stdlib `portraits` logger's lines and the world's SilentLog
    # records (ruling 2026-12-12); at least one line between them
    records = getattr(sc.ctx.log, "records", [])
    assert sc.log.lines or records, "no log line was kept"

    found = H.scan_texts(sc)
    assert any(k.startswith("file:archive/Outgoing/") for k in found)
    assert any(k.startswith("file:standin-intake/") for k in found)
    leaks = [(where, name) for where, data in found.items()
             for name, value in H.secrets().items() if value.encode("utf-8") in data]
    assert leaks == []


def test_f26_a_cap_reached_stops_the_night_cleanly_and_the_next_night_finishes(
    tmp_path, monkeypatch
):
    from portraits.models.ledger import CapReached

    cap = CapReached("month", "F-26 fixture: the month's cloud cap is reached")
    sc = H.make_scenario(tmp_path / "world", monkeypatch, H.cap_teachers(cap))
    try:
        assert sc.cli("sync")[0] == 0
        sc.stage = "night-a"
        code, answer = sc.cli("run", "--nightly")
        assert code == 0 and answer["ok"], answer
        assert answer["result"]["report"]["stopped_by"] == "month"
        assert _in_order(_steps(answer), ["run", "deliver", "backup"])
        first = sc.portrait_of("nb-p18")
        assert [p["portrait_id"] for p in sc.portraits(BROOKS)] == [first]
        assert not sc.world.is_photo_set_aside("nb-1930")
        assert sorted(sc.packages()) == [f"{first}-v1"]
        intake = sc.standin.intake(sc.outgoing)
        assert intake.taken == [f"{first}-v1"] and intake.refused == {}
        assert sc.answers() == {}

        sc.world.clock.advance(DAY)
        sc.stage = "night-b"
        code, answer = sc.cli("run", "--nightly")
        assert code == 0 and answer["ok"], answer
        assert answer["result"]["report"]["stopped_by"] is None
        second = sc.portrait_of("nb-1930")
        assert sorted(p["portrait_id"] for p in sc.portraits(BROOKS)) == sorted([first, second])
        assert not sc.world.is_photo_set_aside("nb-1930")
        assert sorted(sc.packages()) == sorted([f"{first}-v1", f"{second}-v1"])
        intake = sc.standin.intake(sc.outgoing)
        assert intake.taken == [f"{second}-v1"] and intake.refused == {}
    finally:
        H.finish_scenario(sc)
