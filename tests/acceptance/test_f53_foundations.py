"""F-53 gate tests, part 1: Phase 1's foundations hold together, offline, in one temporary folder.

The card's check: "in one test, on a temporary folder: settings load, a file database migrates,
a job is queued, claimed and finished, a file is put and read in the archive store, the database
is copied into `System/` with `backup_db`, and a sample package folder validates".

It uses only what Phase 1's cards built, under the names they fixed:

- F-51 `portraits.config`: `load_settings()`, `paths(settings)` (the test's folder, through the
  `PORTRAITS_DB` / `PORTRAITS_ARCHIVE` / `PORTRAITS_WORK` variables the shared conftest sets),
  `read_env()` (through `PORTRAITS_ENV_FILE`) and `user_agent(settings, env)`;
- F-04 `portraits.db.store`: `open_db`, `migrate`, `backup_db`; `portraits.db.queue`: `enqueue`,
  `claim`, `finish`; `portraits.context.FakeClock`;
- F-37 `portraits.files`: `ArchiveStore`, `portrait_path`, `outgoing_path`, `system_path`;
- F-03 `portraits.delivery.contract.validate_package_folder`.

The database copy is named as the architecture says (`System/portraits-<date>.db`, the date from
the fake clock). The sample package is built here from the contract's own sample
(`brain/contracts/portraits-package.sample.json`, `packages[0]`, read in place), with small files
whose `sha256` and `bytes` are rewritten to fit, and is written through the archive store into
`Outgoing/<teacher_id>/<package>/`, its manifest last (OUT-15), so the store's layout and the
contract's folder check are proved to agree.

A fake secret (built at run time) sits in the test's secrets file throughout; afterwards no file
the run wrote (the database, its copy, the archive) holds it.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PACKAGE_SAMPLE = REPO / "brain" / "contracts" / "portraits-package.sample.json"


def fake_key() -> str:
    """The fake portraits key this file uses (built at run time; F-53's secrets scan knows it)."""
    return "-".join(["f53", "gate", "portraits", "key", "9k2w"])


def test_f53_the_foundations_hold_together_on_a_temporary_folder(tmp_path, monkeypatch):
    from portraits.config import load_settings, paths, read_env, user_agent
    from portraits.context import FakeClock
    from portraits.db.queue import claim, enqueue, finish
    from portraits.db.store import backup_db, migrate, open_db
    from portraits.delivery.contract import validate_package_folder
    from portraits.files import ArchiveStore, outgoing_path, portrait_path, system_path

    # --- settings load, with the test's secrets file and the test's folders ------------------
    env_file = tmp_path / "env"
    env_file.write_text(
        f"LIBRARY_PORTRAITS_KEY={fake_key()}\nUSER_AGENT_CONTACT=f53-gate@example.invalid\n",
        encoding="utf-8",
    )
    env_file.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))

    settings = load_settings()
    env = read_env()
    assert env.get("LIBRARY_PORTRAITS_KEY") == fake_key()
    assert "f53-gate@example.invalid" in user_agent(settings, env)
    assert fake_key() not in repr(settings) + str(settings.as_dict()) + repr(env)

    where = paths(settings)
    for p in (where.db, where.archive_root, where.work_dir):
        assert p.is_relative_to(tmp_path), p

    clock = FakeClock()

    # --- a file database migrates --------------------------------------------------------------
    conn = open_db(where.db)
    try:
        applied = migrate(conn)
        assert applied and applied == sorted(applied)
        assert migrate(conn) == []  # a second run applies nothing
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert where.db.is_file()

        # --- a job is queued, claimed and finished --------------------------------------------
        job_id = enqueue(conn, "teacher", {"teacher_id": "charles-fillmore"}, now=clock.now())
        job = claim(conn, "f53-worker", now=clock.now())
        assert job is not None and job.id == job_id
        assert job.params == {"teacher_id": "charles-fillmore"}
        assert claim(conn, "f53-other", now=clock.now()) is None  # nothing else queued
        assert finish(conn, job_id, worker="f53-worker") is True
        row = conn.execute("SELECT status, worker FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        assert (row["status"], row["worker"]) == ("done", "f53-worker")

        # --- a file is put and read in the archive store ---------------------------------------
        where.archive_root.mkdir(parents=True, exist_ok=True)
        store = ArchiveStore(where.archive_root)
        image = b"\x89PNG\r\n\x1a\n F-53 gate portrait bytes"
        rel = portrait_path("charles-fillmore", "charles-fillmore-1", "white-1000.png")
        facts = store.put(rel, image)
        assert facts.sha256 == hashlib.sha256(image).hexdigest()
        assert facts.bytes == len(image)
        assert store.exists(rel)
        assert store.get(rel) == image
        assert store.path(rel) == where.archive_root.absolute() / rel

        # --- the database is copied into System/ with backup_db --------------------------------
        copy_rel = system_path(f"portraits-{clock.now():%Y-%m-%d}.db")
        dest = store.path(copy_rel)
        # backup_db writes beside its destination; nothing in Phase 1 makes System/ (F-25's
        # nightly will), so the gate makes it, as the nightly step must.
        dest.parent.mkdir(parents=True, exist_ok=True)
        assert backup_db(conn, dest) == dest
    finally:
        conn.close()

    assert store.exists(copy_rel)
    assert store.get(copy_rel).startswith(b"SQLite format 3\x00")
    copied = sqlite3.connect(f"file:{dest}?mode=ro", uri=True)
    try:
        assert copied.execute("SELECT status FROM jobs WHERE job_id = ?", (job_id,)).fetchone() == (
            "done",
        )
        names = [r[0] for r in copied.execute("SELECT name FROM schema_migrations ORDER BY name")]
        assert names == applied
    finally:
        copied.close()

    # --- a sample package folder validates -------------------------------------------------------
    manifest = copy.deepcopy(json.loads(PACKAGE_SAMPLE.read_text(encoding="utf-8"))["packages"][0])
    teacher_id = manifest["teacher"]["teacher_id"]
    package = manifest["package"]
    contents = {}
    for i, entry in enumerate(manifest["files"]):
        data = f"F-53 gate content of {entry['name']}\n".encode() * (i + 1)
        entry["sha256"] = hashlib.sha256(data).hexdigest()
        entry["bytes"] = len(data)
        contents[entry["name"]] = data
    for name, data in contents.items():
        store.put(outgoing_path(teacher_id, package, name), data)
    manifest_rel = outgoing_path(teacher_id, package, "manifest.json")
    store.put(manifest_rel, json.dumps(manifest, indent=2).encode("utf-8"))

    folder = store.path(manifest_rel).parent
    assert folder == where.archive_root.absolute() / "Outgoing" / teacher_id / package
    assert validate_package_folder(folder) == []

    # --- no secret anywhere the run wrote ------------------------------------------------------
    key = fake_key().encode()
    written = [f for f in tmp_path.rglob("*") if f.is_file() and f != env_file]
    assert any(f.name.endswith(".db") for f in written)
    leaks = [str(f) for f in written if key in f.read_bytes()]
    assert leaks == []
