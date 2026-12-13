"""Review batch D4, Gemini Neon 5.9: the owner's three examples and their targets are package
data, read through `importlib.resources`, so the trial works from a normal install with no
checkout (TRI-02, TRI-08).

The accepted fix (triage, D4), with the shapes fixed here:
- The originals are a packaged folder `originals` inside `portraits.models`, beside B3a's
  `targets`: `importlib.resources.files("portraits.models").joinpath("originals")` holds
  `charles-fillmore.jpg`, `emilie-cady.jpg` and `ernest-holmes.webp`, byte for byte the files in
  `design/portraits/originals/` (which stay where they are).
- `pyproject.toml`'s `[tool.setuptools.package-data]` ships them (`.jpg` and `.webp`), so a
  normal `pip install .` holds them.
- `portraits.pipeline.trial_set.load_examples()` (no folder) reads that packaged pair of folders
  (`originals/<id>.*`, `targets/<id>.png`): each `Example`'s `original` and `target` are real
  files inside the installed `portraits` package (`Path(str(importlib.resources.files(...)))`),
  never under the checkout's `design/`. `load_examples(folder)` still reads a given folder.
- The install test uses B3a's stand-in (`tests/fixtures/b3a/b3a_helpers.py`, read-only): the
  `.py` files and the package-data files copied outside the checkout, run in a fresh
  interpreter.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "d4"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


d = _load("d4_helpers", FIXTURES / "d4_helpers.py")
REPO = d.REPO
DESIGN = REPO / "design" / "portraits"
ORIGINALS = {"charles-fillmore": "charles-fillmore.jpg", "emilie-cady": "emilie-cady.jpg",
             "ernest-holmes": "ernest-holmes.webp"}
IDS = sorted(ORIGINALS)


def _package_root() -> Path:
    import importlib.resources

    return Path(str(importlib.resources.files("portraits")))


def test_d4_the_example_originals_are_a_packaged_folder_found_by_importlib_resources():
    """Neon 5.9: portraits.models/originals holds the owner's three originals."""
    import importlib.resources

    folder = importlib.resources.files("portraits.models").joinpath("originals")
    for name in ORIGINALS.values():
        packaged = folder.joinpath(name)
        assert packaged.is_file(), f"{name} isn't packaged in portraits.models/originals"
        assert packaged.read_bytes() == (DESIGN / "originals" / name).read_bytes(), name


def test_d4_load_examples_reads_the_packaged_examples_not_the_checkouts_design_folder():
    """Neon 5.9: load_examples() finds the examples inside the package, not in design/."""
    from portraits.pipeline.trial_set import load_examples

    root = _package_root().resolve()
    examples = load_examples()
    assert [e.teacher_id for e in examples] == IDS
    for e in examples:
        for p in (Path(e.original), Path(e.target)):
            assert p.is_file(), p
            assert p.resolve().is_relative_to(root), f"{p} is outside the package {root}"
            assert not p.resolve().is_relative_to(DESIGN.resolve()), p
        assert Path(e.original).name == ORIGINALS[e.teacher_id]
        assert Path(e.original).read_bytes() == (
            DESIGN / "originals" / ORIGINALS[e.teacher_id]).read_bytes()
        assert Path(e.target).read_bytes() == (
            DESIGN / "targets" / f"{e.teacher_id}.png").read_bytes()


_PROBE = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
import portraits
out = {"package_file": portraits.__file__}
try:
    from portraits.pipeline.trial_set import load_examples
    out["examples"] = [
        {"teacher_id": e.teacher_id, "original": str(e.original), "target": str(e.target),
         "original_hex": open(e.original, "rb").read().hex(),
         "target_hex": open(e.target, "rb").read().hex()}
        for e in load_examples()
    ]
except Exception as e:
    out["error"] = f"{type(e).__name__}: {e}"
print(json.dumps(out))
"""


def test_d4_load_examples_works_from_a_normal_install_outside_the_checkout(tmp_path):
    """Neon 5.9: in a non-editable install (no design/ folder anywhere), load_examples() finds
    the three originals and targets in the installed package."""
    site = d.b3a().simulate_install(tmp_path / "site")
    work = tmp_path / "work"
    work.mkdir()
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(work),
        "PORTRAITS_LOCAL_SETTINGS": str(work / "no-local.toml"),
        "PORTRAITS_ENV_FILE": str(work / "no-env"),
    }
    done = subprocess.run([sys.executable, "-I", "-c", _PROBE, str(site)], cwd=work, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-3000:]
    out = json.loads(done.stdout.strip().splitlines()[-1])

    assert Path(out["package_file"]).resolve().is_relative_to(site.resolve())
    assert "error" not in out, out.get("error")
    got = {e["teacher_id"]: e for e in out["examples"]}
    assert sorted(got) == IDS
    for tid, e in got.items():
        for key in ("original", "target"):
            assert Path(e[key]).resolve().is_relative_to(site.resolve()), e[key]
        assert bytes.fromhex(e["original_hex"]) == (
            DESIGN / "originals" / ORIGINALS[tid]).read_bytes(), tid
        assert bytes.fromhex(e["target_hex"]) == (
            DESIGN / "targets" / f"{tid}.png").read_bytes(), tid
