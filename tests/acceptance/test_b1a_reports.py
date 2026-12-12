"""B1a's regression tests for Neon 1.2: run reports go in `System/reports/<file>` (OUT-06).

Neon's finding 1.2 (phases-1-4-gemini.md; accepted in the triage: "`report_path()` and the parse
case"): OUT-06 writes each run's JSON and plain-text reports to
`/archive/portraits/System/reports/`, but `files.py`'s `_file()` forbids `/` and `_parse()` only
matches `System/<file>`, so every `System/reports/<name>` path raises `LayoutError`.

Shapes this file fixes:

- `portraits.files.report_path(file: str) -> str` returns `"System/reports/<file>"`, with
  `<file>` checked as one path component like every other helper's (never empty, `.` or `..`,
  no `/`, `\\` or control character); a bad name raises `LayoutError`.
- The layout gains exactly one entry, `System/reports/<file>`: `put`, `get`, `exists` and `path`
  accept it, and the store makes the `reports/` folder as needed.
- Report files are replaceable, as every `System/` file is: a second `put` replaces the first
  atomically (no `WriteOnceError`).
- Nothing else under `System/` gains a level: `System/<other>/<file>`, deeper paths under
  `System/reports/`, and an empty name stay refused with `LayoutError`, writing nothing.
- A `System/reports` that is a symbolic link leading outside the root is refused with
  `LayoutError` and nothing is written outside (F-37's link rule, applied to the new entry).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from portraits.files import ArchiveStore, LayoutError

JSON_REPORT = "System/reports/run-12.json"
TEXT_REPORT = "System/reports/run-12.txt"


def _tree(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    r = tmp_path / "archive"
    r.mkdir()
    return r


@pytest.fixture
def store(root: Path) -> ArchiveStore:
    return ArchiveStore(root)


def test_b1a_report_path_names_a_file_in_system_reports():
    """Neon 1.2: `report_path(file)` returns `System/reports/<file>`."""
    from portraits.files import report_path

    assert report_path("run-12.json") == JSON_REPORT
    assert report_path("run-12.txt") == TEXT_REPORT


@pytest.mark.parametrize("bad", ["", ".", "..", "a/b.json", "a\\b.json", "run\x00.json", "r\n.txt"])
def test_b1a_report_path_refuses_a_name_that_is_not_one_component(bad):
    """Neon 1.2: `report_path` checks its file name like the other layout helpers."""
    from portraits.files import report_path

    with pytest.raises(LayoutError):
        report_path(bad)


def test_b1a_the_store_writes_and_reads_run_reports_in_system_reports(store, root):
    """Neon 1.2: the parse case accepts `System/reports/<file>` for put, get, exists and path."""
    store.put(JSON_REPORT, b'{"run_id": 12}')
    store.put(TEXT_REPORT, b"Run 12: nothing to do.\n")
    assert store.exists(JSON_REPORT) is True
    assert store.get(JSON_REPORT) == b'{"run_id": 12}'
    assert store.get(TEXT_REPORT) == b"Run 12: nothing to do.\n"
    on_disk = root / "System" / "reports" / "run-12.txt"
    assert store.path(TEXT_REPORT).resolve() == on_disk.resolve()
    assert _tree(root) == [
        "System",
        "System/reports",
        "System/reports/run-12.json",
        "System/reports/run-12.txt",
    ]


def test_b1a_a_run_report_is_replaceable_like_every_system_file(store):
    """Neon 1.2: `System/reports/` files are System files, rewritten in place."""
    store.put(JSON_REPORT, b'{"run_id": 12, "done": false}')
    store.put(JSON_REPORT, b'{"run_id": 12, "done": true}')
    assert store.get(JSON_REPORT) == b'{"run_id": 12, "done": true}'


@pytest.mark.parametrize(
    "bad",
    [
        "System/reports/",
        "System/reports/sub/run-12.json",
        "System/reports/..",
        "System/reports/../rights-log.csv",
        "System/report/run-12.json",
        "System/Reports/run-12.json",
        "System/other/run-12.json",
    ],
)
def test_b1a_only_system_reports_gains_a_level(store, root, bad):
    """Neon 1.2: the new entry is exactly `System/reports/<file>`; nothing else under System/."""
    store.put(JSON_REPORT, b"{}")  # the real entry works (fails today: refused)
    before = _tree(root)
    with pytest.raises(LayoutError):
        store.put(bad, b"x")
    assert _tree(root) == before


def test_b1a_a_linked_reports_folder_leading_outside_is_refused(tmp_path):
    """Neon 1.2: a `System/reports` link out of the root is refused; the real folder works."""
    good_root = tmp_path / "good"
    good_root.mkdir()
    ArchiveStore(good_root).put(JSON_REPORT, b"{}")  # fails today: refused
    assert (good_root / "System" / "reports" / "run-12.json").read_bytes() == b"{}"

    root = tmp_path / "archive"
    (root / "System").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "System" / "reports").symlink_to(outside, target_is_directory=True)
    store = ArchiveStore(root)
    with pytest.raises(LayoutError):
        store.put(JSON_REPORT, b"{}")
    assert list(outside.iterdir()) == []
