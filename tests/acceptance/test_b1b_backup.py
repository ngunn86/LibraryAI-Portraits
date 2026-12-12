"""B1B regression tests, Neon 1.9 part 3: `backup_db`'s temporary file and destination folder.

Gemini Neon's milestone audit, finding 1.9 part 3 (RUN-16), as triaged in
`brain/reviews/phases-1-4-gemini-triage.md`: `mkstemp` and `mkdir`.

Shapes this file fixes:

- `portraits.db.store.backup_db(conn, dest) -> Path` creates `dest`'s folder (and its parents)
  when missing, and returns `dest`.
- It writes its copy to a temporary file of its own with a unique name in `dest`'s folder
  (`tempfile.mkstemp(dir=dest.parent, ...)`), then renames it into place. It never touches
  another file there, such as an overlapping backup's temporary file (the old fixed name
  `.{dest.name}.tmp` stands for one here), and leaves no temporary file of its own behind.
"""

from __future__ import annotations

import sqlite3


def _jobs(path):
    copy = sqlite3.connect(path)
    try:
        assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        return copy.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    finally:
        copy.close()


def test_b1b_backup_db_creates_a_missing_destination_folder(tmp_path):
    """Neon 1.9 part 3: `backup_db` makes `dest.parent` (with its parents) when it's missing."""
    from portraits.db.queue import enqueue
    from portraits.db.store import backup_db, open_test_db

    conn = open_test_db(tmp_path / "live.db")
    for i in range(3):
        enqueue(conn, "teacher", {"n": i})
    dest = tmp_path / "archive" / "System" / "portraits-2026-12-09.db"
    assert not dest.parent.exists()

    assert backup_db(conn, dest) == dest
    conn.close()

    assert _jobs(dest) == 3
    assert sorted(p.name for p in dest.parent.iterdir()) == [dest.name]


def test_b1b_backup_db_leaves_another_backups_temporary_file_alone(tmp_path):
    """Neon 1.9 part 3: `backup_db` uses a temporary file with a unique name, so an overlapping
    backup's temporary file (at the old fixed name) is neither deleted nor overwritten."""
    from portraits.db.queue import enqueue
    from portraits.db.store import backup_db, open_test_db

    conn = open_test_db(tmp_path / "live.db")
    enqueue(conn, "teacher", {"n": 1})
    folder = tmp_path / "System"
    folder.mkdir()
    dest = folder / "portraits.db"
    theirs = folder / f".{dest.name}.tmp"
    theirs.write_bytes(b"another backup, part-way through")

    assert backup_db(conn, dest) == dest
    conn.close()

    assert theirs.read_bytes() == b"another backup, part-way through"
    assert _jobs(dest) == 1
    assert sorted(p.name for p in folder.iterdir()) == sorted([dest.name, theirs.name])
