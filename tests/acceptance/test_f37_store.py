"""F-37's acceptance tests: the archive file store (OUT-12).

Shapes this file fixes (the card's names, and the plainest choice where it is silent):

- Module `portraits.files` holds everything below.
- `ArchiveStore(root: Path)`. The root must already exist: a missing root raises
  `FileNotFoundError` at construction, with the root's path in the message, and the store never
  creates the root itself. The folders under the root are made as needed by `put`.
- `ArchiveStore.put(rel_path: str, data: bytes) -> FileFacts`. `FileFacts` has the attributes
  `sha256` (lower-case hex SHA-256 of `data`) and `bytes` (an int, `len(data)`).
  The write goes to a temporary file in the same folder as the final file, which is flushed and
  then moved into place by `os.replace(tmp, final)`, called through the `os` module at call time
  (`os.replace`, not `from os import replace`), so a test can make it fail. If the move fails,
  the error (an `OSError`) propagates, the temporary file is removed and nothing is left at the
  final path (for a replaceable file, the old one is left as it was).
- `ArchiveStore.get(rel_path: str) -> bytes`; a path in the layout that holds no file raises
  `FileNotFoundError`.
- `ArchiveStore.exists(rel_path: str) -> bool`.
- `ArchiveStore.path(rel_path: str) -> Path`: the absolute path of `rel_path` under the root.
- `ArchiveStore.check()`: writes and reads `System/.check` and touches nothing else; its return
  value isn't fixed here.
- `put`, `get`, `exists` and `path` all check `rel_path` against the layout first and raise
  `LayoutError` before anything touches the disk. Relative paths are `str`, `/`-separated.
- The layout (OUT-12), and nothing else:
    `portraits/<teacher_id>/<portrait_id>/<file>`
    `trial/<trial_run_id>/<file>`
    `Outgoing/<teacher_id>/<package>/<file>`
    `Outgoing/_answers/<item_id>.json`
    `System/<file>`
  with `teacher_id` matching `^[a-z0-9]+(-[a-z0-9]+)*$`, `portrait_id` the contract's
  `^[a-z0-9]+(-[a-z0-9]+)*-[0-9]+$`, `package` the contract's `<portrait_id>-v<N>`
  (`^[a-z0-9]+(-[a-z0-9]+)*-[0-9]+-v[1-9][0-9]*$`), `item_id` the outbox's
  `^[A-Za-z0-9_-]{1,100}$`, and `<file>` one path component (never empty, `.` or `..`, and
  without `/`, `\\` or a NUL). Nothing is ever written under `Shipping/` (whether the store may
  read there is the builder's choice; it isn't tested here).
- A path that passes through a symbolic link leading outside the root raises `LayoutError`, for
  `put` and for `get`, and nothing outside the root is written.
- Write once: a second `put` to an existing path raises `WriteOnceError` (whatever the bytes)
  and leaves the first file as it was; `portraits/<t>/<p>/record.json` and every `System/<file>`
  are replaced atomically instead.
- Sealed packages: once `Outgoing/<t>/<package>/manifest.json` exists, any further `put` into
  that folder raises `PackageSealedError` (for `manifest.json` itself, `PackageSealedError` or
  `WriteOnceError`), and nothing is written.
- No method of `ArchiveStore` deletes anything.
- Layout helpers, module-level functions that return the relative path as a `str` and raise
  `LayoutError` for an id or file name outside the patterns above:
  `portrait_path(teacher_id, portrait_id, file)`, `record_path(teacher_id, portrait_id)`,
  `trial_path(trial_run_id, file)` (`trial_run_id` an int, the `trial_runs` row id, or a
  string of letters, digits, `-` and `_`), `outgoing_path(teacher_id, package, file)`,
  `answer_path(item_id)` and `system_path(file)`.
- The root comes from settings: F-51's `paths(settings, environ).archive_root`.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from portraits.files import (
    ArchiveStore,
    LayoutError,
    PackageSealedError,
    WriteOnceError,
    answer_path,
    outgoing_path,
    portrait_path,
    record_path,
    system_path,
    trial_path,
)

T = "charles-fillmore"
P = "charles-fillmore-1"
PKG = "charles-fillmore-1-v1"
MAIN = f"portraits/{T}/{P}/white-1000.png"
DATA = bytes(range(256)) * 400


def _tree(root: Path) -> list[str]:
    """Every file, folder and link under root, as sorted relative paths."""
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    r = tmp_path / "archive"
    r.mkdir()
    return r


@pytest.fixture
def store(root: Path) -> ArchiveStore:
    return ArchiveStore(root)


# --- round trip ---------------------------------------------------------------------------


def test_f37_putting_and_getting_a_file_round_trips_its_bytes_and_put_returns_sha256_and_size(
    store, root
):
    facts = store.put(MAIN, DATA)
    assert facts.sha256 == hashlib.sha256(DATA).hexdigest()
    assert facts.bytes == len(DATA)
    assert store.get(MAIN) == DATA
    assert store.exists(MAIN) is True
    on_disk = root / "portraits" / T / P / "white-1000.png"
    assert on_disk.read_bytes() == DATA
    assert store.path(MAIN).resolve() == on_disk.resolve()
    assert hashlib.sha256(store.get(MAIN)).hexdigest() == facts.sha256
    # Only the file and its folders: no temporary file left beside it.
    assert _tree(root) == [
        "portraits",
        f"portraits/{T}",
        f"portraits/{T}/{P}",
        f"portraits/{T}/{P}/white-1000.png",
    ]


def test_f37_a_missing_file_is_not_found(store):
    assert store.exists(MAIN) is False
    with pytest.raises(FileNotFoundError):
        store.get(MAIN)


# --- the layout ---------------------------------------------------------------------------


def test_f37_paths_follow_the_layout_and_every_kind_is_accepted(store, root):
    good = [
        f"portraits/{T}/{P}/original.tif",
        f"portraits/{T}/{P}/record.json",
        "trial/7/board.json",
        "trial/side-by-side_3/result.json",
        f"Outgoing/{T}/{PKG}/white-500.png",
        f"Outgoing/{T}/charles-fillmore-1-v12/bw-500.png",
        "Outgoing/_answers/lib-out-000188.json",
        "Outgoing/_answers/A_b-9.json",
        "System/rights-log.csv",
        "System/portraits-2026-12-09.db",
    ]
    for rel in good:
        store.put(rel, rel.encode())
    for rel in good:
        assert store.get(rel) == rel.encode()
        assert (root / rel).read_bytes() == rel.encode()


def test_f37_the_layout_helpers_give_the_layouts_paths():
    assert portrait_path(T, P, "white-1000.png") == f"portraits/{T}/{P}/white-1000.png"
    assert record_path(T, P) == f"portraits/{T}/{P}/record.json"
    assert trial_path(7, "board.json") == "trial/7/board.json"
    assert trial_path("7", "board.json") == "trial/7/board.json"
    assert outgoing_path(T, "charles-fillmore-1-v2", "manifest.json") == (
        f"Outgoing/{T}/charles-fillmore-1-v2/manifest.json"
    )
    assert answer_path("lib-out-000188") == "Outgoing/_answers/lib-out-000188.json"
    assert system_path("rights-log.csv") == "System/rights-log.csv"


def test_f37_the_helpers_paths_are_accepted_by_the_store(store):
    for rel in (
        portrait_path(T, P, "mask.png"),
        record_path(T, P),
        trial_path(3, "board.json"),
        outgoing_path(T, PKG, "original.jpg"),
        answer_path("lib-out-1"),
        system_path("suggested-authors.csv"),
    ):
        store.put(rel, b"x")
        assert store.exists(rel)


BAD_TEACHERS = ["Charles-Fillmore", "charles_fillmore", "../x", "a/b", "", "..", "-a", "a b"]
BAD_PORTRAITS = ["charles-fillmore", "../charles-fillmore-1", "charles-fillmore-1/x", ""]
BAD_PACKAGES = [
    "charles-fillmore-1",
    "charles-fillmore-1-v0",
    "charles-fillmore-1-v01",
    "charles-fillmore-v1",
    "../charles-fillmore-1-v1",
    "",
]
BAD_ITEMS = ["lib.out", "a/b", "..", "", "x" * 101, "a\\b", "a b"]
BAD_FILES = ["a/b.png", "..", ".", "", "a\\b.png", "../record.json", "white.png\x00"]
BAD_TRIALS = ["../x", "a/b", "", "..", "a.b"]


def test_f37_the_helpers_refuse_ids_and_names_outside_the_patterns():
    for t in BAD_TEACHERS:
        with pytest.raises(LayoutError):
            portrait_path(t, P, "white-1000.png")
        with pytest.raises(LayoutError):
            record_path(t, P)
        with pytest.raises(LayoutError):
            outgoing_path(t, PKG, "white-1000.png")
    for p in BAD_PORTRAITS:
        with pytest.raises(LayoutError):
            portrait_path(T, p, "white-1000.png")
        with pytest.raises(LayoutError):
            record_path(T, p)
    for pkg in BAD_PACKAGES:
        with pytest.raises(LayoutError):
            outgoing_path(T, pkg, "white-1000.png")
    for item in BAD_ITEMS:
        with pytest.raises(LayoutError):
            answer_path(item)
    for f in BAD_FILES:
        with pytest.raises(LayoutError):
            portrait_path(T, P, f)
        with pytest.raises(LayoutError):
            trial_path(7, f)
        with pytest.raises(LayoutError):
            outgoing_path(T, PKG, f)
        with pytest.raises(LayoutError):
            system_path(f)
    for tr in BAD_TRIALS:
        with pytest.raises(LayoutError):
            trial_path(tr, "board.json")


SHIPPING = [
    "Shipping/x.json",
    f"Shipping/{T}/{PKG}/manifest.json",
    "Shipping/_answers/lib-out-1.json",
]

BAD_PATHS = [
    "/etc/passwd",
    "file.txt",
    "elsewhere/file.txt",
    "System",
    "System/",
    "System/sub/x.csv",
    "System/../Shipping/x.json",
    "system/rights-log.csv",
    f"portraits/{T}/white-1000.png",
    f"portraits/{T}/{P}/sub/white-1000.png",
    f"portraits/Charles-Fillmore/{P}/white-1000.png",
    f"portraits/{T}/charles-fillmore/white-1000.png",
    f"portraits/{T}/{P}/..",
    f"portraits/{T}/{P}/.",
    f"portraits/{T}/{P}/a\\b.png",
    f"portraits/{T}/{P}/white-1000.png\x00",
    f"portraits//{P}/white-1000.png",
    "portraits/../System/x.csv",
    f"portraits/{T}/../{T}/{P}/white-1000.png",
    f"portraits/{T}/{P}/../../../../outside.png",
    "trial/../x.json",
    "trial/7/sub/board.json",
    "trial/a.b/board.json",
    f"Outgoing/{T}/{P}/white-1000.png",
    f"Outgoing/{T}/charles-fillmore-1-v0/white-1000.png",
    f"Outgoing/{T}/{PKG}",
    f"Outgoing/{T}/{PKG}/sub/white-1000.png",
    f"outgoing/{T}/{PKG}/white-1000.png",
    "Outgoing/_answers/lib.out.json",
    "Outgoing/_answers/lib-out-000188.txt",
    "Outgoing/_answers/sub/lib-out-1.json",
    "Outgoing/_answers/.json",
]


def test_f37_any_other_path_absolute_path_or_bad_id_raises_layout_error_before_any_file_is_touched(
    store, root
):
    absolute_inside = str(root / "System" / "rights-log.csv")
    for rel in [*BAD_PATHS, absolute_inside]:
        with pytest.raises(LayoutError):
            store.put(rel, b"nope")
        with pytest.raises(LayoutError):
            store.get(rel)
        with pytest.raises(LayoutError):
            store.exists(rel)
        with pytest.raises(LayoutError):
            store.path(rel)
        assert _tree(root) == [], rel


def test_f37_the_store_never_writes_under_shipping(store, root):
    for rel in SHIPPING:
        with pytest.raises(LayoutError):
            store.put(rel, b"nope")
    assert _tree(root) == []


def test_f37_a_refused_path_writes_nothing_beside_existing_files(store, root):
    store.put(MAIN, DATA)
    before = _tree(root)
    for rel in [f"portraits/{T}/{P}/sub/x.png", f"portraits/{T}/{P}/..", *SHIPPING]:
        with pytest.raises(LayoutError):
            store.put(rel, b"nope")
    assert _tree(root) == before
    assert store.get(MAIN) == DATA


# --- symbolic links -----------------------------------------------------------------------


def test_f37_a_symbolic_link_inside_the_root_that_points_outside_it_is_refused(tmp_path, root):
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_bytes(b"outside the root")
    (root / "portraits").mkdir()
    (root / "portraits" / T).symlink_to(outside, target_is_directory=True)
    (root / "System").mkdir()
    (root / "System" / "rights-log.csv").symlink_to(secret)
    store = ArchiveStore(root)

    with pytest.raises(LayoutError):
        store.put(MAIN, DATA)
    with pytest.raises(LayoutError):
        store.get("System/rights-log.csv")
    with pytest.raises(LayoutError):
        store.put("System/rights-log.csv", b"replaced")

    assert sorted(p.name for p in outside.iterdir()) == ["secret.txt"]
    assert secret.read_bytes() == b"outside the root"
    assert (root / "System" / "rights-log.csv").is_symlink()


# --- atomic writes ------------------------------------------------------------------------


def _failing_move(m, calls: list):
    def fail(src, dst, *args, **kwargs):
        src, dst = Path(src), Path(dst)
        # The temporary file is written, flushed and in the final file's folder.
        calls.append((src.parent == dst.parent, src.read_bytes()))
        raise OSError("simulated failure while moving the file into place")

    m.setattr(os, "replace", fail)
    m.setattr(os, "rename", fail)
    m.setattr(os, "link", fail)


def test_f37_a_write_that_fails_part_way_leaves_no_file_at_the_final_path_and_no_temporary_file(
    store, root, monkeypatch
):
    calls: list = []
    with monkeypatch.context() as m:
        _failing_move(m, calls)
        with pytest.raises(OSError):
            store.put(MAIN, DATA)

    assert calls == [(True, DATA)], "the failure must come after the temporary file is written"
    assert not (root / MAIN).exists()
    folder = root / "portraits" / T / P
    assert not folder.exists() or list(folder.iterdir()) == []
    assert [p for p in root.rglob("*") if p.is_file()] == []
    assert store.exists(MAIN) is False
    # The path is still free: a later put succeeds.
    store.put(MAIN, DATA)
    assert store.get(MAIN) == DATA


def test_f37_a_failed_replace_of_record_json_leaves_the_old_record_and_no_temporary_file(
    store, root, monkeypatch
):
    rel = record_path(T, P)
    store.put(rel, b'{"v": 1}')
    calls: list = []
    with monkeypatch.context() as m:
        _failing_move(m, calls)
        with pytest.raises(OSError):
            store.put(rel, b'{"v": 2}')

    assert calls and calls[0] == (True, b'{"v": 2}')
    assert store.get(rel) == b'{"v": 1}'
    assert sorted(p.name for p in (root / "portraits" / T / P).iterdir()) == ["record.json"]


# --- write once ---------------------------------------------------------------------------


def test_f37_files_are_written_once_a_second_put_raises_write_once_error(store, root):
    once = [
        MAIN,
        f"portraits/{T}/{P}/original.tif",
        "trial/7/board.json",
        f"Outgoing/{T}/{PKG}/white-1000.png",
        "Outgoing/_answers/lib-out-000188.json",
    ]
    for rel in once:
        store.put(rel, b"first")
    before = _tree(root)
    for rel in once:
        with pytest.raises(WriteOnceError):
            store.put(rel, b"second")
        with pytest.raises(WriteOnceError):
            store.put(rel, b"first")
        assert store.get(rel) == b"first"
    assert _tree(root) == before


def test_f37_record_json_and_system_files_are_replaced_atomically(store, root):
    rec = record_path(T, P)
    sysfile = system_path("rights-log.csv")
    for rel in (rec, sysfile):
        store.put(rel, b"first")
        facts = store.put(rel, b"second, longer")
        assert facts.sha256 == hashlib.sha256(b"second, longer").hexdigest()
        assert facts.bytes == len(b"second, longer")
        assert store.get(rel) == b"second, longer"
    assert sorted(p.name for p in (root / "portraits" / T / P).iterdir()) == ["record.json"]
    assert sorted(p.name for p in (root / "System").iterdir()) == ["rights-log.csv"]


# --- sealed packages ----------------------------------------------------------------------


def test_f37_once_a_package_folder_holds_manifest_json_any_further_put_raises_package_sealed_error(
    store, root
):
    store.put(outgoing_path(T, PKG, "white-1000.png"), b"w")
    store.put(outgoing_path(T, PKG, "manifest.json"), b"{}")
    before = _tree(root)

    with pytest.raises(PackageSealedError):
        store.put(outgoing_path(T, PKG, "mask.png"), b"m")
    with pytest.raises((PackageSealedError, WriteOnceError)):
        store.put(outgoing_path(T, PKG, "manifest.json"), b'{"again": true}')

    assert _tree(root) == before
    assert store.get(outgoing_path(T, PKG, "manifest.json")) == b"{}"
    # The next version of the same portrait is a new, open folder.
    store.put(outgoing_path(T, "charles-fillmore-1-v2", "mask.png"), b"m")
    assert store.exists(outgoing_path(T, "charles-fillmore-1-v2", "mask.png"))


# --- the root -----------------------------------------------------------------------------


def test_f37_a_root_folder_that_does_not_exist_raises_naming_it(tmp_path):
    missing = tmp_path / "no-such-archive"
    with pytest.raises(FileNotFoundError) as err:
        ArchiveStore(missing)
    assert str(missing) in str(err.value)
    assert not missing.exists()


def test_f37_the_folders_under_the_root_are_made_as_needed(store, root):
    assert _tree(root) == []
    store.put(answer_path("lib-out-7"), b"{}")
    store.put(trial_path(2, "result.json"), b"{}")
    assert (root / "Outgoing" / "_answers").is_dir()
    assert (root / "trial" / "2").is_dir()
    assert store.get(answer_path("lib-out-7")) == b"{}"


def test_f37_the_root_comes_from_settings(tmp_path):
    from portraits.config import load_settings, paths

    chosen = tmp_path / "chosen-archive"
    chosen.mkdir()
    archive_root = paths(load_settings(), {"PORTRAITS_ARCHIVE": str(chosen)}).archive_root
    assert Path(archive_root) == chosen
    store = ArchiveStore(Path(archive_root))
    store.put(MAIN, DATA)
    assert (chosen / MAIN).read_bytes() == DATA


# --- check() ------------------------------------------------------------------------------


def test_f37_check_writes_and_reads_system_check_and_nothing_else(store, root):
    store.check()
    assert _tree(root) == ["System", "System/.check"]
    store.check()  # again: System/ files are replaceable
    assert _tree(root) == ["System", "System/.check"]
    assert store.exists("System/.check")


# --- no delete ----------------------------------------------------------------------------


def test_f37_the_store_has_no_delete_method():
    words = ("delete", "remove", "unlink", "rmdir", "rmtree", "purge", "prune", "erase", "trash")
    public = [n for n in dir(ArchiveStore) if not n.startswith("_")]
    for name in public:
        assert not any(w in name.lower() for w in words), name
    for name in ("delete", "remove", "unlink", "rm", "discard", "clear", "wipe"):
        assert not hasattr(ArchiveStore, name), name
