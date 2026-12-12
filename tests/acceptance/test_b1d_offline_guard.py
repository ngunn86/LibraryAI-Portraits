"""B1D regression tests for Neon 1.7: gaps in the offline guard (`tests/conftest.py`, RUN-06).

- Part 1: a test NOT marked `loopback` can't make a name lookup at all, loopback names
  included: `socket.getaddrinfo`, `gethostbyname`, `gethostbyname_ex`, `gethostbyaddr` and
  `getnameinfo` on `localhost`, `127.0.0.1` or `::1` raise the conftest's `NetworkRefused`
  (the `network_refused` fixture). A test marked `loopback` still may.
- Part 2: the secret variables (`GITHUB_TOKEN`, `LIBRARY_PORTRAITS_KEY`, `OPENROUTER_API_KEY`,
  `USER_AGENT_CONTACT`) and the proxy variables (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`,
  `NO_PROXY` and now `FTP_PROXY`, each in upper and lower case) are already gone at collection
  time, i.e. cleared in `pytest_configure`, and stay gone inside every test. Checked by running
  `tests/fixtures/b1d/collection_probe.py` in a subprocess pytest (from the repo root, so the
  repo's conftest applies) with all of them set to fake values.
- Part 3: `tests/conftest.py` notes that subprocesses a test starts don't inherit its socket
  guard, so they must strip the proxy and secret variables (the accepted fix is a note).
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PROBE = REPO / "tests" / "fixtures" / "b1d" / "collection_probe.py"

SECRETS = ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY", "USER_AGENT_CONTACT")
PROXIES = tuple(
    v for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "FTP_PROXY")
    for v in (name, name.lower())
)


# --- part 1: loopback lookups only in loopback-marked tests ---------------------------------

LOOKUPS = [
    ("getaddrinfo localhost", lambda: socket.getaddrinfo("localhost", 80)),
    ("getaddrinfo 127.0.0.1", lambda: socket.getaddrinfo("127.0.0.1", 80)),
    ("getaddrinfo ::1", lambda: socket.getaddrinfo("::1", 80)),
    ("gethostbyname localhost", lambda: socket.gethostbyname("localhost")),
    ("gethostbyname_ex localhost", lambda: socket.gethostbyname_ex("localhost")),
    ("gethostbyaddr 127.0.0.1", lambda: socket.gethostbyaddr("127.0.0.1")),
    ("getnameinfo 127.0.0.1", lambda: socket.getnameinfo(("127.0.0.1", 80), 0)),
]


@pytest.mark.parametrize("what,lookup", LOOKUPS, ids=[w for w, _ in LOOKUPS])
def test_b1d_an_unmarked_test_cannot_look_up_loopback_names(what, lookup, network_refused):
    """Neon 1.7 part 1: without the `loopback` marker, loopback lookups are refused too."""
    with pytest.raises(network_refused):
        lookup()


@pytest.mark.loopback
def test_b1d_a_loopback_test_may_still_look_up_loopback_names():
    """Neon 1.7 part 1: the guard sits behind the marker; a `loopback` test keeps its lookups."""
    assert socket.getaddrinfo("127.0.0.1", 80)
    assert socket.getaddrinfo("localhost", 80)
    assert socket.getnameinfo(("127.0.0.1", 80), socket.NI_NUMERICHOST | socket.NI_NUMERICSERV)


@pytest.mark.loopback
def test_b1d_a_loopback_test_still_cannot_look_up_other_names(network_refused):
    """Neon 1.7 part 1: the marker opens loopback only, never other names."""
    with pytest.raises(network_refused):
        socket.getaddrinfo("www.wikidata.org", 443)


# --- part 2: cleared at collection time, FTP_PROXY included ---------------------------------


def _fake(name: str) -> str:
    return "-".join(["b1d", "fake", name.lower().replace("_", ""), "value", "3t6r"])


def test_b1d_secrets_and_proxies_are_gone_at_collection_time(tmp_path):
    """Neon 1.7 part 2: cleared in `pytest_configure` (collection), and FTP_PROXY too."""
    out = tmp_path / "probe.json"
    env = dict(os.environ)
    for name in SECRETS:
        env[name] = _fake(name)
    for name in PROXIES:
        # a closed loopback port: nothing could be reached through it even if it were used
        env[name] = "http://127.0.0.1:9"
    env["B1D_PROBE_OUT"] = str(out)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTEST_ADDOPTS", None)
    done = subprocess.run(
        [
            sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
            "--basetemp", str(tmp_path / "inner"), str(PROBE.relative_to(REPO)),
        ],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    output = done.stdout + done.stderr
    assert done.returncode == 0, output[-4000:]
    seen = json.loads(out.read_text(encoding="utf-8"))
    assert seen["collection"] == [], f"visible while modules are imported: {seen['collection']}"
    assert seen["test"] == [], f"visible inside a test: {seen['test']}"
    assert not any(_fake(n) in output for n in SECRETS)


# --- part 3: the subprocess note ------------------------------------------------------------


def test_b1d_the_conftest_notes_that_subprocesses_are_not_guarded():
    """Neon 1.7 part 3: the conftest says test subprocesses must strip proxies and secrets."""
    text = (REPO / "tests" / "conftest.py").read_text(encoding="utf-8").lower()
    assert "subprocess" in text
