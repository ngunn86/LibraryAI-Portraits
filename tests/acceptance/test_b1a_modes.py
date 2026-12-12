"""B1a's regression tests for Neon 1.1: archive files are written group-readable (0640).

Neon's finding 1.1 (phases-1-4-gemini.md; accepted in the triage: "`chmod 0640` before the
rename; test"): `ArchiveStore.put` creates each file with `tempfile.mkstemp`, which always makes
mode `0600`, and renames it into place unchanged, so the workstation's `library-ship` (reading
`Outgoing/` by group) and `hermes-app` (reading `trial/` and previews by group or ACL) can't read
anything the store writes (OUT-12, OUT-15, D-80).

Shapes this file fixes:

- Every file `ArchiveStore.put` writes, in every part of the layout and for replaceable files
  (`record.json`, `System/<file>`) as well as write-once ones, has permission bits exactly
  `0o640` (`stat().st_mode & 0o777`): owner read and write, group read, nothing for others;
  so group-readable (`& 0o040`) and never world-writable (`& 0o002 == 0`).
- The mode doesn't depend on the process umask (the fix sets it with `os.chmod`).
- The mode is set BEFORE the rename: when `os.replace(tmp, final)` is called (through the `os`
  module at call time, as F-37 fixed), the temporary file already has mode `0o640`, so no
  `0600` file ever appears at the final path.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from portraits.files import ArchiveStore

T = "charles-fillmore"
P = "charles-fillmore-1"
PKG = "charles-fillmore-1-v1"
DATA = b"b1a-mode-check" * 64

PATHS = [
    f"portraits/{T}/{P}/white-1000.png",
    f"portraits/{T}/{P}/record.json",
    "trial/7/board.json",
    f"Outgoing/{T}/{PKG}/white-500.png",
    "Outgoing/_answers/lib-out-000188.json",
    "System/rights-log.csv",
]


@pytest.fixture
def store(tmp_path: Path) -> ArchiveStore:
    root = tmp_path / "archive"
    root.mkdir()
    return ArchiveStore(root)


@pytest.fixture
def umask():
    """Set the process umask for one test, and always put the old one back."""
    saved = os.umask(0o022)
    os.umask(saved)  # read the current umask without changing it
    try:
        yield os.umask
    finally:
        os.umask(saved)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.mark.parametrize("rel", PATHS)
def test_b1a_every_archive_file_is_group_readable_and_not_world_writable(store, rel):
    """Neon 1.1: each file `put` writes is 0640, group-readable and not world-writable."""
    store.put(rel, DATA)
    mode = _mode(store.path(rel))
    assert mode & 0o040, f"{rel} is not group-readable: {oct(mode)}"
    assert mode & 0o002 == 0, f"{rel} is world-writable: {oct(mode)}"
    assert mode == 0o640, f"{rel} has mode {oct(mode)}, not 0o640"


@pytest.mark.parametrize("rel", [f"portraits/{T}/{P}/record.json", "System/rights-log.csv"])
def test_b1a_a_replaced_file_keeps_mode_0640(store, rel):
    """Neon 1.1: a replaceable file rewritten in place is 0640 after every write."""
    store.put(rel, b"first")
    store.put(rel, b"second")
    assert store.get(rel) == b"second"
    assert _mode(store.path(rel)) == 0o640


@pytest.mark.parametrize("mask", [0o000, 0o077])
def test_b1a_the_mode_does_not_depend_on_the_umask(store, umask, mask):
    """Neon 1.1: a permissive umask gives no world bits, a strict one still leaves group read."""
    umask(mask)
    rel = f"Outgoing/{T}/{PKG}/bw-1000.png"
    store.put(rel, DATA)
    assert _mode(store.path(rel)) == 0o640


def test_b1a_the_mode_is_set_before_the_rename(store, monkeypatch):
    """Neon 1.1: the temporary file is already 0640 when it is renamed into place."""
    seen: list[int] = []
    real_replace = os.replace

    def watching_replace(src, dst, *args, **kwargs):
        seen.append(stat.S_IMODE(os.stat(src).st_mode))
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", watching_replace)
    rel = f"Outgoing/{T}/{PKG}/white-1000.png"
    store.put(rel, DATA)
    assert seen, "put did not rename a temporary file into place with os.replace"
    assert seen == [0o640], f"temporary file mode at the rename: {[oct(m) for m in seen]}"
    assert store.get(rel) == DATA
