"""F-04 acceptance: the database's consistent copy (RUN-16's nightly copy, run by F-25).

Shapes this file fixes:

- `portraits.db.store.backup_db(conn, dest)`: copies the database behind `conn` to the file
  `dest` (a `Path` in an existing folder) with SQLite's online backup API. The copy opens on its
  own and holds every row committed when it was made, and none still uncommitted on another
  connection; other connections keep writing meanwhile.
"""

from __future__ import annotations

import sqlite3


def _add_jobs(conn, start, n):
    from portraits.db.queue import enqueue

    return [enqueue(conn, "teacher", {"n": i}) for i in range(start, start + n)]


def test_f04_backup_db_writes_a_copy_that_opens_and_holds_the_same_rows_while_another_writes(
    tmp_path,
):
    from portraits.db.store import backup_db, open_db, open_test_db

    path = tmp_path / "live.db"
    main = open_test_db(path)
    committed = _add_jobs(main, 0, 25)

    # Another connection is part-way through writing when the copy is made.
    writer = open_db(path)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute(
        "INSERT INTO jobs (kind, params, priority, status, created) "
        "VALUES ('teacher', '{}', 0, 'queued', '2026-12-09T02:00:00Z')"
    )

    dest = tmp_path / "copy.db"
    backup_db(main, dest)

    writer.execute("COMMIT")
    _add_jobs(writer, 100, 5)  # and keeps writing after the copy
    writer.close()

    copy = sqlite3.connect(dest)
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    ids = sorted(r[0] for r in copy.execute("SELECT job_id FROM jobs").fetchall())
    assert ids == sorted(committed)
    tables = {r[0] for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"teachers", "jobs", "step_cache", "schema_migrations"} <= tables
    copy.close()

    # The live database has everything, and is still usable.
    assert main.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 31
