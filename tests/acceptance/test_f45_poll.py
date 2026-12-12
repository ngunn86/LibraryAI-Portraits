"""F-45 acceptance, part 2: polling the library's outbox (OUT-16, IN-08).

What it covers, one test per card check (decisions are in `test_f45_decisions.py`, requests in
`test_f45_requests.py`):
- the poll sends the portraits key (`LIBRARY_PORTRAITS_KEY` from the secrets) as a bearer token
  to the library's host only, pages with `after`, `limit` and `next_cursor` until `more` is false,
  and validates every item against the outbox contract (a fake outbox on loopback);
- an item served again (its id already applied) changes nothing and is counted as a duplicate;
- a 410 (`cursor_too_old`) makes the poll ask again without `after`, and the items already
  applied are skipped by their ids; a 401 or 403 stops the poll, naming the error code, and keeps
  the cursor;
- the cursor moves only with the items it covers: a stop mid-page, then a new poll, applies each
  item exactly once;
- an invalid item (a turn-down without a reason) is recorded as invalid with the failing field,
  and the poll goes on past it;
- with the library not answering, the poll reports it, keeps its cursor, and the night's run goes
  on (F-25's `portraits run`, whose every run polls first: its report's `outbox_applied` names
  the items the poll applied, and its `errors` the poll's failure);
- the key never appears in a log line, report, the database or `--json` output (a fake key is
  scanned for).

Shapes fixed here (with those in `test_f45_decisions.py`; where the card is silent, the plainest
form):

`src/portraits/delivery/outbox.py`
- `poll_outbox(ctx) -> PollReport`: `GET <library.api_base>/api/v2/portraits/outbox` through
  `ctx.http` (F-06's client), with the header `Authorization: Bearer <key>`, the key from
  `ctx.env.get("LIBRARY_PORTRAITS_KEY")`, and the query `limit=<library.poll_page_size>` and
  `after=<cursor>`. With no cursor stored, `after` is left out or empty. The cursor is
  `app_settings` key `outbox_cursor`; after each page whose items are all settled it holds that
  page's `next_cursor`. Each item is settled as `apply_item` does it. It returns a report and
  never raises for an answer the library gives or a library that can't be reached.
- `PollReport`: a dataclass; `dataclasses.asdict(report)` is the `poll` command's JSON `result`.
  Fields: `applied` (int: items newly settled, decisions applied and requests taken), `duplicates`
  (int), `conflicts` (int), `invalid` (a list of dicts, each with `item_id` and `field`, a string
  naming the failing field), `cursor` (the stored cursor after the poll, `""` or None when none),
  and `error` (None, or a string naming what stopped the poll: the error's `kind` from the
  library's answer, such as `key_off` or `out_of_scope`, or a word for a library that can't be
  reached).
- With no `LIBRARY_PORTRAITS_KEY` in the secrets, the poll sends nothing and reports an `error`
  naming the missing key (not tested here; F-25's locked tests run with no key).
- An invalid item is stored under its id (in `library_decisions` for a decision's kind), with
  the failing field recorded in its row (for example in `payload`), is not applied, and gets a
  `conflict` answer (OUT-16), as F-58's `write_answer` reads it (F-58's locked
  `test_f58_answers.py`: a decision's answer is its `library_decisions` row, `status`
  `conflict`); the poll goes on.

`src/portraits/cli/commands/poll.py`: F-01's `COMMAND` named `poll`, run here as
`main(["poll", "--json"], ctx_factory=lambda: ctx)`; on success it exits 0 with
`{"ok": true, "command": "poll", "result": dataclasses.asdict(PollReport)}`.

The fake outbox is a real HTTP server on 127.0.0.1 (port 0, the port it kept); F-06's client
reaches it through a transport that carries requests for the library's host
(`https://library.f45.test`, set as `library.api_base`) to that port, and answers any other host
from fixtures (`tests/fixtures/f45/f45_helpers.py`).
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import logging
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f45" / "f45_helpers.py"


def _load_helpers():
    if "f45_helpers" in sys.modules:
        return sys.modules["f45_helpers"]
    spec = importlib.util.spec_from_file_location("f45_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["f45_helpers"] = module
    spec.loader.exec_module(module)
    return module


H = _load_helpers()
TID = H.TID

pytestmark = pytest.mark.loopback


@pytest.fixture()
def world(tmp_path):
    w = H.make_world(tmp_path)
    yield w
    w.close()


def poll(ctx):
    from portraits.delivery.outbox import poll_outbox

    return poll_outbox(ctx)


def no_after(query: dict) -> bool:
    return query.get("after", "") == ""


def test_f45_the_poll_sends_the_key_to_the_library_only_and_pages_to_the_end(tmp_path):
    w = H.make_world(tmp_path, page_size=2)
    try:
        ctx = w.ctx
        p1, p2, p3 = H.publish(ctx), H.publish(ctx), H.publish(ctx)
        w.outbox.add(
            H.approve_item(1, p1), H.approve_item(2, p2), H.approve_item(3, p3),
            H.item(4, "set_main", TID, p1),
            H.item(5, "correct", TID, p2, field="best_known", value=False),
        )

        report = poll(ctx)

        asked = w.outbox.outbox_requests()
        assert len(asked) == 3, "pages of 2, 2 and 1, then more is false"
        assert all(r["headers"].get("authorization") == f"Bearer {w.key}" for r in asked)
        assert all(r["query"].get("limit") == "2" for r in asked)
        assert no_after(asked[0]["query"])
        assert asked[1]["query"]["after"] == "000002"
        assert asked[2]["query"]["after"] == "000004"
        assert report.error is None
        assert report.applied == 5
        assert report.duplicates == 0 and report.conflicts == 0 and report.invalid == []
        assert H.stored_cursor(ctx.db) == "000005" == report.cursor
        assert [H.status(ctx.db, p) for p in (p1, p2, p3)] == ["approved"] * 3
        assert H.mains(ctx.db) == [p1]
        assert json.loads(H.portrait(ctx.db, p2)["best_known"])["value"] is False

        # the key goes to the library's host only: a source's request made with the same client
        # afterwards carries no Authorization header
        w.transport.serve("https://commons.wikimedia.org/w/api.php?f45=1", {"ok": True})
        ctx.http.get("https://commons.wikimedia.org/w/api.php?f45=1")
        assert w.transport.other_requests(), "the source's request went through the transport"
        for url, headers in w.transport.other_requests():
            assert "authorization" not in headers, url
            assert w.key not in json.dumps(headers), url
        assert len(w.transport.library_requests()) == 3
    finally:
        w.close()


def test_f45_an_item_served_again_changes_nothing_and_counts_as_a_duplicate(world):
    ctx = world.ctx
    pid = H.publish(ctx)
    world.outbox.add(H.approve_item(1, pid))
    assert poll(ctx).applied == 1
    before, files = H.state(ctx.db), H.store_files(ctx)

    world.outbox.ignore_after = True  # the library serves the same item again
    report = poll(ctx)

    assert report.duplicates == 1
    assert report.applied == 0 and report.conflicts == 0
    assert H.state(ctx.db) == before
    assert H.store_files(ctx) == files
    assert H.stored_cursor(ctx.db) == "000001"


def test_f45_a_410_asks_again_from_the_start_and_skips_the_applied_ids(world):
    ctx = world.ctx
    p = [H.publish(ctx) for _ in range(4)]
    world.outbox.add(H.approve_item(1, p[0]), H.approve_item(2, p[1]))
    assert poll(ctx).applied == 2
    assert H.stored_cursor(ctx.db) == "000002"
    events = {pid: len(H.library_events(ctx.db, pid)) for pid in p}

    world.outbox.add(H.approve_item(3, p[2]), H.approve_item(4, p[3]))
    world.outbox.too_old.add("000002")
    report = poll(ctx)

    asked = world.outbox.outbox_requests()[1:]
    assert asked[0]["query"].get("after") == "000002"
    assert no_after(asked[1]["query"]), "after the 410 the poll asks from the oldest item"
    assert report.error is None
    assert report.duplicates == 2
    assert report.applied == 2
    assert [H.status(ctx.db, pid) for pid in p] == ["approved"] * 4
    assert len(H.library_events(ctx.db, p[0])) == events[p[0]], "applied once"
    assert len(H.library_events(ctx.db, p[1])) == events[p[1]], "applied once"
    assert H.stored_cursor(ctx.db) == "000004"


@pytest.mark.parametrize(("status", "kind"), [(401, "key_off"), (403, "out_of_scope")])
def test_f45_a_401_or_403_stops_the_poll_naming_the_code_and_keeps_the_cursor(world, status,
                                                                                 kind):
    ctx = world.ctx
    p1, p2 = H.publish(ctx), H.publish(ctx)
    world.outbox.add(H.approve_item(1, p1))
    poll(ctx)
    assert H.stored_cursor(ctx.db) == "000001"
    world.outbox.add(H.approve_item(2, p2))
    world.outbox.answer_with = (status, kind)
    before = H.state(ctx.db)
    asked = len(world.outbox.outbox_requests())

    report = poll(ctx)

    assert report.error is not None and kind in report.error
    assert len(world.outbox.outbox_requests()) == asked + 1, "the poll stops at the error"
    assert H.stored_cursor(ctx.db) == "000001"
    assert H.status(ctx.db, p2) == "waiting"
    assert H.state(ctx.db) == before


def test_f45_a_stop_mid_page_then_a_new_poll_applies_each_item_exactly_once(tmp_path):
    from portraits.db.store import open_test_db

    f24 = H.f24()
    path = tmp_path / "f45-stop.db"
    conn = open_test_db(path)
    w = H.make_world(tmp_path, db=conn)
    try:
        ctx = w.ctx
        p = [H.publish(ctx) for _ in range(3)]
        w.outbox.add(*(H.approve_item(i + 1, pid) for i, pid in enumerate(p)))

        # the process stops while the second item is being applied (its history row is the
        # moment), so its transaction never commits
        ctx.db = f24.StopAt(conn, "portrait_events", p[1])
        with pytest.raises(f24.Stopped):
            poll(ctx)
        assert ctx.db.fired
        conn.close()

        conn = open_test_db(path)  # the next process
        ctx.db = conn
        after_stop = H.stored_cursor(conn)
        assert after_stop in (None, "", "000001"), "the cursor never passes an unapplied item"
        assert H.status(conn, p[1]) == "waiting" and H.status(conn, p[2]) == "waiting"

        report = poll(ctx)

        assert report.error is None
        assert [H.status(conn, pid) for pid in p] == ["approved"] * 3
        for pid in p:
            assert [e["event"] for e in H.library_events(conn, pid)] == ["approve"], pid
        # item 1 is served again only when the cursor stayed before it; then it's a duplicate
        assert report.duplicates == (0 if after_stop == "000001" else 1)
        assert H.stored_cursor(conn) == "000003"
    finally:
        conn.close()
        w.close()


def test_f45_an_invalid_item_is_recorded_with_its_field_and_the_poll_goes_on(world):
    ctx = world.ctx
    p1, p2, p3 = H.publish(ctx), H.publish(ctx), H.publish(ctx)
    bad = H.item(2, "turn_down", TID, p2)  # a turn-down without its reason
    world.outbox.add(H.approve_item(1, p1), bad, H.approve_item(3, p3))

    report = poll(ctx)

    assert H.status(ctx.db, p1) == "approved" and H.status(ctx.db, p3) == "approved"
    assert H.status(ctx.db, p2) == "waiting", "an invalid item is not applied"
    assert H.library_events(ctx.db, p2) == []
    assert len(report.invalid) == 1
    entry = report.invalid[0]
    assert entry["item_id"] == bad["id"]
    assert "reason" in entry["field"]
    row = ctx.db.execute("SELECT * FROM library_decisions WHERE decision_id = ?",
                         (bad["id"],)).fetchone()
    assert row is not None, "the invalid item is stored under its id"
    # the item itself has no `reason`, so the word in its row is the recorded failing field
    assert "reason" in " ".join(str(v) for v in tuple(row)), dict(row)
    assert bad["id"] in H.answered(ctx.db), "an invalid item gets a conflict answer (OUT-16)"
    assert H.answer_file(ctx, bad["id"])["outcome"] == "conflict"
    assert H.stored_cursor(ctx.db) == "000003"


def test_f45_with_the_library_not_answering_the_poll_reports_it_and_keeps_its_cursor(world):
    ctx = world.ctx
    pid = H.publish(ctx)
    world.outbox.add(H.approve_item(1, pid))
    poll(ctx)
    world.outbox.add(H.approve_item(2, H.publish(ctx)))
    world.outbox.stop()  # the library can't be reached
    before = H.state(ctx.db)

    report = poll(ctx)

    assert report.error
    assert H.stored_cursor(ctx.db) == "000001"
    assert H.state(ctx.db) == before


@pytest.mark.parametrize("library", ["answering", "not_answering"])
def test_f45_every_run_polls_first_and_goes_on_when_the_library_isnt_answering(tmp_path,
                                                                              capsys, library):
    from portraits.cli.__main__ import main

    w = H.make_world(tmp_path, overrides=H.run_overrides(tmp_path))
    try:
        ctx = w.ctx
        p1, p2 = H.publish(ctx), H.publish(ctx)
        w.outbox.add(H.approve_item(1, p1))
        poll(ctx)
        w.outbox.add(H.approve_item(2, p2))
        if library == "not_answering":
            w.outbox.stop()
        capsys.readouterr()

        code = main(["run", "--json"], ctx_factory=lambda: ctx)  # F-25's run, queue empty

        answer = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
        assert code == 0 and answer["ok"] is True, answer
        report = answer["result"]
        assert report["stopped_by"] is None, "the run went on to its end"
        if library == "answering":
            assert H.status(ctx.db, p2) == "approved", "the run polled at its start"
            assert H.item_id(2) in json.dumps(report["outbox_applied"])
            assert H.stored_cursor(ctx.db) == "000002"
        else:
            assert report["errors"], "the run report says the poll failed"
            assert H.status(ctx.db, p2) == "waiting"
            assert H.stored_cursor(ctx.db) == "000001", "the cursor is kept"
        assert w.key not in json.dumps(answer)
    finally:
        w.close()


def _scan(text: str, key: str, where: str) -> None:
    assert key not in text, f"the key appears in {where}"


@pytest.mark.parametrize("case", ["ok", "key_refused", "unreachable"])
def test_f45_the_key_never_appears_in_a_log_report_database_or_json_output(
        world, case, capsys, caplog):
    from portraits.cli.__main__ import main

    ctx = world.ctx
    pid = H.publish(ctx)
    world.outbox.add(H.approve_item(1, pid),
                     H.item(2, "turn_down", TID, pid))  # one invalid item too
    if case == "key_refused":
        world.outbox.key = "-".join(["another", "library", "key", "51d0"])
    elif case == "unreachable":
        world.outbox.stop()
    caplog.set_level(logging.DEBUG)

    code = main(["poll", "--json"], ctx_factory=lambda: ctx)
    report = poll(ctx)

    out, err = capsys.readouterr()
    _scan(out, world.key, "stdout")
    _scan(err, world.key, "stderr")
    _scan(caplog.text, world.key, "the log")
    _scan(json.dumps(ctx.log.records), world.key, "ctx.log")
    _scan(json.dumps(dataclasses.asdict(report), default=str), world.key, "the report")
    _scan(repr(report), world.key, "the report's repr")
    _scan("\n".join(ctx.db.iterdump()), world.key, "the database")
    answer = json.loads(out.strip().splitlines()[-1])
    assert answer["command"] == "poll"
    if case == "ok":
        assert code == 0 and answer["ok"] is True
        result = answer["result"]
        for field in ("applied", "duplicates", "conflicts", "invalid", "cursor", "error"):
            assert field in result, field
        assert result["applied"] == 1 and len(result["invalid"]) == 1
        assert H.status(ctx.db, pid) == "approved"
    if case == "key_refused":
        assert world.outbox.outbox_requests(), "the poll did ask"
