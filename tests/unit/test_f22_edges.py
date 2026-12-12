"""F-22's own unit tests: a failed command's `result` in the --json failure envelope."""

from __future__ import annotations

import argparse
import json

from portraits.cli.__main__ import Command, CommandError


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
