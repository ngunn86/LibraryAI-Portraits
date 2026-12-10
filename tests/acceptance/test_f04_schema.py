"""F-04 acceptance: the SQLite records and their migrations (RUN-03; T-07 and its additions).

Shapes this file fixes (F-04 card; where the card is silent, the plainest name, chosen here):

- `portraits.db.store`:
  - `open_db(path) -> sqlite3.Connection`: WAL (`PRAGMA journal_mode` is `wal` for a file),
    `PRAGMA foreign_keys` 1, `PRAGMA busy_timeout` above 0, `row_factory` giving rows readable
    by column name (`row["name"]`). It may or may not migrate; the tests call `migrate` after it.
  - `migrate(conn)`: applies each `src/portraits/db/schema/NNNN_*.sql` once, in file-name order,
    recording each in the table `schema_migrations`, whose column `name` holds the file's name
    (for example `0001_init.sql`), one row per file.
  - `open_test_db(path=None)`: a migrated connection, in memory, or on the file `path`.
- Migration files are named `^[0-9]{4}_[a-z0-9_]+\\.sql$`; `0001_init.sql` exists. No file drops,
  renames or rewrites a table or column (no `DROP TABLE`, `DROP COLUMN`, `DROP VIEW`, `RENAME`).
- The tables of 0001 and the columns each must have (more columns are allowed; every column not
  named here is nullable or has a default). Text is TEXT, JSON is TEXT holding JSON, times are
  ISO 8601 TEXT, flags are INTEGER 0/1, `dollars`/`worker_seconds` REAL, `features` BLOB,
  `dhash` TEXT (16 hex characters, since a 64-bit hash doesn't fit SQLite's signed integer):
  - `teachers`: `teacher_id` (primary key), `name`, `aliases`, `born`, `died`, `wikidata_qid`,
    `lcnaf_id`, `ids_from`, `dates_from`, `key_works`, `suggestion`, `list_row`, `on_list`,
    `first_seen`, `last_seen`.
  - `photographs`: `photograph_id` (primary key), `teacher_id` (references `teachers`),
    `set_aside_reason`, `set_aside_at`, `set_aside_run_id`, `created`.
  - `candidates` (the rights log): `candidate_id` (primary key), `teacher_id` (references
    `teachers`), `photograph_id` (references `photographs`, nullable), `source`, `source_id`,
    `item_url`, `file_url`, `title`, `creator`, `date`, `licence`, `licence_kind`, `licence_url`,
    `licence_tier`, `credit`, `matched_by`, `matched_to`, `match_evidence`, `rights_evidence`,
    `verdict`, `verdict_reason`, `raw_record`, `preview_url`, `preview_sha256`, `width`,
    `height`, `format`, `sha256`, `dhash`, `features`, `precheck`, `outcome`, `outcome_reason`,
    `first_seen`, `last_checked`.
  - `portraits`: `portrait_id` (primary key), `teacher_id`, `photograph_id`, `candidate_id`
    (each referencing its table), `status`, `main`, `replaces`, `replaced_by`,
    `replaces_waiting`, `request_id`, `approx_date`, `best_known`, `recipe_version`,
    `recipe_hash`, `attempt`, `enhanced_used`, `made_with`, `checks`, `created`, `updated`.
  - `files`: `portrait_id` (references `portraits`, enforced), `kind`, `key`, `bytes`, `width`,
    `height`, `format`, `sha256`, `licence`, `licence_kind`, `licence_url`, `credit`, `created`.
  - `portrait_events` (append-only history): `event_id` (integer primary key), `portrait_id`,
    `event`, `detail`, `actor` (`tool` or `library`), `at`.
  - `library_decisions`: `decision_id` (the library's item id; primary key or unique),
    `portrait_id`, `teacher_id`, `kind`, `reason`, `note`, `field`, `value`, `decided_by`,
    `payload`, `status`, `at`, `received_at`. `portrait_id` and `teacher_id` are NOT foreign
    keys: an item naming an unknown portrait is still stored before it's judged (IN-06, IN-08).
  - `requests`: `request_id` (the library's item id; primary key or unique), `teacher_id`,
    `portrait_id` (neither a foreign key, as above), `kind`, `note`, `link`, `status`,
    `refused_reason`, `result_portrait_id`, `payload`, `received_at`, `updated`.
  - `changes`: `change_id` (integer primary key, the order), `kind` (`published` or
    `answered`), `teacher_id`, `portrait_id`, `item_id`, `at`.
  - `runs`: `run_id` (integer primary key), `kind` (`run`, `survey`, ...), `started_by`
    (`schedule`, `manual` or `request`), `started`, `ended`, `counts`, `errors`, `stopped_by`,
    `report`.
  - `spend`: `spend_id` (integer primary key), `run_id`, `teacher_id`, `candidate_id`,
    `portrait_id`, `step`, `model`, `route` (`local` or `cloud`), `dollars` (0 for local),
    `worker_seconds`, `budget` (`trial`, `trial_examples`, `side_by_side`, `first_pass`,
    `regular`), `estimated`, `at`.
  - `jobs`: `job_id` (integer primary key), `kind`, `params`, `priority`, `status` (`queued`,
    `running`, `done`, `failed`), `worker`, `step`, `heartbeat_at`, `error`, `created`.
  - `step_cache`: `key` (primary key), `value`, `created`.
  - `packages`: `package` (the name `<portrait_id>-v<N>`, or the item id for an answer; unique),
    `kind` (`package` or `answer`), `teacher_id`, `portrait_id`, `item_id`, `supersedes`, `made`.
  - `trial_runs`: `trial_run_id` (TEXT primary key), `kind`, `label`, `started`, `ended`.
  - `trial_items`: `trial_item_id` (integer primary key), `trial_run_id` (references
    `trial_runs`), `kind`, `label`, `is_example`, `step`, `route`, `model`, `blend`, `scores`,
    `dollars`, `worker_seconds`, `created`.
  - `app_settings`: `key` (primary key), `value` (the migration may seed rows).
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pytest

TEACHER = "charles-fillmore"
PORTRAIT = "charles-fillmore-1"

# Rows in insertion order, so every reference points at a row already written.
# (table, lookup column or None for an integer primary key read back by rowid, row)
ROWS: list[tuple[str, str | None, dict]] = [
    (
        "teachers",
        "teacher_id",
        {
            "teacher_id": TEACHER,
            "name": "Charles Fillmore",
            "aliases": json.dumps(["Charles S. Fillmore"]),
            "born": 1854,
            "died": 1948,
            "wikidata_qid": "Q1065500",
            "lcnaf_id": "n50034567",
            "ids_from": "list",
            "dates_from": "wikidata_and_loc",
            "key_works": json.dumps(["Christian Healing", "Prosperity"]),
            "suggestion": json.dumps({}),
            "list_row": json.dumps({"row": 7, "commit": "abc123"}),
            "on_list": 1,
            "first_seen": "2026-12-01T02:00:00Z",
            "last_seen": "2026-12-09T02:00:00Z",
        },
    ),
    (
        "runs",
        None,
        {
            "kind": "run",
            "started_by": "schedule",
            "started": "2026-12-09T02:00:00Z",
            "ended": "2026-12-09T03:10:00Z",
            "counts": json.dumps({"teachers": 3}),
            "errors": json.dumps([]),
            "stopped_by": "night_cap",
            "report": json.dumps({"ok": True}),
        },
    ),
    (
        "photographs",
        "photograph_id",
        {
            "photograph_id": "charles-fillmore-ph1",
            "teacher_id": TEACHER,
            "set_aside_reason": "quality",
            "set_aside_at": "2026-12-09T02:30:00Z",
            "set_aside_run_id": 1,
            "created": "2026-12-09T02:05:00Z",
        },
    ),
    (
        "candidates",
        "candidate_id",
        {
            "candidate_id": "commons-12345",
            "teacher_id": TEACHER,
            "photograph_id": "charles-fillmore-ph1",
            "source": "commons",
            "source_id": "M12345",
            "item_url": "https://commons.wikimedia.org/wiki/File:Charles_Fillmore.jpg",
            "file_url": "https://upload.wikimedia.org/wikipedia/commons/a/ab/Charles_Fillmore.jpg",
            "title": "Charles Fillmore",
            "creator": "Unknown",
            "date": "c. 1910",
            "licence": "Public domain",
            "licence_kind": "public_domain",
            "licence_url": None,
            "licence_tier": 1,
            "credit": "Unknown photographer, public domain, via Wikimedia Commons",
            "matched_by": "wikidata_p18",
            "matched_to": "Q1065500",
            "match_evidence": "P18 of Q1065500",
            "rights_evidence": "{{PD-US-expired}}",
            "verdict": "tier1",
            "verdict_reason": "published before 1931",
            "raw_record": json.dumps({"pageid": 12345}),
            "preview_url": "https://upload.wikimedia.org/thumb/1280px-Charles_Fillmore.jpg",
            "preview_sha256": "a" * 64,
            "width": 2400,
            "height": 3000,
            "format": "jpeg",
            "sha256": "b" * 64,
            "dhash": "f0e1d2c3b4a59687",
            "features": b"\x00\x01\x02\xff",
            "precheck": json.dumps({"verdict": "pass"}),
            "outcome": "used",
            "outcome_reason": None,
            "first_seen": "2026-12-09T02:05:00Z",
            "last_checked": "2026-12-09T02:05:00Z",
        },
    ),
    (
        "portraits",
        "portrait_id",
        {
            "portrait_id": PORTRAIT,
            "teacher_id": TEACHER,
            "photograph_id": "charles-fillmore-ph1",
            "candidate_id": "commons-12345",
            "status": "waiting",
            "main": 0,
            "replaces": None,
            "replaced_by": None,
            "replaces_waiting": None,
            "request_id": None,
            "approx_date": json.dumps({"value": 1910, "precision": "circa", "from": "source"}),
            "best_known": json.dumps({"value": True, "from": "tool"}),
            "recipe_version": "0.5.0",
            "recipe_hash": "c" * 64,
            "attempt": 0,
            "enhanced_used": 1,
            "made_with": json.dumps({"enhance_route": "local"}),
            "checks": json.dumps([]),
            "created": "2026-12-09T02:40:00Z",
            "updated": "2026-12-09T02:40:00Z",
        },
    ),
    (
        "files",
        None,
        {
            "portrait_id": PORTRAIT,
            "kind": "white-1000",
            "key": f"portraits/{TEACHER}/{PORTRAIT}/white-1000.png",
            "bytes": 123456,
            "width": 1000,
            "height": 1000,
            "format": "png",
            "sha256": "d" * 64,
            "licence": "Public domain",
            "licence_kind": "public_domain",
            "licence_url": None,
            "credit": "adapted from: Unknown photographer, public domain",
            "created": "2026-12-09T02:40:00Z",
        },
    ),
    (
        "portrait_events",
        None,
        {
            "portrait_id": PORTRAIT,
            "event": "status",
            "detail": json.dumps({"to": "waiting"}),
            "actor": "tool",
            "at": "2026-12-09T02:41:00Z",
        },
    ),
    (
        "library_decisions",
        "decision_id",
        {
            "decision_id": "itm_0001",
            "portrait_id": PORTRAIT,
            "teacher_id": TEACHER,
            "kind": "turn_down",
            "reason": "quality",
            "note": "too soft",
            "field": None,
            "value": None,
            "decided_by": "admin-1",
            "payload": json.dumps({"id": "itm_0001"}),
            "status": "applied",
            "at": "2026-12-09T10:00:00Z",
            "received_at": "2026-12-09T11:00:00Z",
        },
    ),
    (
        "requests",
        "request_id",
        {
            "request_id": "itm_0002",
            "teacher_id": TEACHER,
            "portrait_id": PORTRAIT,
            "kind": "try_again",
            "note": "less grain",
            "link": None,
            "status": "queued",
            "refused_reason": None,
            "result_portrait_id": None,
            "payload": json.dumps({"id": "itm_0002"}),
            "received_at": "2026-12-09T11:00:00Z",
            "updated": "2026-12-09T11:00:00Z",
        },
    ),
    (
        "changes",
        None,
        {
            "kind": "published",
            "teacher_id": TEACHER,
            "portrait_id": PORTRAIT,
            "item_id": None,
            "at": "2026-12-09T02:42:00Z",
        },
    ),
    (
        "spend",
        None,
        {
            "run_id": 1,
            "teacher_id": TEACHER,
            "candidate_id": "commons-12345",
            "portrait_id": PORTRAIT,
            "step": "precheck",
            "model": "qwen3.8-27b",
            "route": "local",
            "dollars": 0.0,
            "worker_seconds": 12.5,
            "budget": "regular",
            "estimated": 0,
            "at": "2026-12-09T02:10:00Z",
        },
    ),
    (
        "jobs",
        None,
        {
            "kind": "teacher",
            "params": json.dumps({"teacher_id": TEACHER}),
            "priority": 0,
            "status": "queued",
            "worker": None,
            "step": None,
            "heartbeat_at": None,
            "error": None,
            "created": "2026-12-09T02:00:00Z",
        },
    ),
    (
        "step_cache",
        "key",
        {
            "key": "e" * 64,
            "value": json.dumps({"verdict": "pass"}),
            "created": "2026-12-09T02:10:00Z",
        },
    ),
    (
        "packages",
        "package",
        {
            "package": f"{PORTRAIT}-v1",
            "kind": "package",
            "teacher_id": TEACHER,
            "portrait_id": PORTRAIT,
            "item_id": None,
            "supersedes": None,
            "made": "2026-12-09T03:05:00Z",
        },
    ),
    (
        "trial_runs",
        "trial_run_id",
        {
            "trial_run_id": "trial-20261209-1",
            "kind": "trial",
            "label": "blend sweep",
            "started": "2026-12-09T04:00:00Z",
            "ended": None,
        },
    ),
    (
        "trial_items",
        None,
        {
            "trial_run_id": "trial-20261209-1",
            "kind": "draft",
            "label": "blend 0.5",
            "is_example": 1,
            "step": "enhance",
            "route": "cloud",
            "model": "google/gemini-3-pro-image",
            "blend": 0.5,
            "scores": json.dumps({"likeness": 4}),
            "dollars": 0.12,
            "worker_seconds": 0.0,
            "created": "2026-12-09T04:01:00Z",
        },
    ),
    ("app_settings", "key", {"key": "first_pass_state", "value": "not_started"}),
]

TABLES = [t for t, _, _ in ROWS]
ROW = {t: r for t, _, r in ROWS}


def _schema_dir() -> Path:
    import portraits.db

    return Path(portraits.db.__file__).parent / "schema"


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _insert(conn: sqlite3.Connection, table: str, row: dict) -> int:
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    verb = "INSERT OR REPLACE" if table == "app_settings" else "INSERT"
    cur = conn.execute(f"{verb} INTO {table} ({cols}) VALUES ({marks})", list(row.values()))
    conn.commit()
    return cur.lastrowid


def _schema_snapshot(conn: sqlite3.Connection) -> list[tuple]:
    return sorted(
        tuple(r)
        for r in conn.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
        ).fetchall()
    )


def test_f04_the_migrations_run_from_empty_and_every_table_records_and_reads_back(tmp_path):
    from portraits.db.store import migrate, open_db

    conn = open_db(tmp_path / "records.db")
    migrate(conn)

    missing_tables = [t for t in TABLES if not _columns(conn, t)]
    assert missing_tables == [], f"tables missing after migrate: {missing_tables}"

    for table, _, row in ROWS:
        missing = set(row) - _columns(conn, table)
        assert not missing, f"{table} lacks columns {sorted(missing)}"

    for table, key, row in ROWS:
        rowid = _insert(conn, table, row)
        if key is None:
            got = conn.execute(f"SELECT * FROM {table} WHERE rowid = ?", (rowid,)).fetchone()
        else:
            got = conn.execute(f"SELECT * FROM {table} WHERE {key} = ?", (row[key],)).fetchone()
        assert got is not None, f"{table}: the row didn't read back"
        for col, value in row.items():
            assert got[col] == value, f"{table}.{col}: wrote {value!r}, read {got[col]!r}"

    # The spend ledger takes every budget and both routes.
    for budget in ("trial", "trial_examples", "side_by_side", "first_pass", "regular"):
        for route, dollars in (("local", 0.0), ("cloud", 0.04)):
            _insert(
                conn,
                "spend",
                {
                    **ROW["spend"],
                    "budget": budget,
                    "route": route,
                    "dollars": dollars,
                    "estimated": 1,
                },
            )
    n = conn.execute("SELECT COUNT(*) FROM spend").fetchone()[0]
    assert n == 11


def test_f04_library_decisions_and_requests_keep_the_library_item_id_unique():
    from portraits.db.store import open_test_db

    conn = open_test_db()
    by_table = {t: (k, r) for t, k, r in ROWS}
    for table in ("teachers", "runs", "photographs", "candidates", "portraits"):
        _insert(conn, table, by_table[table][1])

    for table in ("library_decisions", "requests"):
        key, row = by_table[table]
        _insert(conn, table, row)
        with pytest.raises(sqlite3.IntegrityError):
            _insert(conn, table, {**row, "payload": json.dumps({"changed": True})})
        conn.rollback()
        count = conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE {key} = ?", (row[key],)
        ).fetchone()[0]
        assert count == 1

    # An item naming a portrait or teacher the tool doesn't know is still stored (IN-06, IN-08).
    _insert(
        conn,
        "library_decisions",
        {
            **by_table["library_decisions"][1],
            "decision_id": "itm_0099",
            "portrait_id": "nobody-known-7",
            "teacher_id": "nobody-known",
        },
    )
    _insert(
        conn,
        "requests",
        {
            **by_table["requests"][1],
            "request_id": "itm_0098",
            "portrait_id": "nobody-known-7",
            "teacher_id": "nobody-known",
        },
    )


def test_f04_migrate_run_a_second_time_changes_nothing_and_lists_each_file_once(tmp_path):
    from portraits.db.store import migrate, open_db

    conn = open_db(tmp_path / "again.db")
    migrate(conn)
    _insert(conn, "teachers", ROW["teachers"])
    before = _schema_snapshot(conn)

    migrate(conn)
    conn.close()
    conn = open_db(tmp_path / "again.db")
    migrate(conn)

    assert _schema_snapshot(conn) == before
    names = [r[0] for r in conn.execute("SELECT name FROM schema_migrations").fetchall()]
    files = sorted(p.name for p in _schema_dir().glob("*.sql"))
    assert sorted(names) == files
    assert len(names) == len(set(names))
    assert conn.execute("SELECT COUNT(*) FROM teachers").fetchone()[0] == 1


def test_f04_a_file_database_opens_in_wal_mode_with_foreign_keys_on(tmp_path):
    from portraits.db.store import migrate, open_db

    conn = open_db(tmp_path / "wal.db")
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] > 0

    migrate(conn)
    _insert(conn, "teachers", ROW["teachers"])
    row = conn.execute("SELECT name FROM teachers").fetchone()
    assert row["name"] == "Charles Fillmore"

    # Foreign keys are enforced: a file for a portrait that doesn't exist is refused.
    with pytest.raises(sqlite3.IntegrityError):
        _insert(conn, "files", {**ROW["files"], "portrait_id": "nobody-known-1"})
    conn.rollback()
    assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 0


def test_f04_open_test_db_is_migrated_in_memory_or_on_a_file(tmp_path):
    from portraits.db.store import open_test_db

    mem = open_test_db()
    assert _columns(mem, "jobs")
    assert mem.execute("PRAGMA foreign_keys").fetchone()[0] == 1

    path = tmp_path / "shared.db"
    a = open_test_db(path)
    b = open_test_db(path)
    _insert(a, "teachers", ROW["teachers"])
    assert b.execute("SELECT COUNT(*) FROM teachers").fetchone()[0] == 1
    assert path.exists()


_FORBIDDEN = re.compile(
    r"\bDROP\s+(TABLE|COLUMN|VIEW)\b|\bRENAME\b|\bALTER\s+TABLE\s+\S+\s+DROP\b",
    re.IGNORECASE,
)


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", " ", sql)


def test_f04_no_migration_file_drops_renames_or_rewrites_a_table_or_column():
    files = sorted(_schema_dir().glob("*.sql"))
    assert files, "no migration files found"
    assert files[0].name == "0001_init.sql"
    for f in files:
        assert re.fullmatch(r"[0-9]{4}_[a-z0-9_]+\.sql", f.name), f.name
        found = _FORBIDDEN.search(_strip_comments(f.read_text(encoding="utf-8")))
        assert found is None, f"{f.name} contains {found.group(0)!r}"
