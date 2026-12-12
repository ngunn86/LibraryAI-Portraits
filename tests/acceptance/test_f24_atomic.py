"""F-24 acceptance, part 2: a portrait appears only when complete (OUT-03).

What it covers, one test per card check:
- files are written under temporary names and renamed into place; stopping after the files but
  before the database commit leaves no visible portrait and no `changes` entry;
- one transaction writes the record, its history event and one `changes` entry of kind
  `published`.

The shapes are fixed in `test_f24_publish.py`'s docstring. Here also:
- "renamed into place": each file's final path is the target of an `os.replace` (or `os.rename`)
  from another name in the same folder (F-37's `put` does this; the tests record the calls).
- "a stop": the process dying part-way, simulated by wrapping `ctx.db` (`StopAt` in
  `tests/fixtures/f24/f24_helpers.py`) so that an INSERT into a named table raises a
  `BaseException` (no `except Exception` catches it), after which the test rolls the connection
  back, as a dead process's open transaction is lost. `ctx.db` is used only through the
  connection's own methods (`execute`, `executemany`, `cursor`, `commit`, `with db:` ...).
- "no visible portrait": no portraits row of the teacher in any status but `making` or `failed`,
  no `files` row, no `published` history event, no `record.json`, and no `changes` entry. A
  later publish of the same draft then succeeds (the stopped id's files are never overwritten:
  the store writes them once).
"""

from __future__ import annotations

import dataclasses
import importlib.util
import os
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f24" / "f24_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f24_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()
TID = H.TID


def _publish(ctx, draft):
    from portraits.pipeline.portrait import publish_portrait

    return publish_portrait(ctx, draft)


def _assert_nothing_visible(ctx, real):
    assert H.count(real, "SELECT count(*) FROM changes") == 0
    assert H.count(
        real, "SELECT count(*) FROM portraits WHERE teacher_id = ? "
        "AND status NOT IN ('making', 'failed')", TID) == 0
    assert H.count(real, "SELECT count(*) FROM files") == 0
    assert H.count(real, "SELECT count(*) FROM portrait_events WHERE event = 'published'") == 0
    root = Path(ctx.store.root)
    assert not list(root.rglob("record.json"))
    assert not [p for p in root.rglob("*") if p.name.endswith(".tmp")]


def _publish_again_succeeds(ctx, real, draft):
    ok = _publish(dataclasses.replace(ctx, db=real), draft)
    assert ok.status == "waiting"
    rec = ok.record
    for f in rec["files"]:
        assert ctx.store.exists(f"portraits/{TID}/{ok.portrait_id}/{f['name']}")
    assert ctx.store.exists(f"portraits/{TID}/{ok.portrait_id}/record.json")
    rows = real.execute("SELECT kind, portrait_id FROM changes").fetchall()
    assert [(r["kind"], r["portrait_id"]) for r in rows] == [("published", ok.portrait_id)]


def test_f24_files_are_written_under_temporary_names_and_renamed_into_place(
        tmp_path, monkeypatch):
    ctx = H.make_ctx(tmp_path)
    real = ctx.db
    cid = H.add_candidate(real, TID)
    draft = H.make_draft(TID, cid)
    moves: list[tuple[str, str]] = []
    real_replace, real_rename = os.replace, os.rename

    def replace(src, dst, *a, **kw):
        moves.append((os.fspath(src), os.fspath(dst)))
        return real_replace(src, dst, *a, **kw)

    def rename(src, dst, *a, **kw):
        moves.append((os.fspath(src), os.fspath(dst)))
        return real_rename(src, dst, *a, **kw)

    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(os, "rename", rename)
    stop = H.StopAt(real, "changes")

    with pytest.raises(H.Stopped):
        _publish(dataclasses.replace(ctx, db=stop), draft)
    real.rollback()  # the process died: its open transaction is lost
    monkeypatch.undo()

    assert stop.fired
    # the files were written, each renamed into place from a temporary name in its folder
    written = [Path(dst) for _src, dst in moves]
    names = {p.name for p in written if p.parent.parent.name == TID}
    assert {"original.jpg", "original-view.png", "white-1000.png", "white-500.png",
            "bw-1000.png", "bw-500.png", "enhanced.png", "mask.png"} <= names
    for src, dst in moves:
        assert Path(src).parent == Path(dst).parent and Path(src).name != Path(dst).name
        assert Path(dst).is_file() and not Path(src).exists()
    # ... but no visible portrait and no `changes` entry
    _assert_nothing_visible(ctx, real)
    _publish_again_succeeds(ctx, real, draft)


@pytest.mark.parametrize(
    "table, param", [("portrait_events", "published"), ("changes", None), ("files", None)]
)
def test_f24_one_transaction_writes_the_record_its_history_event_and_one_changes_entry(
        tmp_path, table, param):
    ctx = H.make_ctx(tmp_path)
    real = ctx.db
    cid = H.add_candidate(real, TID)
    draft = H.make_draft(TID, cid)

    # a stop at any one of the transaction's writes leaves none of the others
    stop = H.StopAt(real, table, param)
    with pytest.raises(H.Stopped):
        _publish(dataclasses.replace(ctx, db=stop), draft)
    real.rollback()
    assert stop.fired
    _assert_nothing_visible(ctx, real)

    # and when nothing stops it, all of them are there, with one `changes` entry
    ok = _publish(dataclasses.replace(ctx, db=real), draft)
    pid = ok.portrait_id
    row = real.execute("SELECT status FROM portraits WHERE portrait_id = ?", (pid,)).fetchone()
    assert row["status"] == "waiting"
    assert H.count(real, "SELECT count(*) FROM files WHERE portrait_id = ?", pid) == len(
        ok.record["files"]) == 8
    assert H.count(real, "SELECT count(*) FROM portrait_events WHERE portrait_id = ? "
                   "AND event = 'published'", pid) == 1
    rows = real.execute("SELECT kind, teacher_id, portrait_id FROM changes").fetchall()
    assert [tuple(r) for r in rows] == [("published", TID, pid)]
