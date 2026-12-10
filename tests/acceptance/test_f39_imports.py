"""F-39 acceptance: no module under `src/portraits/` imports from `prototype/`.

Covers the check: the prototype stays the reference; the package never imports it, adds it to
`sys.path` or loads it by name. Also checks the card's three modules exist where
`brain/spec/architecture.md` puts them (`src/portraits/imaging/io.py`, `ops.py`, `yunet.py`) and
that importing them loads nothing from `prototype`.
"""

from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src" / "portraits"
MODULES = ("io", "ops", "yunet")


def _prototype_references(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    found = []
    for node in ast.walk(ast.parse(text, filename=str(path))):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.split(".")[0] == "prototype"]
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] == "prototype" or (
                node.module is None and any(a.name == "prototype" for a in node.names)
            ):
                found.append(f"from {node.module} import ...")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            v = node.value
            # a module name for importlib (a docstring naming prototype/recipe.py is fine)
            if v == "prototype" or (v.startswith("prototype.") and " " not in v):
                found.append(repr(v))
    for line in text.splitlines():
        if "sys.path" in line and "prototype" in line:
            found.append(line.strip())
    return found


def test_f39_the_three_imaging_modules_exist():
    missing = [m for m in MODULES if not (SRC / "imaging" / f"{m}.py").is_file()]
    assert not missing, f"missing: {missing}"


def test_f39_no_module_under_src_portraits_imports_from_prototype():
    offenders = {}
    for path in sorted(SRC.rglob("*.py")):
        refs = _prototype_references(path)
        if refs:
            offenders[str(path.relative_to(REPO))] = refs
    assert not offenders, offenders


def test_f39_importing_the_imaging_modules_loads_nothing_from_prototype():
    for m in MODULES:
        importlib.import_module(f"portraits.imaging.{m}")
    loaded = [name for name in sys.modules if name == "prototype" or name.startswith("prototype.")]
    proto_dir = str(REPO / "prototype")
    from_dir = [
        name
        for name, mod in list(sys.modules.items())
        if str(getattr(mod, "__file__", "") or "").startswith(proto_dir)
    ]
    assert not loaded and not from_dir, (loaded, from_dir)
