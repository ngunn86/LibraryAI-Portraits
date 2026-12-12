"""F-22's own unit tests: the nightly's rights-log step, and a failed command's `result`."""

from __future__ import annotations

import argparse
import json
import stat
from types import SimpleNamespace

from portraits.cli.__main__ import Command, CommandError


def test_f22_the_nightly_writes_the_rights_log_after_the_backup(tmp_path):
    from portraits.db.store import open_test_db
    from portraits.files import ArchiveStore
    from portraits.pipeline.nightly import STEPS, rights_log_step
    from portraits.sources.rights_log import CSV_COLUMNS

    names = [n for n, _ in STEPS]
    assert names.index("rights_log") == names.index("backup") + 1

    db = open_test_db()
    db.execute(
        "INSERT INTO teachers (teacher_id, name, on_list, first_seen, last_seen)"
        " VALUES ('t1', 'T One', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')")
    db.execute(
        "INSERT INTO candidates (candidate_id, teacher_id, source, source_id, file_url, licence,"
        " licence_kind, verdict, verdict_reason, first_seen) VALUES ('c1', 't1', 'commons',"
        " 'File:A.jpg', 'https://upload.wikimedia.org/a.jpg', 'Public domain', 'pd', 'refused',"
        " 'not the teacher', '2026-12-01T00:00:00Z')")
    db.commit()
    session = SimpleNamespace(ctx=SimpleNamespace(db=db, store=ArchiveStore(tmp_path)))

    assert rights_log_step(session) == {"rows": 1}
    path = tmp_path / "System" / "rights-log.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(CSV_COLUMNS) and lines[1].startswith("c1,t1,commons,")
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert rights_log_step(session) == {"rows": 1}  # rewritten in place, night after night


def test_f22_a_command_error_with_a_result_carries_it_in_the_failure_envelope(capsys,
                                                                             monkeypatch):
    from portraits.cli import __main__ as frame

    def run(args: argparse.Namespace, ctx_factory) -> dict:
        raise CommandError("failed", "two problems", result={"status": "failed"})

    def bare(args: argparse.Namespace, ctx_factory) -> dict:
        raise CommandError("failed", "no result")

    commands = {"one": Command("one", "x", lambda p: None, run),
                "two": Command("two", "x", lambda p: None, bare)}
    monkeypatch.setattr(frame, "load_commands", lambda package: commands)

    assert frame.main(["one", "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and out["result"] == {"status": "failed"}
    assert out["error"] == {"code": "failed", "message": "two problems"}

    assert frame.main(["two", "--json"]) == 1
    assert "result" not in json.loads(capsys.readouterr().out)
