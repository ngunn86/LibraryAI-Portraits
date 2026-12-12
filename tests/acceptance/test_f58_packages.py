"""F-58 acceptance, part 1: delivery packages (OUT-15, OUT-11, OUT-07, D-13).

What it covers, one test per card check (atomicity and the validator are in
`test_f58_atomic.py`, answers in `test_f58_answers.py`, the command and `nightly()` in
`test_f58_command.py`):
- a published portrait becomes one package named `<portrait_id>-v1`, with the original and the
  four versions (and the optional files present), each file's SHA-256 and size in the manifest,
  and the folder passes F-03's `validate_package_folder`; a re-issue with a corrected record and
  the same files becomes `<portrait_id>-v2`, with `supersedes` naming `<portrait_id>-v1` (the
  card's main example);
- a package folder is never changed: running `deliver` again makes nothing new, and a file
  changed in an existing package is reported and left alone;
- a remake that replaced a waiting portrait carries `replaces_waiting`; an offer for an approved
  portrait carries `replaces`; no package carries both, and none carries a status or `main`;
- trial files, the owner's examples and failed portraits never become packages (D-13);
- the migration adds the columns F-04's `packages` table lacks, dropping and renaming none.

Shapes fixed here for all of F-58's tests (the card names the functions; where it's silent, the
plainest form):

`src/portraits/delivery/package.py`
- `make_packages(ctx) -> DeliverReport`: reads the `changes` rows (F-04) with `change_id` above
  the cursor, oldest first. The cursor is `app_settings` key `deliver_cursor`, holding the
  `change_id` of the last entry passed, as text (no row, or NULL, before the first). Kinds:
  - `published` (F-24, with `teacher_id` and `portrait_id`): `write_package(ctx, portrait_id)`;
  - `answered` (F-45, with `item_id`): `write_answer(ctx, item_id)`;
  - an entry naming no portrait, or a portrait that isn't deliverable (no `portraits` row, status
    `making` or `failed`), is skipped with a reason and passed; it makes nothing.
  Every run also checks the packages already sealed (each folder under `Outgoing/<teacher_id>/`
  holding a `manifest.json`, e.g. with F-03's `validate_package_folder`) and reports a file that
  no longer matches its manifest, changing nothing.
- `DeliverReport`: a dataclass with list fields (each entry a dict; `dataclasses.asdict` is the
  command's JSON `result`):
  - `made`: the package names made in this call (`<portrait_id>-v<N>`), in order;
  - `answers`: the item ids whose answer files were written in this call;
  - `skipped`: entries passed without making anything, each with `reason` and `portrait_id`
    (or `item_id` for an answer);
  - `failed`: manifests refused by the validator, each with `portrait_id`, `field` (a string
    naming the failing field, e.g. `teacher/wikidata_qid` or `teacher.wikidata_qid`) and
    `message`;
  - `changed`: sealed packages whose files no longer match, each with `package` (its name) and
    `problem` (a string naming the file).
- `write_package(ctx, portrait_id) -> Path`: the package folder's absolute path,
  `<ctx.store.root>/Outgoing/<teacher_id>/<portrait_id>-v<N>`.
  - Every file goes through `ctx.store.put` (F-37: a temporary name, then renamed), at the paths
    `files.outgoing_path(teacher_id, package, name)`; the portrait's files are copied byte for
    byte from `portraits/<teacher_id>/<portrait_id>/` (the names and roles of the `files` rows);
    `manifest.json` is put last, once `check_against_contract("manifest", ...)` passes.
  - The manifest: `contract` "nexus portraits package 1"; `package`; `made` (from `ctx.clock`);
    `supersedes`; `request_id` (the portrait's); `teacher` from the `teachers` row (`teacher_id`,
    `name`, `aliases` decoded from its JSON, `born`, `died`, `wikidata_qid`, `lcnaf_id`,
    `ids_from`, `dates_from`); `portrait`, `source` and `files` exactly as F-24's
    `portrait_record` gives them (its status, `main` and `replaced_by` left out).
  - Called again for a portrait whose latest sealed package already says the same (everything
    but `made`, `package` and `supersedes`): returns that package's folder and writes nothing.
  - A latest package folder without its manifest (a stop part-way) is finished, not replaced.
  - When the record has changed since the latest sealed package (a re-issue): the next version,
    `-v<N+1>`, with `supersedes` = `<portrait_id>-v<N>`.
  - A portrait that isn't deliverable (unknown, `making` or `failed`) raises `ValueError` and
    writes nothing.
- `write_answer(ctx, item_id) -> Path`: in `test_f58_answers.py`.
- Each package made adds one `packages` row: `package` (its name), `kind` `package`,
  `teacher_id`, `portrait_id`, `request_id`, `version` (N, an integer), `supersedes`, `made`, and
  `manifest_sha256` (the SHA-256 of `manifest.json`'s bytes as written).

`src/portraits/db/schema/0101_f58_packages.sql` adds to `packages` the columns `request_id`,
`version` and `manifest_sha256`.

Portraits are published with F-24's `publish_portrait` from F-24's fixtures
(`tests/fixtures/f24/`, read only) into a temporary store under `tmp_path`, with an in-memory
database and a fake clock. Nothing reaches the network.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f58" / "f58_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f58_helpers_packages", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()
TID = H.TID


def _make(ctx):
    from portraits.delivery.package import make_packages

    return make_packages(ctx)


def _write(ctx, pid):
    from portraits.delivery.package import write_package

    return write_package(ctx, pid)


def _validate(folder):
    from portraits.delivery.contract import validate_package_folder

    return validate_package_folder(folder)


def _record(ctx, pid):
    from portraits.pipeline.portrait import portrait_record

    return portrait_record(ctx.db, pid)


def _by_role(files):
    return {f["role"]: f for f in files}


def _package_row(db, package):
    db_row = db.execute("SELECT * FROM packages WHERE package = ?", (package,)).fetchone()
    assert db_row is not None, f"no packages row for {package}"
    return dict(db_row)


@pytest.fixture()
def ctx(tmp_path):
    c = H.make_ctx(tmp_path)
    H.add_teacher(c.db)
    return c


def test_f58_migration_adds_the_columns_packages_lacks(ctx):
    cols = {r[1] for r in ctx.db.execute("PRAGMA table_info(packages)")}
    # F-04's columns are all still there
    assert {"package", "kind", "teacher_id", "portrait_id", "item_id", "supersedes",
            "made"} <= cols
    assert {"request_id", "version", "manifest_sha256"} <= cols
    sql = (H.REPO / "src" / "portraits" / "db" / "schema" / "0101_f58_packages.sql").read_text()
    upper = sql.upper()
    assert "DROP " not in upper and "RENAME" not in upper


def test_f58_a_published_portrait_becomes_one_package_v1_and_a_reissue_becomes_v2(ctx):
    pid = H.publish(ctx)
    bare = H.publish(ctx, with_copy=False)  # no enhanced copy: the optional file is left out

    report = _make(ctx)
    assert list(report.made) == [f"{pid}-v1", f"{bare}-v1"]

    for p, roles in ((pid, set(H.REQUIRED) | set(H.OPTIONAL)),
                     (bare, set(H.REQUIRED) | {"original-view", "mask"})):
        package = f"{p}-v1"
        folder = H.package_dir(ctx, package)
        assert folder.is_dir()
        assert _validate(folder) == []
        m = H.manifest(ctx, package)
        rec = _record(ctx, p)
        assert m["contract"] == H.CONTRACT
        assert m["package"] == package
        assert m["supersedes"] is None
        assert m["request_id"] is None
        assert m["portrait"] == rec["portrait"]
        assert m["source"] == rec["source"]
        files = _by_role(m["files"])
        assert set(files) == roles
        assert files == _by_role(rec["files"])
        for role, f in files.items():
            on_disk = (folder / f["name"]).read_bytes()
            # byte for byte the portrait's own file, its SHA-256 and size in the manifest
            src = Path(ctx.store.root) / "portraits" / TID / p / f["name"]
            assert on_disk == src.read_bytes(), role
            assert f["sha256"] == hashlib.sha256(on_disk).hexdigest()
            assert f["bytes"] == len(on_disk)
        assert sorted(x.name for x in folder.iterdir()) == sorted(
            [f["name"] for f in m["files"]] + ["manifest.json"])
        t = m["teacher"]
        for key in ("teacher_id", "name", "born", "died", "wikidata_qid", "lcnaf_id",
                    "ids_from", "dates_from"):
            assert t[key] == H.TEACHER[key], key
        if "aliases" in t:
            assert t["aliases"] == H.TEACHER["aliases"]

        row = _package_row(ctx.db, package)
        assert row["kind"] == "package"
        assert row["teacher_id"] == TID and row["portrait_id"] == p
        assert row["version"] == 1 and row["supersedes"] is None
        manifest_bytes = (folder / "manifest.json").read_bytes()
        assert row["manifest_sha256"] == hashlib.sha256(manifest_bytes).hexdigest()

    v1 = H.snapshot(H.package_dir(ctx, f"{pid}-v1"))

    # A corrected record (the library's date carried forward), the same files: a re-issue.
    corrected = {"value": 1900, "precision": "year", "from": "library"}
    with ctx.db:
        ctx.db.execute("UPDATE portraits SET approx_date = ? WHERE portrait_id = ?",
                       (json.dumps(corrected), pid))
    folder2 = Path(_write(ctx, pid))
    assert folder2 == H.package_dir(ctx, f"{pid}-v2")
    assert _validate(folder2) == []
    m2 = H.manifest(ctx, f"{pid}-v2")
    assert m2["package"] == f"{pid}-v2"
    assert m2["supersedes"] == f"{pid}-v1"
    assert m2["portrait"]["approx_date"] == corrected
    assert [(f["role"], f["sha256"]) for f in sorted(m2["files"], key=lambda f: f["role"])] == [
        (f["role"], f["sha256"])
        for f in sorted(H.manifest(ctx, f"{pid}-v1")["files"], key=lambda f: f["role"])
    ]
    row2 = _package_row(ctx.db, f"{pid}-v2")
    assert row2["version"] == 2 and row2["supersedes"] == f"{pid}-v1"
    # the first version is untouched
    assert H.snapshot(H.package_dir(ctx, f"{pid}-v1")) == v1

    # asked again with nothing changed: the same folder, nothing new
    before = H.snapshot(H.outgoing(ctx))
    assert Path(_write(ctx, pid)) == folder2
    assert H.snapshot(H.outgoing(ctx)) == before
    assert not H.package_dir(ctx, f"{pid}-v3").exists()


def test_f58_a_package_folder_is_never_changed(ctx):
    pid = H.publish(ctx)
    first = _make(ctx)
    assert list(first.made) == [f"{pid}-v1"]
    rows = H.count(ctx.db, "SELECT count(*) FROM packages")
    cur = H.cursor(ctx.db)
    before = H.snapshot(H.outgoing(ctx))

    # running deliver again makes nothing new
    again = _make(ctx)
    assert list(again.made) == [] and list(again.answers) == []
    assert list(again.changed) == []
    assert H.snapshot(H.outgoing(ctx)) == before
    assert H.count(ctx.db, "SELECT count(*) FROM packages") == rows
    assert H.cursor(ctx.db) == cur

    # a file changed in an existing package is reported and left alone
    folder = H.package_dir(ctx, f"{pid}-v1")
    tampered = folder / "white-500.png"
    tampered.write_bytes(b"not the portrait any more")
    changed_before = H.snapshot(H.outgoing(ctx))
    report = _make(ctx)
    assert list(report.made) == []
    hits = [e for e in report.changed
            if H.get(e, "package") == f"{pid}-v1" and "white-500.png" in H.get(e, "problem")]
    assert hits, report.changed
    assert tampered.read_bytes() == b"not the portrait any more"
    assert H.snapshot(H.outgoing(ctx)) == changed_before
    assert not H.package_dir(ctx, f"{pid}-v2").exists()
    assert H.count(ctx.db, "SELECT count(*) FROM packages") == rows


def test_f58_replaces_waiting_and_replaces_never_both_and_no_status_or_main(ctx):
    waiting = H.publish(ctx)
    remake = H.publish(ctx, replaces_waiting=waiting, attempt=2)
    approved = H.publish(ctx)
    with ctx.db:
        ctx.db.execute("UPDATE portraits SET status = 'approved', main = 1 WHERE portrait_id = ?",
                       (approved,))
    offer = H.publish(ctx, replaces=approved)
    both = H.publish(ctx)
    with ctx.db:  # a record carrying both can't be packaged: the contract refuses it
        ctx.db.execute(
            "UPDATE portraits SET replaces = ?, replaces_waiting = ? WHERE portrait_id = ?",
            (approved, waiting, both))

    report = _make(ctx)
    assert list(report.made) == [f"{waiting}-v1", f"{remake}-v1", f"{approved}-v1",
                                 f"{offer}-v1"]

    m = H.manifest(ctx, f"{remake}-v1")
    assert m["portrait"]["replaces_waiting"] == waiting
    assert m["portrait"]["replaces"] is None
    m = H.manifest(ctx, f"{offer}-v1")
    assert m["portrait"]["replaces"] == approved
    assert m["portrait"]["replaces_waiting"] is None

    assert not (H.package_dir(ctx, f"{both}-v1") / "manifest.json").exists()
    assert [H.get(e, "portrait_id") for e in report.failed] == [both]

    for folder in sorted((H.outgoing(ctx) / TID).iterdir()):
        mf = folder / "manifest.json"
        if not mf.exists():
            continue
        doc = json.loads(mf.read_text(encoding="utf-8"))
        p = doc["portrait"]
        assert p["replaces"] is None or p["replaces_waiting"] is None
        keys = H.keys_anywhere(doc)
        assert "status" not in keys and "main" not in keys and "replaced_by" not in keys
    # the approved portrait's package says nothing of its approval or of main
    assert "approved" not in (H.package_dir(ctx, f"{approved}-v1") / "manifest.json").read_text()


def test_f58_trial_files_examples_and_failed_portraits_never_become_packages(ctx):
    # the trial (TRI-09): its rows and files, an owner's example among them
    with ctx.db:
        ctx.db.execute("INSERT INTO trial_runs (trial_run_id, label, started) VALUES (?, ?, ?)",
                       ("tr-1", "trial", "2026-12-08T01:00:00.000000Z"))
        ctx.db.executemany(
            "INSERT INTO trial_items (trial_run_id, kind, label, is_example) VALUES (?, ?, ?, ?)",
            [("tr-1", "draft", f"{TID}-trial", 0), ("tr-1", "draft", "example-fillmore", 1)])
    ctx.store.put("trial/tr-1/white-1000.png", H.F24.original_bytes())
    ctx.store.put("trial/tr-1/example-fillmore.png", H.F24.original_bytes())

    failed = H.publish_failed(ctx)
    with ctx.db:  # an id reserved by a publish that stopped part-way (F-24's gotcha)
        ctx.db.execute(
            "INSERT INTO portraits (portrait_id, teacher_id, status, attempt) "
            "VALUES (?, ?, 'making', 1)", (f"{TID}-90", TID))
    good = H.publish(ctx)
    # entries that should never exist, naming the undeliverable ones
    H.add_change(ctx.db, "published", portrait_id=failed)
    H.add_change(ctx.db, "published", portrait_id=f"{TID}-90")
    H.add_change(ctx.db, "published", portrait_id=f"{TID}-999")  # no such portrait (a trial label)
    last = H.add_change(ctx.db, "published", portrait_id=None)

    report = _make(ctx)
    assert list(report.made) == [f"{good}-v1"]
    skipped = {H.get(e, "portrait_id") for e in report.skipped}
    assert {failed, f"{TID}-90", f"{TID}-999"} <= skipped
    assert H.cursor(ctx.db) == last

    folders = sorted(p.name for p in (H.outgoing(ctx) / TID).iterdir())
    assert folders == [f"{good}-v1"]
    assert sorted(p.name for p in H.outgoing(ctx).iterdir()) == [TID]
    assert H.count(ctx.db, "SELECT count(*) FROM packages") == 1

    before = H.snapshot(H.outgoing(ctx))
    for pid in (failed, f"{TID}-90", f"{TID}-999"):
        with pytest.raises(ValueError):
            _write(ctx, pid)
    assert H.snapshot(H.outgoing(ctx)) == before
    assert H.count(ctx.db, "SELECT count(*) FROM packages") == 1
