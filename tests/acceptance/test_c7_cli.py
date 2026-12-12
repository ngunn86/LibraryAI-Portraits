"""Batch C7 regression tests: a command module's load error is scrubbed on every path (Gemini
Neon's round 2 audit, R2-14 part 1; IN-11). Residual of round 1's 1.9 (B1D's tests).

Shape these tests fix (in `portraits.cli.__main__.main`, as B1D left it): when a command module
fails to import with an error that quotes a secret, and the command is then called with
arguments it doesn't take (the usage-error path, which answers with the load error), the answer
(`--json` on stdout, or plain on stderr) holds none of the secrets file's values
(`config.SECRET_NAMES`, read from `PORTRAITS_ENV_FILE`). The answer keeps its shape: `ok`
false, the command's name, `error.code` "error", a message saying the command could not be
loaded, and exit code 1. How a value is masked is the builder's choice.
"""

from __future__ import annotations

import importlib
import json
import sys
import textwrap
import uuid

import pytest

SECRET_NAMES = ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY")


def _fake(name: str) -> str:
    return "-".join(["c7", "fake", name.lower().replace("_", ""), "value", "3p9t"])


_BROKEN = '''
from portraits.config import SECRET_NAMES, read_env

_env = read_env()
raise RuntimeError("could not reach upstream: " + " | ".join(_env.get(n) for n in SECRET_NAMES))
'''


@pytest.fixture
def broken(tmp_path, monkeypatch):
    """A secrets file with fake values, and a `status` command module whose import error
    quotes them."""
    env_file = tmp_path / "env"
    env_file.write_text(
        "".join(f"{n}={_fake(n)}\n" for n in SECRET_NAMES)
        + "USER_AGENT_CONTACT=portraits-tests@example.invalid\n",
        encoding="utf-8",
    )
    env_file.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    name = f"c7_cmds_{uuid.uuid4().hex[:8]}"
    folder = tmp_path / name
    folder.mkdir()
    (folder / "__init__.py").write_text("")
    (folder / "status.py").write_text(textwrap.dedent(_BROKEN))
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    yield name
    for mod in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
        del sys.modules[mod]


def _leaks(text: str) -> list[str]:
    return [n for n in SECRET_NAMES if _fake(n) in text]


def test_c7_a_load_error_answered_for_bad_arguments_is_scrubbed_in_json(broken, capsys, caplog):
    """Neon R2-14 part 1: `portraits status --bad-flag --json` with a broken `status` module
    printed the import error, secrets and all, without `_scrub`."""
    from portraits.cli.__main__ import main

    assert main(["status", "--bad-flag", "--json"], package=broken) == 1
    captured = capsys.readouterr()
    assert _leaks(captured.out) == []
    assert _leaks(captured.err) == []
    assert _leaks(caplog.text) == []
    answer = json.loads(captured.out)
    assert answer["ok"] is False and answer["command"] == "status"
    assert answer["error"]["code"] == "error"
    assert "could not be loaded" in answer["error"]["message"]
    assert "could not reach upstream" in answer["error"]["message"]


def test_c7_a_load_error_answered_for_bad_arguments_is_scrubbed_in_plain(broken, capsys, caplog):
    """Neon R2-14 part 1: the plain answer on stderr is scrubbed too."""
    from portraits.cli.__main__ import main

    assert main(["status", "--bad-flag"], package=broken) == 1
    captured = capsys.readouterr()
    assert _leaks(captured.out + captured.err) == []
    assert _leaks(caplog.text) == []
    assert "could not be loaded" in captured.err


def test_c7_a_load_error_answered_when_called_is_still_scrubbed(broken, capsys):
    """Neon R2-14 part 1: the other path (the command called with good arguments) stays
    scrubbed."""
    from portraits.cli.__main__ import main

    assert main(["status", "--json"], package=broken) == 1
    captured = capsys.readouterr()
    assert _leaks(captured.out + captured.err) == []
    assert "could not be loaded" in json.loads(captured.out)["error"]["message"]
