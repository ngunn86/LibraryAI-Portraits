"""The archive file store: the tool's files under one root, in OUT-12's layout, written once."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

# the contracts' id patterns (portraits-package.schema.json, portraits-outbox.schema.json)
TEACHER_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
PORTRAIT_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*-[0-9]+")
PACKAGE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*-[0-9]+-v[1-9][0-9]*")
ITEM_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
TRIAL_RUN_ID = re.compile(r"[A-Za-z0-9_-]+")

ANSWERS = "_answers"
RECORD = "record.json"
MANIFEST = "manifest.json"
CHECK_FILE = ".check"
REPORTS = "reports"
FILE_MODE = 0o640  # owner read/write, group read: library-ship and hermes-app read by group (D-80)
FOLDER_MODE = 0o750  # new folders: the group can traverse them, whatever the umask (Neon R2-5)


class ArchiveError(Exception):
    """A refusal by the archive store."""


class LayoutError(ArchiveError, ValueError):
    """A path or id outside OUT-12's layout, or a path that leaves the root."""


class WriteOnceError(ArchiveError):
    """A put to a file that already exists and isn't replaceable."""


class PackageSealedError(ArchiveError):
    """A put into a package folder that already holds its manifest (OUT-15)."""


@dataclass(frozen=True)
class FileFacts:
    """What `put` wrote: the SHA-256 (lower-case hex) and the size in bytes."""

    sha256: str
    bytes: int


# --- the layout ---------------------------------------------------------------------------


