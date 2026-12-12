"""F-59's own unit tests: the run-lock probe reads the kernel's lock table and takes no lock."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path

from portraits.control import PROC_LOCKS, _lock_held
from portraits.pipeline.run import LOCK_FILE


def _key(path: Path) -> str:
    st = os.stat(path)
    return f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}:{st.st_ino}"


def _table(tmp_path: Path, *lines: str) -> Path:
    table = tmp_path / "locks"
    table.write_text("".join(f"{line}\n" for line in lines), encoding="ascii")
    return table


def test_f59_no_lock_file_is_not_running_and_nothing_is_made(tmp_path):
    assert _lock_held(tmp_path) is False
    assert list(tmp_path.iterdir()) == []


def test_f59_a_held_flock_is_found_and_a_free_one_is_not(tmp_path):
    lock = tmp_path / LOCK_FILE
    fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o640)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if PROC_LOCKS.is_file():
            assert _lock_held(tmp_path) is True
        fcntl.flock(fd, fcntl.LOCK_UN)
        assert _lock_held(tmp_path) is False
    finally:
        os.close(fd)


def test_f59_the_probe_never_blocks_a_run_starting(tmp_path):
    (tmp_path / LOCK_FILE).touch()
    for _ in range(50):
        assert _lock_held(tmp_path) is False
        fd = os.open(tmp_path / LOCK_FILE, os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # raises if the probe held a lock
        finally:
            os.close(fd)


def test_f59_only_an_exclusive_flock_on_the_same_file_counts(tmp_path):
    lock = tmp_path / LOCK_FILE
    lock.touch()
    key = _key(lock)
    held = _table(tmp_path, f"1: FLOCK  ADVISORY  WRITE 4242 {key} 0 EOF")
    assert _lock_held(tmp_path, held) is True
    for line in (
        f"1: FLOCK  ADVISORY  READ 4242 {key} 0 EOF",
        f"1: POSIX  ADVISORY  WRITE 4242 {key} 0 EOF",
        f"1: -> FLOCK  ADVISORY  WRITE 4243 {key} 0 EOF",
        "1: FLOCK  ADVISORY  WRITE 4242 fe:00:1 0 EOF",
        "garbage",
    ):
        assert _lock_held(tmp_path, _table(tmp_path, line)) is False, line


def test_f59_an_unreadable_lock_table_is_not_running(tmp_path):
    (tmp_path / LOCK_FILE).touch()
    assert _lock_held(tmp_path, tmp_path / "no-such-table") is False
