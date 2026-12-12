"""F-58 acceptance, part 2: a package is finished only by its manifest, and only a valid one
(OUT-15).

What it covers, one test per card check:
- the manifest is written last, under a temporary name renamed into place; a stop before it
  leaves a folder without `manifest.json`, which a later `deliver` finishes;
- a manifest failing the validator is never written; the report names the portrait and the
  field, and the cursor doesn't pass that entry (the card's failure example).

The shapes are fixed in `test_f58_packages.py`'s docstring. Here also:
- "written last, under a temporary name renamed into place": every file of a package is put
  through `ctx.store.put` (F-37's `put` writes a temporary name in the same folder, then renames
  it), and the put of `manifest.json` comes after the put of every file it lists. The tests wrap
  `ctx.store` to record the puts (`RecordingStore` in `tests/fixtures/f58/f58_helpers.py`), and
  record `os.replace`/`os.rename` to see the manifest renamed into place.
- "a stop": the process dying as the manifest is about to be put, simulated by the same wrapper
  raising a `BaseException` (`Stopped`), which `make_packages` lets out. The stopped entry is
  not passed (the cursor stays before it) and no `packages` row is written for it.
- "a manifest failing the validator": made here by a teacher row whose `wikidata_qid` breaks the
  contract's pattern (the record itself passed F-24's check when published).
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f58" / "f58_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f58_helpers_atomic", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()
TID = H.TID


def _make(ctx):
    from portraits.delivery.package import make_packages

    return make_packages(ctx)


def _validate(folder):
    from portraits.delivery.contract import validate_package_folder

    return validate_package_folder(folder)


@pytest.fixture()
def ctx(tmp_path):
    c = H.make_ctx(tmp_path)
    H.add_teacher(c.db)
    return c


def test_f58_the_manifest_is_written_last_and_a_stop_before_it_is_finished_later(
        ctx, monkeypatch):
    pid = H.publish(ctx)
    package = f"{pid}-v1"
    real_store = ctx.store
    entry = ctx.db.execute(
        "SELECT change_id FROM changes WHERE kind = 'published' AND portrait_id = ?", (pid,)
    ).fetchone()[0]

    # a stop just before the manifest
    ctx.store = H.RecordingStore(real_store, stop_on="/manifest.json")
    with pytest.raises(H.Stopped):
        _make(ctx)
    folder = H.package_dir(ctx, package)
    assert folder.is_dir()
    assert not (folder / "manifest.json").exists()
    assert any(p.name.startswith("original.") for p in folder.iterdir())
    assert _validate(folder) != []  # not a finished package
    cur = H.cursor(ctx.db)
    assert cur is None or cur < entry
    assert H.count(ctx.db, "SELECT count(*) FROM packages") == 0

    # a later deliver finishes the same package, with the manifest put last and renamed in
    recorder = H.RecordingStore(real_store)
    ctx.store = recorder
    renames: list[tuple[str, str]] = []
    real_replace, real_rename = os.replace, os.rename

    def spy_replace(src, dst, *a, **kw):
        renames.append((os.fspath(src), os.fspath(dst)))
        return real_replace(src, dst, *a, **kw)

    def spy_rename(src, dst, *a, **kw):
        renames.append((os.fspath(src), os.fspath(dst)))
        return real_rename(src, dst, *a, **kw)

    monkeypatch.setattr(os, "replace", spy_replace)
    monkeypatch.setattr(os, "rename", spy_rename)
    report = _make(ctx)
    monkeypatch.undo()

    assert list(report.made) == [package]
    assert _validate(folder) == []
    assert not H.package_dir(ctx, f"{pid}-v2").exists()
    assert sorted(p.name for p in (H.outgoing(ctx) / TID).iterdir()) == [package]
    assert H.cursor(ctx.db) >= entry

    mine = [p for p in recorder.puts if p.startswith(f"Outgoing/{TID}/{package}/")]
    assert mine and mine[-1] == f"Outgoing/{TID}/{package}/manifest.json"
    assert mine.count(mine[-1]) == 1
    manifest_path = os.fspath(folder / "manifest.json")
    into = [src for src, dst in renames if os.path.abspath(dst) == os.path.abspath(manifest_path)]
    assert into, "manifest.json wasn't renamed into place"
    assert all(os.path.basename(src) != "manifest.json" for src in into)
    assert all(os.path.dirname(os.path.abspath(src)) == os.path.abspath(folder) for src in into)


def test_f58_a_manifest_failing_the_validator_is_never_written(ctx):
    pid = H.publish(ctx)
    entry = ctx.db.execute(
        "SELECT change_id FROM changes WHERE kind = 'published' AND portrait_id = ?", (pid,)
    ).fetchone()[0]
    with ctx.db:
        ctx.db.execute("UPDATE teachers SET wikidata_qid = 'not-a-qid' WHERE teacher_id = ?",
                       (TID,))

    report = _make(ctx)
    assert list(report.made) == []
    failures = [e for e in report.failed if H.get(e, "portrait_id") == pid]
    assert failures, report.failed
    assert "wikidata_qid" in H.get(failures[0], "field")
    assert not (H.package_dir(ctx, f"{pid}-v1") / "manifest.json").exists()
    assert list((H.outgoing(ctx)).rglob("manifest.json")) == []
    assert H.count(ctx.db, "SELECT count(*) FROM packages") == 0
    cur = H.cursor(ctx.db)
    assert cur is None or cur < entry

    # asked again, it still refuses and still doesn't pass the entry
    again = _make(ctx)
    assert [H.get(e, "portrait_id") for e in again.failed] == [pid]
    cur = H.cursor(ctx.db)
    assert cur is None or cur < entry

    # once the teacher's row is right, the next deliver makes it and passes the entry
    with ctx.db:
        ctx.db.execute("UPDATE teachers SET wikidata_qid = ? WHERE teacher_id = ?",
                       (H.TEACHER["wikidata_qid"], TID))
    fixed = _make(ctx)
    assert list(fixed.made) == [f"{pid}-v1"]
    assert list(fixed.failed) == []
    assert _validate(H.package_dir(ctx, f"{pid}-v1")) == []
    assert H.cursor(ctx.db) >= entry
