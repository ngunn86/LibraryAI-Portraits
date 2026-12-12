"""F-53 gate tests, part 2: no fake secret the tests use is in the repo or in the suite's output.

The card's check: "a scan of the repo and of the suite's output finds none of the fake secrets".

- The fake secrets are the ones Phase 1's tests put in secrets files, rebuilt here at run time
  the same way their tests build them (never written whole in any file):
  F-51's `_fake(name)` for the three secret names (`test_f51_secrets.py`), F-51's fake OpenRouter
  key (`test_f51_settings.py`), F-53's own gate key (`test_f53_foundations.py`), B1D's `_fake(name)`
  for the three secret names (`test_b1d_hardening.py`) and B1D's unit fake GitHub token
  (`tests/unit/test_b1d_scrub.py`). A guard test
  checks those constructions are still in their files, so a renamed fake can't make the scan
  quietly look for nothing.
- "The repo" is every file `git ls-files` lists at the repo's root (skipped outside a checkout).
- "The suite's output" is a run, in a subprocess (`python -m pytest`, from the repo root,
  `-rA -vv --log-level=DEBUG`, so every passing test's captured stdout, stderr and log lines are
  printed too), of the tests that handle the fake secrets: the files in `CONSTRUCTIONS`
  (`SECRET_TESTS`), not the whole suite, which would double every run (Neon 1.8, ruling
  2026-12-10). A future test that puts a fake secret in a secrets file joins `CONSTRUCTIONS`.
  The subprocess inherits the environment with every proxy variable removed (offline-safe) and
  `F53_INNER_RUN=1`, which skips this scan inside it (no recursion, should this file ever be
  named). Its temporary files go under this test's own folder.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
INNER = "F53_INNER_RUN"
PROXIES = {
    v for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "FTP_PROXY")
    for v in (name, name.lower())
}

# file -> the source fragment that builds its fake secrets; these files are the inner run's
CONSTRUCTIONS = {
    "tests/acceptance/test_f51_secrets.py": '"-".join(["f51", "fake", name.lower()',
    "tests/acceptance/test_f51_settings.py": '"-".join(["f51", "test", "openrouter", "key"])',
    "tests/acceptance/test_f53_foundations.py": (
        '"-".join(["f53", "gate", "portraits", "key", "9k2w"])'
    ),
    "tests/acceptance/test_b1d_hardening.py": '"-".join(["b1d", "fake", name.lower()',
    "tests/unit/test_b1d_scrub.py": '"-".join(["b1d", "unit", name.lower()',
}
SECRET_TESTS = tuple(CONSTRUCTIONS)


def fake_secrets() -> list[str]:
    """Every fake secret value the tests in `CONSTRUCTIONS` use, built at run time."""
    f51 = [
        "-".join(["f51", "fake", name.lower().replace("_", ""), "value", "7q3z"])
        for name in ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY")
    ]
    b1d = [
        "-".join(["b1d", "fake", name.lower().replace("_", ""), "value", "5m8x"])
        for name in ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY")
    ]
    return [
        *f51,
        "-".join(["f51", "test", "openrouter", "key"]),
        "-".join(["f53", "gate", "portraits", "key", "9k2w"]),
        *b1d,
        "-".join(["b1d", "unit", "githubtoken", "value", "3r6t"]),
    ]


def test_f53_the_scan_looks_for_the_fake_secrets_the_tests_really_use():
    for rel, fragment in CONSTRUCTIONS.items():
        assert fragment in (REPO / rel).read_text(encoding="utf-8"), (
            f"{rel} no longer builds its fake secret as {fragment!r}: update F-53's list"
        )
    assert len(set(fake_secrets())) == 9


def test_f53_a_scan_of_the_repo_finds_none_of_the_fake_secrets():
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-z"], cwd=REPO, capture_output=True, check=True, timeout=60
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    files = [REPO / name for name in listed.decode("utf-8").split("\0") if name]
    assert len(files) > 50  # the scan really covers the repo
    needles = [s.encode() for s in fake_secrets()]
    found = [
        (str(f.relative_to(REPO)), s.decode())
        for f in files
        if f.is_file()
        for s in needles
        if s in f.read_bytes()
    ]
    assert found == []


@pytest.mark.skipif(os.environ.get(INNER) == "1", reason="the scan's own subprocess run")
def test_f53_a_scan_of_the_suite_s_output_finds_none_of_the_fake_secrets(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in PROXIES}
    env[INNER] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    done = subprocess.run(
        [
            sys.executable, "-m", "pytest", "-rA", "-vv", "--log-level=DEBUG",
            "-p", "no:cacheprovider", "--basetemp", str(tmp_path / "inner"),
            *SECRET_TESTS,
        ],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    output = done.stdout + done.stderr
    # the run really happened, and covered the tests that hold the fake secrets
    assert done.returncode == 0, output[-4000:]
    assert "test_f51_the_secrets_file_is_read PASSED" in output
    assert "test_f53_the_foundations_hold_together_on_a_temporary_folder PASSED" in output
    found = [s for s in fake_secrets() if s in output]
    assert found == []
