"""F-59's checks, part 3: the fixed list of what the nexus-ai app may call (RUN-14, D-77), and
its plain-words hand-off.

Check covered here: every entry in `app-calls.json` names a command that exists, and every
command that starts, spends or ships is `owner_tap` and not allowed to Hermes. With it, the
card's other two products: the entries the card lists, and `docs/nexus-ai-interface.md`.

Shapes this file fixes (the card names the file and its contents; the form is the test
author's plainest choice):

`src/portraits/cli/schemas/app-calls.json` is one JSON object:
- `exit_codes`: `{"0": ..., "1": ..., "2": ..., "75": ...}` (a word or sentence each: done,
  error, usage error, busy: try later), the same four as F-01's `EXIT_OK`, `EXIT_ERROR`,
  `EXIT_USAGE` and `EXIT_BUSY`, and no others;
- `calls`: a list of entries, each with
  - `name`: unique;
  - `access`: `owner_tap` (starts, spends or ships) or `read_only`;
  - `hermes`: true only for a `read_only` entry Hermes may use (RUN-14: Hermes reads status
    only; `status` is one Hermes may use);
  - `action`: `run` (the workstation's control helper runs `portraits <argv>` as the
    `portraits` account and hands back its JSON answer), `start` or `stop` (a unit), `on` or
    `off` (the nightly timer), or `ship` (the shipping step);
  - `argv` (for `run` and `start`): the command line after `portraits`: one of RUN-05's eight
    commands first, `--json` always in it;
  - `options` (optional, for `run` and `start`): the flags the app may add, each one the
    command takes (values follow the flag);
  - `unit` (for `start`, `stop`, `on`, `off`): the systemd unit, as RUN-13 names it;
  - `account` (for `ship`): the account that ships (proposed: `library-ship`, Q-30);
  - `schema` (for every entry with `argv`): `<command>.schema.json`, the file beside it.
- The entries the card requires: `read_only`: `status --json`, `doctor --json` and
  `run --dry-run --json`; `owner_tap`: `run` starting `portraits-run.service` with `--teachers`,
  `--limit`, `--max-usd` and `--until`; `trial` starting `portraits-trial.service`; `survey`
  starting `portraits-survey.service`; `poll` (its unit `portraits-poll.service`, or run
  directly); `deliver`; a stop of `portraits-run.service`; `portraits-nightly.timer` on and off;
  shipping by `library-ship`. The units themselves are the workstation's (RUN-13).

`docs/nexus-ai-interface.md` (at the repo's root): the same in plain words for the workstation's
planning: it names every unit, every command and the shipping account in `app-calls.json`, the
files `app-calls.json`, `answer.schema.json` and `status.schema.json`, the exit code 75, and that
portraits show on the dark page colour (`check_page_rgb`).
"""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "tests" / "fixtures"
COMMANDS = ("sync", "survey", "run", "trial", "deliver", "poll", "status", "doctor")
ACTING = ("sync", "survey", "run", "trial", "deliver", "poll")  # start, spend, ship or write
ACTIONS = ("run", "start", "stop", "on", "off", "ship")


def _app_calls() -> dict:
    import portraits.cli

    path = Path(portraits.cli.__file__).resolve().parent / "schemas" / "app-calls.json"
    assert path.is_file(), f"missing {path}"
    return json.loads(path.read_text(encoding="utf-8"))


def _calls() -> list[dict]:
    calls = _app_calls()["calls"]
    assert isinstance(calls, list) and calls
    return calls


def _help(capsys, command: str) -> str:
    from portraits.cli.__main__ import main

    capsys.readouterr()
    code = main([command, "--help"])
    out = capsys.readouterr()
    assert code == 0, (command, out.err)
    return out.out + out.err


def _flags(entry: dict) -> list[str]:
    words = [*entry.get("argv", [])[1:], *entry.get("options", [])]
    return [w for w in words if w.startswith("--")]


def _starts_spends_or_ships(entry: dict) -> bool:
    if entry["action"] in ("start", "stop", "on", "off", "ship"):
        return True
    argv = entry.get("argv") or []
    return bool(argv) and argv[0] in ACTING and "--dry-run" not in argv


def test_f59_every_entry_is_well_formed():
    calls = _calls()
    names = [c["name"] for c in calls]
    assert len(names) == len(set(names)), "entry names are unique"
    for c in calls:
        assert c["access"] in ("owner_tap", "read_only"), c
        assert isinstance(c["hermes"], bool), c
        assert c["action"] in ACTIONS, c
        if c["action"] in ("run", "start"):
            assert c["argv"] and "--json" in c["argv"], c
            assert c["schema"] == f"{c['argv'][0]}.schema.json", c
        if c["action"] in ("start", "stop", "on", "off"):
            assert c["unit"].startswith("portraits-"), c
            assert c["unit"].endswith(".timer" if c["action"] in ("on", "off") else ".service")
        if c["action"] == "ship":
            assert c["account"], c


