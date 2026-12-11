"""Batch B3a's test helpers: a stand-in for a normal (non-editable) install of the package.

Nothing here is product code. `simulate_install(dest)` copies what a wheel built from
`pyproject.toml` would hold: every `.py` file under `src/portraits/`, plus the files that
`[tool.setuptools.package-data]` names (each key's patterns globbed from that package's folder;
the key `"*"` means every package). Nothing from the checkout's root (`models/`, `design/`,
`prototype/`) is copied, so code that reaches back into the checkout fails, as on the
workstation's venv. Loaded by the B3a tests by file path.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "src"
PACKAGE = SRC / "portraits"
TARGETS = REPO / "design" / "portraits" / "targets"
TARGET_NAMES = ("charles-fillmore.png", "emilie-cady.png", "ernest-holmes.png")
YUNET_FILE = REPO / "models" / "face_detection_yunet_2023mar.onnx"


def _package_dirs() -> list[Path]:
    return [p.parent for p in PACKAGE.rglob("__init__.py") if "__pycache__" not in p.parts]


def simulate_install(dest: Path) -> Path:
    """Copy the files a wheel would install into `dest`/portraits; return `dest`."""
    meta = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    package_data = meta.get("tool", {}).get("setuptools", {}).get("package-data", {})
    files: set[Path] = {p for p in PACKAGE.rglob("*.py") if "__pycache__" not in p.parts}
    for key, patterns in package_data.items():
        bases = _package_dirs() if key in ("*", "") else [SRC / Path(*key.split("."))]
        for base in bases:
            for pattern in patterns:
                files.update(p for p in base.glob(pattern) if p.is_file())
    for f in files:
        if "__pycache__" in f.parts:
            continue
        target = dest / f.relative_to(SRC)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, target)
    return dest


# Run in a fresh interpreter whose `portraits` is the copied one, from a folder outside the
# checkout. Prints one JSON object.
_PROBE = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import importlib.resources as resources
import numpy as np
import portraits
from portraits.config import load_settings
from portraits.imaging import face, yunet

out = {"package_file": portraits.__file__}
s = load_settings()
p = Path(yunet.default_model_path(s))
out["model_path"] = str(p)
out["model_is_file"] = p.is_file()
out["face_model_path"] = str(face.model_path(s))
try:
    out["yunet_faces"] = len(yunet.run_yunet(np.zeros((64, 64, 3), np.uint8)))
except Exception as e:
    out["yunet_error"] = f"{type(e).__name__}: {e}"
try:
    r = face.find_face(np.zeros((64, 64, 3), np.uint8), pre_box=[10, 10, 50, 50], settings=s)
    out["find_face_from_pre_box"] = bool(r.from_pre_box)
except Exception as e:
    out["find_face_error"] = f"{type(e).__name__}: {e}"
try:
    t = resources.files("portraits.models").joinpath("targets")
    out["targets"] = {
        x.name: x.read_bytes().hex() for x in t.iterdir() if x.name.endswith(".png")
    }
except Exception as e:
    out["targets_error"] = f"{type(e).__name__}: {e}"
print(json.dumps(out))
"""


def probe_install(site: Path, workdir: Path) -> dict:
    """Run the probe against the copied package in `site`, from `workdir`; its JSON answer."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(workdir),
        # Point the settings and secrets readers at files that don't exist (never /etc).
        "PORTRAITS_LOCAL_SETTINGS": str(workdir / "no-local.toml"),
        "PORTRAITS_ENV_FILE": str(workdir / "no-env"),
    }
    done = subprocess.run(
        [sys.executable, "-I", "-c", _PROBE, str(site)],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, f"the probe failed:\n{done.stderr[-3000:]}"
    return json.loads(done.stdout.strip().splitlines()[-1])
