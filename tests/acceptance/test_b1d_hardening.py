"""B1D regression tests for Neon 1.9 parts 1 and 2 (part 3, `backup_db`, is batch B1b's).

- Part 1 (IN-11): when a command fails with an unexpected exception, `portraits.cli.__main__.
  main` answers and logs it with every loaded secret value scrubbed: the values of
  `config.SECRET_NAMES` in the secrets file (`read_env()`, at `PORTRAITS_ENV_FILE`) appear
  nowhere in stdout, stderr or the log records, in `--json` mode or plain. The answer keeps its
  shape (`ok` false, `error.code` "error", the exception's type, the rest of the message) and
  the exit code 1. How a value is masked is the builder's choice.
- Part 2 (OUT-15): `portraits.delivery.contract.validate_package_folder` works on a relative
  path, resolved against the current folder (`<package>` from inside the teacher's folder, and
  `.` from inside the package folder), as on an absolute one.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import sys
import textwrap
import uuid
from pathlib import Path

import pytest

SECRET_NAMES = ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY")


def _fake(name: str) -> str:
    return "-".join(["b1d", "fake", name.lower().replace("_", ""), "value", "5m8x"])


# --- part 1: CLI errors scrubbed ------------------------------------------------------------

_LEAKY = '''
from portraits.cli.__main__ import Command
from portraits.config import SECRET_NAMES, read_env


def _run(args, ctx_factory):
    env = read_env()
    raise RuntimeError("upstream refused: " + " | ".join(env.get(n) for n in SECRET_NAMES))


COMMAND = Command(name="status", describe="leaks", add_arguments=lambda p: None, run=_run)
'''


@pytest.fixture
def leaky(tmp_path, monkeypatch):
    """A secrets file with fake values, and a stand-in `status` command whose error holds them."""
    env_file = tmp_path / "env"
    env_file.write_text(
        "".join(f"{n}={_fake(n)}\n" for n in SECRET_NAMES)
        + "USER_AGENT_CONTACT=portraits-tests@example.invalid\n",
        encoding="utf-8",
    )
    env_file.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    name = f"b1d_cmds_{uuid.uuid4().hex[:8]}"
    folder = tmp_path / name
    folder.mkdir()
    (folder / "__init__.py").write_text("")
    (folder / "status.py").write_text(textwrap.dedent(_LEAKY))
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    yield name
    for mod in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
        del sys.modules[mod]


def _leaks(text: str) -> list[str]:
    return [n for n in SECRET_NAMES if _fake(n) in text]


def test_b1d_a_failing_command_s_json_answer_and_log_hold_no_secret(leaky, capsys, caplog):
    """Neon 1.9 part 1: the JSON answer and the log line are scrubbed of loaded secrets."""
    from portraits.cli.__main__ import main

    assert main(["status", "--json"], package=leaky) == 1
    captured = capsys.readouterr()
    assert _leaks(captured.out) == []
    assert _leaks(captured.err) == []
    assert _leaks(caplog.text) == []
    assert _leaks(" ".join(r.getMessage() for r in caplog.records)) == []
    answer = json.loads(captured.out)
    assert answer["ok"] is False and answer["command"] == "status"
    assert answer["error"]["code"] == "error"
    assert answer["error"]["type"] == "RuntimeError"
    assert "upstream refused" in answer["error"]["message"]


def test_b1d_a_failing_command_s_plain_answer_holds_no_secret(leaky, capsys, caplog):
    """Neon 1.9 part 1: the plain (non-JSON) answer on stderr is scrubbed too."""
    from portraits.cli.__main__ import main

    assert main(["status"], package=leaky) == 1
    captured = capsys.readouterr()
    assert _leaks(captured.out + captured.err) == []
    assert _leaks(caplog.text) == []
    assert "upstream refused" in captured.err


# --- part 2: validate_package_folder on a relative path -------------------------------------

_CASES_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "f03" / "cases.py"


def _cases():
    spec = importlib.util.spec_from_file_location("b1d_f03_cases", _CASES_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def good_folder(tmp_path):
    cases = _cases()
    sample = cases.load_check_contracts()["PACKAGE_SAMPLE"]["packages"][0]
    folder, _ = cases.build_package_folder(tmp_path / "Outgoing", sample)
    return folder


def test_b1d_a_package_folder_given_by_a_relative_path_passes(good_folder, monkeypatch):
    """Neon 1.9 part 2: `<package>` from inside the teacher's folder is a good package."""
    from portraits.delivery.contract import validate_package_folder

    assert validate_package_folder(good_folder) == []  # the same folder, absolute
    monkeypatch.chdir(good_folder.parent)
    assert validate_package_folder(good_folder.name) == []
    assert validate_package_folder(Path(good_folder.name)) == []


def test_b1d_a_package_folder_given_as_dot_passes(good_folder, monkeypatch):
    """Neon 1.9 part 2: `.` from inside the package folder is resolved to its real name."""
    from portraits.delivery.contract import validate_package_folder

    monkeypatch.chdir(good_folder)
    assert validate_package_folder(".") == []
