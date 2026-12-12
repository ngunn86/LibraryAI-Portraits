"""F-58 builder's edge tests: unsettled items, a stop's leftover temporary file, a changed
manifest, and a sealed package found without its row."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f58" / "f58_helpers.py"
_spec = importlib.util.spec_from_file_location("f58_helpers_unit", _HELPERS)
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)


def _ctx(tmp_path):
    c = H.make_ctx(tmp_path)
    H.add_teacher(c.db)
    return c


def test_f58_an_unsettled_request_is_skipped_and_writes_no_answer(tmp_path):
    from portraits.delivery.package import make_packages

    ctx = _ctx(tmp_path)
    H.settle_request(ctx.db, "lib-out-1", "try_again", None, "queued")
    report = make_packages(ctx)
    assert [e["item_id"] for e in report.skipped] == ["lib-out-1"]
    assert not H.answer_file(ctx, "lib-out-1").exists()


def test_f58_a_leftover_temporary_file_is_cleared_when_the_package_is_finished(tmp_path):
    from portraits.delivery.contract import validate_package_folder
    from portraits.delivery.package import make_packages

    ctx = _ctx(tmp_path)
    pid = H.publish(ctx)
    real = ctx.store
    ctx.store = H.RecordingStore(real, stop_on="/manifest.json")
    try:
        make_packages(ctx)
    except H.Stopped:
        pass
    folder = H.package_dir(ctx, f"{pid}-v1")
    (folder / ".manifest.json.abc123.tmp").write_bytes(b"{")  # a kill mid-write
    ctx.store = real
    assert make_packages(ctx).made == [f"{pid}-v1"]
    assert validate_package_folder(folder) == []


def test_f58_a_changed_manifest_and_a_missing_row(tmp_path):
    from portraits.delivery.package import make_packages

    ctx = _ctx(tmp_path)
    pid = H.publish(ctx)
    make_packages(ctx)
    with ctx.db:
        ctx.db.execute("DELETE FROM packages")
    # asked again, the sealed package gets its row back and nothing is made
    from portraits.delivery.package import write_package

    write_package(ctx, pid)
    assert H.count(ctx.db, "SELECT count(*) FROM packages") == 1
    mf = H.package_dir(ctx, f"{pid}-v1") / "manifest.json"
    mf.write_text(mf.read_text(encoding="utf-8") + " ", encoding="utf-8")
    report = make_packages(ctx)
    assert [e["problem"] for e in report.changed] == [
        "manifest.json: not the manifest that was written"]


def test_f58_deliver_is_refused_busy_while_a_run_holds_the_lock(tmp_path, capsys):
    from portraits.cli.__main__ import main
    from portraits.pipeline.run import run_lock

    ctx = _ctx(tmp_path)
    pid = H.publish(ctx)
    with run_lock(ctx):  # a nightly is running
        code = main(["deliver", "--json"], ctx_factory=lambda: ctx)
    out = json.loads(capsys.readouterr().out)
    assert code == 75 and out["ok"] is False
    assert not H.package_dir(ctx, f"{pid}-v1").exists()
    assert main(["deliver", "--json"], ctx_factory=lambda: ctx) == 0
    assert json.loads(capsys.readouterr().out)["result"]["made"] == [f"{pid}-v1"]


def test_f58_a_conflict_answer_says_why_and_a_lost_answer_row_comes_back(tmp_path):
    from portraits.delivery.contract import check_against_contract
    from portraits.delivery.package import make_packages, write_answer

    ctx = _ctx(tmp_path)
    pid = H.publish(ctx)
    H.settle_conflict(ctx.db, "lib-out-7", "set_main", pid)
    make_packages(ctx)
    doc = json.loads(H.answer_file(ctx, "lib-out-7").read_text(encoding="utf-8"))
    assert doc["outcome"] == "conflict" and doc["message"]
    assert check_against_contract("answer", doc) == []

    before = H.snapshot(H.outgoing(ctx) / "_answers")
    with ctx.db:  # a stop between the answer's put and its row
        ctx.db.execute("DELETE FROM packages WHERE kind = 'answer'")
    write_answer(ctx, "lib-out-7")
    assert H.count(ctx.db, "SELECT count(*) FROM packages WHERE kind = 'answer'"
                           " AND item_id = 'lib-out-7'") == 1
    assert H.snapshot(H.outgoing(ctx) / "_answers") == before
