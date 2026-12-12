"""C4 regression tests for Neon R2-5: the nightly copy's mode and new archive folders' modes.

Gemini Neon's round 2 audit, finding R2-5 (RUN-16, OUT-12, D-80), as triaged in
`brain/reviews/phases-1-4-round2-triage.md`: "`chmod 0640` before the rename; new folders under
the archive made `0750`". `library-sync` and `hermes-app` read `/archive/portraits` by group, so
a `0600` backup or a `0700` folder (a hardened unit's `UMask=0077`) locks them out.

Shapes this file fixes:

- `portraits.db.store.backup_db(conn, dest) -> Path` leaves `dest` with permission bits exactly
  `0o640` (`stat.S_IMODE`), whatever the process umask, and the temporary file is already
  `0o640` when `os.replace` (looked up on the `os` module at call time) renames it into place.
- A folder `backup_db` makes for `dest` is `0o750` exactly, whatever the umask (`0o022` or
  `0o077`).
- Every folder `portraits.files.ArchiveStore.put` makes under the root (each new level of
  `Outgoing/<teacher>/<package>/`, `trial/<id>/`, `portraits/<teacher>/<portrait>/`,
  `System/reports/`) is `0o750` exactly, whatever the umask; files stay `0o640` (B1a).
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

T = "emmet-fox"
P = "emmet-fox-1"
PKG = "emmet-fox-1-v1"
DATA = b"c4-mode-check" * 32


@pytest.fixture
def umask():
    """Set the process umask for one test, and always put the old one back."""
    saved = os.umask(0o022)
    os.umask(saved)
    try:
        yield os.umask
    finally:
        os.umask(saved)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _db(tmp_path: Path):
    from portraits.db.queue import enqueue
    from portraits.db.store import open_test_db

    conn = open_test_db(tmp_path / "live.db")
    enqueue(conn, "teacher", {"n": 1})
    return conn


# --- backup_db -----------------------------------------------------------------------------


@pytest.mark.parametrize("mask", [0o022, 0o077], ids=["umask022", "umask077"])
def test_c4_backup_db_writes_its_copy_0640(tmp_path, umask, mask):
    """Neon R2-5: the nightly copy is group-readable (0640), not mkstemp's 0600."""
    from portraits.db.store import backup_db

    conn = _db(tmp_path)
    folder = tmp_path / "archive" / "System"
    folder.mkdir(parents=True)
    dest = folder / "portraits-2026-12-12.db"
    umask(mask)
    try:
        backup_db(conn, dest)
    finally:
        conn.close()
    assert _mode(dest) == 0o640, f"backup has mode {oct(_mode(dest))}, not 0o640"


def test_c4_backup_db_sets_the_mode_before_the_rename(tmp_path, monkeypatch):
    """Neon R2-5: no 0600 copy ever lands at the final path; the temporary file is 0640 first."""
    from portraits.db.store import backup_db

    conn = _db(tmp_path)
    seen: list[int] = []
    real_replace = os.replace

    def watching_replace(src, dst, *args, **kwargs):
        seen.append(stat.S_IMODE(os.stat(src).st_mode))
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", watching_replace)
    dest = tmp_path / "System" / "portraits.db"
    dest.parent.mkdir()
    try:
        backup_db(conn, dest)
    finally:
        conn.close()
    assert seen, "backup_db did not rename its temporary file into place with os.replace"
    assert seen == [0o640], f"temporary file mode at the rename: {[oct(m) for m in seen]}"


@pytest.mark.parametrize("mask", [0o022, 0o077], ids=["umask022", "umask077"])
def test_c4_backup_db_makes_a_missing_folder_0750(tmp_path, umask, mask):
    """Neon R2-5: a `System/` folder made by `backup_db` lets the group in, even under 0077."""
    from portraits.db.store import backup_db

    conn = _db(tmp_path)
    root = tmp_path / "archive"
    root.mkdir()
    dest = root / "System" / "portraits-2026-12-12.db"
    umask(mask)
    try:
        backup_db(conn, dest)
    finally:
        conn.close()
    assert _mode(dest.parent) == 0o750, f"System/ has mode {oct(_mode(dest.parent))}"
    assert _mode(dest) == 0o640


# --- ArchiveStore.put ----------------------------------------------------------------------

NEW_FOLDERS = [
    (f"Outgoing/{T}/{PKG}/white-1000.png", ["Outgoing", f"Outgoing/{T}", f"Outgoing/{T}/{PKG}"]),
    ("trial/12/board.json", ["trial", "trial/12"]),
    (f"portraits/{T}/{P}/record.json", ["portraits", f"portraits/{T}", f"portraits/{T}/{P}"]),
    ("System/reports/run-2026-12-12.json", ["System", "System/reports"]),
]


@pytest.mark.parametrize("mask", [0o022, 0o077], ids=["umask022", "umask077"])
@pytest.mark.parametrize(("rel", "folders"), NEW_FOLDERS, ids=["outgoing", "trial", "portraits",
                                                                "reports"])
def test_c4_archive_store_makes_new_folders_0750(tmp_path, umask, mask, rel, folders):
    """Neon R2-5: every folder level `put` makes is 0750, so library-ship and hermes-app can
    traverse it by group even when a hardened unit sets UMask=0077."""
    from portraits.files import ArchiveStore

    root = tmp_path / "archive"
    root.mkdir()
    store = ArchiveStore(root)
    umask(mask)
    store.put(rel, DATA)
    modes = {f: oct(_mode(root / f)) for f in folders}
    assert modes == {f: oct(0o750) for f in folders}
    assert _mode(root / rel) == 0o640
    assert store.get(rel) == DATA