def test_f59_every_entry_in_app_calls_names_a_command_that_exists(capsys):
    from portraits.cli.__main__ import PLACEHOLDERS, load_commands

    commands = {**PLACEHOLDERS, **load_commands()}
    import portraits.cli

    folder = Path(portraits.cli.__file__).resolve().parent / "schemas"
    for c in _calls():
        if "argv" not in c:
            continue
        command = c["argv"][0]
        assert command in COMMANDS and command in commands, c
        assert commands[command].load_error is None, commands[command].load_error
        text = _help(capsys, command)
        for flag in _flags(c):
            assert flag in text, f"portraits {command} takes no {flag} ({c['name']})"
        assert (folder / c["schema"]).is_file(), c["schema"]


def test_f59_every_command_that_starts_spends_or_ships_is_owner_tap_and_not_allowed_to_hermes():
    calls = _calls()
    for c in calls:
        if _starts_spends_or_ships(c):
            assert c["access"] == "owner_tap", c
            assert c["hermes"] is False, c
        if c["hermes"]:
            assert c["access"] == "read_only", c
        if c["access"] == "read_only":
            assert c["action"] == "run", c
            argv = c["argv"]
            assert argv[0] in ("status", "doctor") or (
                argv[0] == "run" and "--dry-run" in argv), c
            # nothing the app may add turns a read into a run that acts
            assert not any(o in ("--nightly", "--teachers", "--limit", "--max-usd", "--until")
                           for o in c.get("options", [])), c
    assert any(c["hermes"] and c["argv"][0] == "status" for c in calls if "argv" in c), (
        "Hermes may read the status")


def _find(calls, **want) -> list[dict]:
    out = []
    for c in calls:
        argv = c.get("argv") or []
        if "command" in want and (not argv or argv[0] != want["command"]):
            continue
        if any(flag not in argv for flag in want.get("flags", ())):
            continue
        if any(c.get(k) != v for k, v in want.items() if k not in ("command", "flags")):
            continue
        out.append(c)
    return out


def test_f59_app_calls_lists_the_card_s_taps_units_and_read_only_calls():
    calls = _calls()
    assert _find(calls, command="status", flags=("--json",), access="read_only")
    assert _find(calls, command="doctor", flags=("--json",), access="read_only")
    assert _find(calls, command="run", flags=("--dry-run", "--json"), access="read_only")

    run = _find(calls, command="run", action="start", unit="portraits-run.service",
                access="owner_tap")
    assert run, "a tap starts portraits-run.service"
    assert {"--teachers", "--limit", "--max-usd", "--until"} <= set(run[0].get("options", []))
    assert _find(calls, command="trial", action="start", unit="portraits-trial.service",
                 access="owner_tap")
    assert _find(calls, command="survey", action="start", unit="portraits-survey.service",
                 access="owner_tap")
    poll = _find(calls, command="poll", access="owner_tap")
    assert poll and all(p.get("unit", "portraits-poll.service") == "portraits-poll.service"
                        for p in poll)
    assert _find(calls, command="deliver", access="owner_tap")
    assert _find(calls, action="stop", unit="portraits-run.service", access="owner_tap")
    assert _find(calls, action="on", unit="portraits-nightly.timer", access="owner_tap")
    assert _find(calls, action="off", unit="portraits-nightly.timer", access="owner_tap")
    assert _find(calls, action="ship", account="library-ship", access="owner_tap")


def test_f59_app_calls_states_the_exit_codes_the_commands_use():
    from portraits.cli.__main__ import EXIT_BUSY, EXIT_ERROR, EXIT_OK, EXIT_USAGE

    codes = _app_calls()["exit_codes"]
    assert set(codes) == {str(c) for c in (EXIT_OK, EXIT_ERROR, EXIT_USAGE, EXIT_BUSY)}
    assert set(codes) == {"0", "1", "2", "75"}
    assert all(isinstance(v, str) and v.strip() for v in codes.values())


def test_f59_the_interface_doc_names_every_call_unit_and_the_dark_page_colour():
    doc = REPO / "docs" / "nexus-ai-interface.md"
    assert doc.is_file(), "docs/nexus-ai-interface.md is the hand-off to the workstation"
    text = doc.read_text(encoding="utf-8")
    calls = _calls()
    for c in calls:
        if "unit" in c:
            assert c["unit"] in text, c["unit"]
        if "argv" in c:
            assert f"portraits {c['argv'][0]}" in text, c["argv"][0]
        if "account" in c:
            assert c["account"] in text, c["account"]
    for name in ("app-calls.json", "answer.schema.json", "status.schema.json", "75",
                 "check_page_rgb"):
        assert name in text, name
    assert "dark page colour" in text.lower() or "dark page color" in text.lower()


def test_f59_app_calls_names_no_secret_or_the_secrets_file():
    import portraits.cli

    text = (Path(portraits.cli.__file__).resolve().parent / "schemas" / "app-calls.json"
            ).read_text(encoding="utf-8")
    for word in ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY", "/etc/portraits"):
        assert word not in text, word
