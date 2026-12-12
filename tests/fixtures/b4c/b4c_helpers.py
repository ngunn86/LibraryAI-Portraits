"""Helpers for batch B4c's regression tests (Neon 4.4, 4.7, 4.8 and F-62). Nothing here is product
code, and nothing here writes outside the test's own folder.

- F-17's, F-18's and F-21's helpers, loaded read-only (F-17's under the name its own tests use).
- `proxied(settings, **changes)`: F-17's `SettingsProxy` over real settings, for a workstation's
  settings that F-51 (and B1c's family check) would refuse at load, such as a cloud draft-check
  model of the edit model's family. Only the model side is under test there (Neon 4.4).
- `add_teachers(db)`: F-18's teachers plus two with an accent and a short name.
- `Item`/`item`: a same-photo pair item (`image`, `preview_sha256`), as F-43's tests make them.
- `installed_copy(dest)`: what a normal (non-editable) install of the package would hold, built
  from `pyproject.toml`'s package data: every `.py` file of `src/portraits` and every file one
  of `[tool.setuptools.package-data]`'s globs matches, copied under `dest/portraits`. Nothing of
  the checkout outside `src/portraits` comes with it.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SRC = ROOT / "src"
PACKAGE = SRC / "portraits"
TARGETS = ROOT / "design" / "portraits" / "targets"

# Extra teachers (F-04's `teachers` rows): (name, aliases). Written with escapes on purpose.
EXTRA_TEACHERS = {
    "emile-coue": ("\u00c9mile Cou\u00e9", []),
    "emmet-fox": ("Emmet Fox", []),
}


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    was = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


def f17():
    return _load("f17_helpers", ROOT / "tests" / "fixtures" / "f17" / "f17_helpers.py")


def f18():
    return _load("f18_helpers", ROOT / "tests" / "fixtures" / "f18" / "f18_helpers.py")


def f21():
    return _load("f21_helpers", ROOT / "tests" / "fixtures" / "f21" / "f21_helpers.py")


def same_photo_canned() -> dict:
    path = ROOT / "tests" / "fixtures" / "f43" / "canned_answers.json"
    return json.loads(path.read_text(encoding="utf-8"))


# --- settings ------------------------------------------------------------------------------


def proxied(settings, changes: dict):
    """Real settings with some dotted names answering other values (F-17's `SettingsProxy`)."""
    return f17().SettingsProxy(settings, changes)


def same_family_cloud_check(settings):
    """`settings` (cloud on, `models.steps.draft_check.route` = `cloud`) seen through a proxy
    whose `models.families` puts the draft check's cloud model in the edit model's family."""
    families = dict(settings.value("models.families"))
    edit = settings.value("restore.edit_fallback.model")
    cloud_check = settings.value("models.steps")["draft_check"]["cloud_model"]
    families[cloud_check] = families[edit]
    return proxied(settings, {"models.families": families})


# --- rows ----------------------------------------------------------------------------------


def add_teachers(db) -> None:
    f18().add_teachers(db)
    for teacher_id, (name, aliases) in EXTRA_TEACHERS.items():
        db.execute(
            "INSERT OR IGNORE INTO teachers (teacher_id, name, aliases) VALUES (?, ?, ?)",
            (teacher_id, name, json.dumps(aliases)),
        )
    db.commit()


def rows(db, table: str) -> list[dict]:
    return f17().rows(db, table)


def count(db, table: str) -> int:
    return f17().count(db, table)


# --- same-photo pair items -----------------------------------------------------------------


@dataclass(eq=False)
class Item:
    key: str
    image: np.ndarray
    preview_sha256: str


def item(key: str, seed: int, width: int = 120, height: int = 160) -> Item:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    base = np.stack([xx / width * 200, yy / height * 200, (xx + yy) / (width + height) * 255], -1)
    base += rng.normal(0, 6, base.shape)
    image = np.ascontiguousarray(np.clip(base, 0, 255).astype(np.uint8))
    digest = hashlib.sha256(key.encode("utf-8") + image.tobytes()).hexdigest()
    return Item(key, image, digest)


# --- a normal install, emulated ------------------------------------------------------------


def _package_data() -> dict[str, list[str]]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return dict(data.get("tool", {}).get("setuptools", {}).get("package-data", {}))


def _globbed(base: Path, pattern: str) -> list[Path]:
    """Files under `base` matched by a setuptools package-data glob (`**` = any depth, zero too)."""
    found = set()
    for path in base.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        rel = PurePosixPath(path.relative_to(base).as_posix())
        if rel.full_match(pattern) or (pattern.startswith("**/") and rel.full_match(pattern[3:])):
            found.add(path)
    return sorted(found)


def packaged_files() -> list[Path]:
    """The files of `src/portraits` a normal install holds: every `.py`, plus package data."""
    files = {p for p in PACKAGE.rglob("*.py") if "__pycache__" not in p.parts}
    for key, patterns in _package_data().items():
        if key in ("*", ""):
            bases = [p.parent for p in PACKAGE.rglob("__init__.py")]
        else:
            bases = [SRC.joinpath(*key.split("."))]
        for base in bases:
            if not base.is_dir():
                continue
            for pattern in patterns:
                files.update(_globbed(base, pattern))
    return sorted(files)


def installed_copy(dest: Path) -> Path:
    """Copy what a normal install would hold under `dest/portraits`; returns `dest`."""
    for path in packaged_files():
        target = dest / path.relative_to(SRC)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    return dest
