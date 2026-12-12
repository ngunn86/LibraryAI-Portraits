"""F-24 acceptance, part 3: portrait ids and the kept history (OUT-11, OUT-12).

What it covers, one test per card check:
- portrait ids count up per teacher and are never reused after a turn-down (nor after a failed
  record);
- `write_record_json` rewrites `record.json` from the database; a turned-down portrait's files
  remain, and nothing in the store is ever deleted.

The shapes are fixed in `test_f24_publish.py`'s docstring. A turn-down is set here straight in
the database (`portraits.status = 'turned_down'`), as F-45 will when it applies the library's
decision; F-24 only has to keep the files and rewrite `record.json` when asked.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f24" / "f24_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f24_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()
TID, OTHER = H.TID, H.OTHER_TID
SOURCE = Path(__file__).resolve().parents[2] / "src" / "portraits" / "pipeline" / "portrait.py"


def _publish(ctx, draft):
    from portraits.pipeline.portrait import publish_portrait

    return publish_portrait(ctx, draft)


def _turn_down(db, pid):
    with db:
        db.execute("UPDATE portraits SET status = 'turned_down' WHERE portrait_id = ?", (pid,))


def test_f24_portrait_ids_count_up_per_teacher_and_are_never_reused_after_a_turn_down(tmp_path):
    from portraits.pipeline.portrait import RecordRefused, next_portrait_id

    ctx = H.make_ctx(tmp_path)
    a1 = H.add_candidate(ctx.db, TID, source_id="1001")
    a2 = H.add_candidate(ctx.db, TID, source_id="1002")
    b1 = H.add_candidate(ctx.db, OTHER, source_id="2001")
    broken = H.add_candidate(ctx.db, TID, source_id="1003", blank="licence")
    a3 = H.add_candidate(ctx.db, TID, source_id="1004")

    assert _publish(ctx, H.make_draft(TID, a1)).portrait_id == f"{TID}-1"
    assert _publish(ctx, H.make_draft(TID, a2)).portrait_id == f"{TID}-2"
    assert _publish(ctx, H.make_draft(OTHER, b1)).portrait_id == f"{OTHER}-1"  # per teacher

    second = H.files_on_disk(ctx)
    _turn_down(ctx.db, f"{TID}-2")  # the newest is turned down: its number stays taken
    with pytest.raises(RecordRefused) as caught:
        _publish(ctx, H.make_draft(TID, broken))
    assert caught.value.portrait_id == f"{TID}-3"  # a failed record takes a number too
    assert _publish(ctx, H.make_draft(TID, a3)).portrait_id == f"{TID}-4"
    assert next_portrait_id(ctx.db, TID) == f"{TID}-5"
    assert next_portrait_id(ctx.db, OTHER) == f"{OTHER}-2"

    ids = [r[0] for r in ctx.db.execute("SELECT portrait_id FROM portraits")]
    assert len(ids) == len(set(ids))
    assert set(ids) >= {f"{TID}-1", f"{TID}-2", f"{TID}-3", f"{TID}-4", f"{OTHER}-1"}
    # the turned-down portrait's files are untouched by the later ones
    after = H.files_on_disk(ctx)
    for path, digest in second.items():
        if not path.endswith("record.json"):
            assert after[path] == digest, path


def test_f24_write_record_json_rewrites_record_json_from_the_database(tmp_path):
    from portraits.pipeline.portrait import portrait_record, write_record_json

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID)
    pid = _publish(ctx, H.make_draft(TID, cid)).portrait_id
    rel = f"portraits/{TID}/{pid}/record.json"
    assert json.loads(ctx.store.get(rel))["status"] == "waiting"
    before = H.files_on_disk(ctx)

    _turn_down(ctx.db, pid)
    write_record_json(ctx, pid)

    record = json.loads(ctx.store.get(rel))
    assert record == portrait_record(ctx.db, pid)
    assert record["status"] == "turned_down"
    # the turned-down portrait's files remain, unchanged
    after = H.files_on_disk(ctx)
    for path, digest in before.items():
        assert path in after, path
        if not path.endswith("record.json"):
            assert after[path] == digest, path
    for f in record["files"]:
        assert ctx.store.exists(f"portraits/{TID}/{pid}/{f['name']}")

    # a later portrait of the same teacher adds files and deletes none
    cid2 = H.add_candidate(ctx.db, TID, source_id="1009")
    _publish(ctx, H.make_draft(TID, cid2))
    later = H.files_on_disk(ctx)
    assert set(after) <= set(later)
    assert all(later[p] == d for p, d in after.items())


def test_f24_nothing_in_the_store_is_ever_deleted_by_the_portrait_module():
    text = SOURCE.read_text(encoding="utf-8")
    for word in ("unlink", "os.remove", "rmtree", "rmdir", "removedirs", ".delete("):
        assert not re.search(re.escape(word), text), word
