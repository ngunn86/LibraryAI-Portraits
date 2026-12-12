"""F-22 acceptance, part 2: a missing secret is named, and no fake secret's value appears in any
output (IN-11, RUN-12).

The shapes are fixed in `test_f22_doctor.py`'s docstring. Every output is scanned: the
`--json` answer and the plain answer (stdout and stderr), the report's `repr` and JSON, every
check's detail, and the log (`ctx.log`, F-04's `SilentLog`). The fake values are built at run
time (`tests/fixtures/f22/f22_helpers.py`'s `fake_secrets`).
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f22" / "f22_helpers.py"


def _load():
    if "f22_helpers" in sys.modules:
        return sys.modules["f22_helpers"]
    spec = importlib.util.spec_from_file_location("f22_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["f22_helpers"] = module
    spec.loader.exec_module(module)
    return module


H = _load()

pytestmark = pytest.mark.loopback


def _outputs(inst, capsys, report) -> str:
    """Everything doctor said: both commands' answers, the report, the log."""
    texts = [repr(report), json.dumps(dataclasses.asdict(report))]
    texts += [c.detail for c in report.checks]
    for argv in (["doctor", "--network", "--json"], ["doctor", "--network"]):
        answer = H.run_command(capsys, argv, lambda: inst.ctx)
        texts += [answer.out, answer.err]
    texts += [msg for _, msg in inst.ctx.log.records]
    return "\n".join(texts)


def test_f22_a_missing_secret_is_named_and_no_fake_secret_value_appears_in_any_output(
    tmp_path, monkeypatch, capsys
):
    from portraits.doctor import run_doctor

    fakes = H.fake_secrets()
    inst = H.make_install(tmp_path, monkeypatch, cloud=True, secrets={
        "GITHUB_TOKEN": fakes["GITHUB_TOKEN"],
        "OPENROUTER_API_KEY": fakes["OPENROUTER_API_KEY"],
    })
    try:
        report = run_doctor(inst.ctx, network=True)
        assert report.status == "failed"
        assert "secret.LIBRARY_PORTRAITS_KEY" in report.failed
        missing = H.check(report, "secret.LIBRARY_PORTRAITS_KEY")
        assert missing.ok is False and "LIBRARY_PORTRAITS_KEY" in missing.detail
        assert H.check(report, "secret.GITHUB_TOKEN").ok
        assert H.check(report, "secret.OPENROUTER_API_KEY").ok
        # with no key, the library is never asked
        assert H.check(report, "network.library").ok is False
        assert not [r for r in inst.transport.all() if r["host"] == H.LIBRARY_HOST]

        answer = H.run_command(capsys, ["doctor", "--json"], lambda: inst.ctx)
        assert answer.code == 1
        assert answer.json["ok"] is False
        assert "LIBRARY_PORTRAITS_KEY" in answer.out

        said = _outputs(inst, capsys, report)
        for value in H.secret_values():
            assert value not in said, "a secret's value appeared in doctor's output"
    finally:
        inst.close()


def test_f22_no_fake_secret_appears_when_every_secret_is_present(tmp_path, monkeypatch, capsys):
    from portraits.doctor import run_doctor

    inst = H.make_install(tmp_path, monkeypatch, cloud=True)
    try:
        report = run_doctor(inst.ctx, network=True)
        assert report.status == "ok", H.failed_text(report)
        for name in ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY",
                     "USER_AGENT_CONTACT"):
            assert H.check(report, f"secret.{name}").ok
        said = _outputs(inst, capsys, report)
        for value in H.secret_values():
            assert value not in said, "a secret's value appeared in doctor's output"
    finally:
        inst.close()
