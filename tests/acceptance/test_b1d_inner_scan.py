"""B1D regression test for Neon 1.8: F-53's output scan runs only the secret-handling tests.

F-53's `test_f53_a_scan_of_the_suite_s_output_finds_none_of_the_fake_secrets` (in
`tests/acceptance/test_f53_no_secrets.py`, which this batch's builder may change, by the
conductor's ruling) keeps its name and still starts its inner run with `subprocess.run`, but the
inner pytest's argument list now names the tests to run, so it no longer reruns the whole suite:

- it passes one or more explicit paths (files, folders or `path::test` node ids), relative to
  the run's `cwd` or absolute; shell globs aren't expanded (`subprocess.run` uses no shell);
- together they cover the three files that hold the fake secrets (`test_f51_secrets.py`,
  `test_f51_settings.py`, `test_f53_foundations.py`) and none of the tests that handle no
  secrets (`test_f03_contract.py`, `test_f04_queue.py`, `test_f37_store.py` stand for them);
  never the whole `tests/` or `tests/acceptance/` folder;
- it keeps `-rA`, `-vv` and `--log-level=DEBUG`, so every test's captured output is printed.

The test loads F-53's module under its own name, replaces `subprocess.run` with a recorder that
stops the function at the inner run, and reads the arguments it was given.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
F53 = REPO / "tests" / "acceptance" / "test_f53_no_secrets.py"
SCAN = "test_f53_a_scan_of_the_suite_s_output_finds_none_of_the_fake_secrets"

MUST_RUN = ("test_f51_secrets.py", "test_f51_settings.py", "test_f53_foundations.py")
MUST_NOT_RUN = ("test_f03_contract.py", "test_f04_queue.py", "test_f37_store.py")


class _Stop(Exception):
    pass


def _inner_call(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("b1d_f53_no_secrets", F53)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []

    def record(args, *a, **kw):
        calls.append((list(args), kw))
        raise _Stop

    monkeypatch.setattr(subprocess, "run", record)
    with pytest.raises(_Stop):
        getattr(module, SCAN)(tmp_path)
    assert len(calls) == 1
    return calls[0]


def _covered(args, cwd: Path) -> tuple[list[Path], set[Path]]:
    tests = (REPO / "tests").resolve()
    targets: list[Path] = []
    for arg in args:
        if arg.startswith("-"):
            continue
        path = Path(arg.split("::", 1)[0])
        path = (path if path.is_absolute() else cwd / path).resolve()
        if path.exists() and path.is_relative_to(tests):
            targets.append(path)
    files: set[Path] = set()
    for t in targets:
        files |= {t} if t.is_file() else set(t.rglob("test_*.py"))
    return targets, files


def test_b1d_the_inner_scan_runs_only_the_secret_handling_tests(monkeypatch, tmp_path):
    """Neon 1.8: the inner pytest's arguments name the secret-handling tests, not the suite."""
    args, kw = _inner_call(monkeypatch, tmp_path)
    assert args[1:3] == ["-m", "pytest"]
    cwd = Path(kw.get("cwd") or REPO).resolve()
    targets, files = _covered(args[3:], cwd)
    assert targets, f"the inner run names no tests, so it reruns the whole suite: {args}"
    whole = {(REPO / "tests").resolve(), (REPO / "tests" / "acceptance").resolve()}
    assert not whole & set(targets), f"the inner run still names a whole folder: {targets}"
    names = {f.name for f in files}
    for name in MUST_RUN:
        assert name in names, f"{name} holds fake secrets but isn't in the inner run"
    for name in MUST_NOT_RUN:
        assert name not in names, f"{name} handles no secrets but is in the inner run"


def test_b1d_the_inner_scan_still_prints_every_test_s_output(monkeypatch, tmp_path):
    """Neon 1.8: scoping keeps the flags that make the scan see captured output."""
    args, _ = _inner_call(monkeypatch, tmp_path)
    for flag in ("-rA", "-vv", "--log-level=DEBUG"):
        assert flag in args