def _id(value: str, pattern: re.Pattern[str], what: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise LayoutError(f"not a valid {what}: {value!r}")
    return value


def _file(name: str) -> str:
    """One path component: never empty, `.` or `..`, and no separator or control character."""
    if (
        not isinstance(name, str)
        or name in ("", ".", "..")
        or "/" in name
        or "\\" in name
        or any(ord(c) < 0x20 or ord(c) == 0x7F for c in name)
    ):
        raise LayoutError(f"not a valid file name: {name!r}")
    return name


def _of_teacher(teacher_id: str, value: str, tail: str, what: str) -> None:
    """A portrait id is `<teacher_id>-<n>` and a package `<teacher_id>-<n>-v<N>` (the contract)."""
    if not re.fullmatch(re.escape(teacher_id) + tail, value):
        raise LayoutError(f"{what} {value!r} is not of teacher {teacher_id!r}")


def _trial_id(value: int | str) -> str:
    if isinstance(value, bool):
        raise LayoutError(f"not a valid trial run id: {value!r}")
    if isinstance(value, int):
        if value < 0:
            raise LayoutError(f"not a valid trial run id: {value!r}")
        return str(value)
    return _id(value, TRIAL_RUN_ID, "trial run id")


def portrait_path(teacher_id: str, portrait_id: str, file: str) -> str:
    """`portraits/<teacher_id>/<portrait_id>/<file>`."""
    t = _id(teacher_id, TEACHER_ID, "teacher id")
    p = _id(portrait_id, PORTRAIT_ID, "portrait id")
    _of_teacher(t, p, r"-[0-9]+", "portrait id")
    return f"portraits/{t}/{p}/{_file(file)}"


def record_path(teacher_id: str, portrait_id: str) -> str:
    """The portrait's `record.json`, beside its files."""
    return portrait_path(teacher_id, portrait_id, RECORD)


def trial_path(trial_run_id: int | str, file: str) -> str:
    """`trial/<trial_run_id>/<file>`."""
    return f"trial/{_trial_id(trial_run_id)}/{_file(file)}"


def outgoing_path(teacher_id: str, package: str, file: str) -> str:
    """`Outgoing/<teacher_id>/<portrait_id>-v<N>/<file>`: a file of one delivery package."""
    t = _id(teacher_id, TEACHER_ID, "teacher id")
    pkg = _id(package, PACKAGE, "package name")
    _of_teacher(t, pkg, r"-[0-9]+-v[1-9][0-9]*", "package name")
    return f"Outgoing/{t}/{pkg}/{_file(file)}"


def answer_path(item_id: str) -> str:
    """`Outgoing/_answers/<item_id>.json`: the answer to one outbox item."""
    return f"Outgoing/{ANSWERS}/{_id(item_id, ITEM_ID, 'outbox item id')}.json"


def system_path(file: str) -> str:
    """`System/<file>`."""
    return f"System/{_file(file)}"


def report_path(file: str) -> str:
    """`System/reports/<file>`: one run report (OUT-06)."""
    return f"System/{REPORTS}/{_file(file)}"


def _parse(rel_path: str) -> list[str]:
    """The path's parts, checked against the layout; raises LayoutError for anything else."""
    if not isinstance(rel_path, str):
        raise LayoutError(f"not a relative path string: {rel_path!r}")
    parts = rel_path.split("/")
    match parts:
        case ["portraits", t, p, f]:
            ok = portrait_path(t, p, f)
        case ["trial", r, f]:
            ok = trial_path(r, f)
        case ["Outgoing", "_answers", name] if name.endswith(".json"):
            ok = answer_path(name[: -len(".json")])
        case ["Outgoing", t, pkg, f]:
            ok = outgoing_path(t, pkg, f)
        case ["System", "reports", f]:
            ok = report_path(f)
        case ["System", f]:
            ok = system_path(f)
        case _:
            raise LayoutError(f"path outside the archive's layout: {rel_path!r}")
    if ok != rel_path:  # belt and braces: the helpers rebuild the same path
        raise LayoutError(f"path outside the archive's layout: {rel_path!r}")
    return parts


def _replaceable(parts: list[str]) -> bool:
    """`record.json` and System files are rewritten in place; everything else is written once."""
    return parts[0] == "System" or (parts[0] == "portraits" and parts[3] == RECORD)


# --- the store ----------------------------------------------------------------------------


class ArchiveStore:
    """Puts and gets files under the archive root; never deletes, never writes under Shipping/."""

    def __init__(self, root: Path) -> None:
        root = Path(root)
        if not root.exists():
            raise FileNotFoundError(f"archive root does not exist: {root}")
        if not root.is_dir():
            raise NotADirectoryError(f"archive root is not a folder: {root}")
        self._root = root.absolute()
        self._real_root = root.resolve(strict=True)

    @property
    def root(self) -> Path:
        return self._root

    def _locate(self, rel_path: str) -> tuple[list[str], Path]:
        """Check the layout, then that no link leads the path anywhere else."""
        parts = _parse(rel_path)
        full = self._root.joinpath(*parts)
        if full.resolve(strict=False) != self._real_root.joinpath(*parts):
            raise LayoutError(f"path passes through a symbolic link: {rel_path!r}")
        return parts, full

    def path(self, rel_path: str) -> Path:
        """The absolute path of `rel_path` under the root."""
        return self._locate(rel_path)[1]

    def exists(self, rel_path: str) -> bool:
        return self._locate(rel_path)[1].is_file()

    def get(self, rel_path: str) -> bytes:
        return self._locate(rel_path)[1].read_bytes()

    def put(self, rel_path: str, data: bytes) -> FileFacts:
        """Write `data` atomically: a temporary file in the same folder, flushed, then renamed."""
        parts, full = self._locate(rel_path)
        if (
            parts[0] == "Outgoing"
            and parts[1] != ANSWERS
            and os.path.lexists(full.parent / MANIFEST)
        ):
            raise PackageSealedError(f"package already sealed by its manifest: {rel_path!r}")
        if not _replaceable(parts) and os.path.lexists(full):
            raise WriteOnceError(f"file already written: {rel_path!r}")

        make_folders(full.parent)
        fd, tmp_name = tempfile.mkstemp(dir=full.parent, prefix=f".{full.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            # mkstemp makes 0600; set the mode before the rename so no 0600 file ever lands
            os.chmod(tmp_name, FILE_MODE)
            os.replace(tmp_name, full)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass
            raise
        _sync_folder(full.parent)
        return FileFacts(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))

    def check(self) -> bool:
        """Write and read back `System/.check` (for `doctor`); raises if the drive misbehaves."""
        rel = system_path(CHECK_FILE)
        payload = os.urandom(16).hex().encode()
        self.put(rel, payload)
        if self.get(rel) != payload:
            raise OSError(f"archive check file read back different bytes: {self.path(rel)}")
        return True


def make_folders(folder: Path) -> None:
    """Make `folder` and any missing parents, each new one `FOLDER_MODE` whatever the umask.

    Folders that already exist keep their mode; only the levels made here are set.
    """
    missing: list[Path] = []
    level = folder
    while not level.exists():
        missing.append(level)
        if level.parent == level:
            break
        level = level.parent
    for new in reversed(missing):
        try:
            new.mkdir()
        except FileExistsError:
            # Another writer made it meanwhile; its maker sets its mode.
            continue
        os.chmod(new, FOLDER_MODE)
    if not folder.is_dir():
        raise NotADirectoryError(f"not a folder: {folder}")


def _sync_folder(folder: Path) -> None:
    """Flush the folder's entry for the renamed file to disk, where the platform allows it."""
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def temp_archive_store(base: Path) -> ArchiveStore:
    """A store on a fresh `archive/` folder under `base` (for tests, e.g. pytest's tmp_path)."""
    root = Path(base) / "archive"
    root.mkdir(parents=True, exist_ok=True)
    return ArchiveStore(root)
