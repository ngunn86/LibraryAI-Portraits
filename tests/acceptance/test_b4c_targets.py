"""Batch B4c regression tests: the owner's three examples ship with the package (Neon 4.4, part 2).

`draft_check` sends the owner's three hand-made portraits as images 3 to 5 (PIP-09). They were
read from `design/portraits/targets/`, beside the checkout, which a normal (non-editable)
install doesn't have, so every draft check failed with `FileNotFoundError` on the workstation.

Shapes these tests fix (the accepted fix: "package the targets"):
- The three examples are copied byte for byte into the package, somewhere under
  `src/portraits/` (the plainest place is `src/portraits/models/targets/`), and listed in
  `pyproject.toml`'s `[tool.setuptools.package-data]` so a normal install holds them.
  `design/portraits/targets/` stays the owner's copy; the packaged copies must not drift from it.
- `draft_check` finds them through the installed package (`importlib.resources`), never through a
  path relative to the checkout.

The install is emulated: `b4c_helpers.installed_copy` copies what `pyproject.toml`'s package data
says a wheel holds (every `.py` file of `src/portraits`, plus every file a package-data glob
matches) into the test's folder, and a fresh interpreter (`python -I`) imports `portraits` from
there only, with the checkout's `src/` taken off `sys.path`, and runs one draft check with F-17's
stub client. No socket is opened and no model is called.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _helpers():
    name = "b4c_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "tests" / "fixtures" / "b4c" / "b4c_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


B = _helpers()

_SCRIPT = r"""
import io, json, sys
from pathlib import Path

site, src, answer = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != Path(src).resolve()]
sys.path.insert(0, site)

import numpy as np
from PIL import Image

import portraits
assert Path(portraits.__file__).resolve().is_relative_to(Path(site).resolve()), portraits.__file__

from portraits.context import make_test_ctx
from portraits.models.draft_check import DraftCheckOptions, draft_check
from portraits.models.stub import stub_model_client

stub = stub_model_client({"draft_check": [answer]})
ctx = make_test_ctx(models=stub)
draft = np.zeros((120, 100, 4), np.uint8)
draft[30:90, 20:80] = 255
buf = io.BytesIO()
Image.fromarray(np.full((90, 70, 3), 128, np.uint8)).save(buf, format="PNG")
verdict = draft_check(ctx, draft, buf.getvalue(), DraftCheckOptions())
(request,) = stub.requests
sizes = []
for png in request.images[2:]:
    with Image.open(io.BytesIO(bytes(png))) as im:
        sizes.append(list(im.size))
print(json.dumps({"images": len(request.images), "sizes": sizes, "passed": verdict.passed}))
"""


def test_b4c_the_three_examples_are_packaged_byte_for_byte_as_package_data():
    """Neon 4.4 (targets): each of `design/portraits/targets/*.png` has a byte-identical copy
    under `src/portraits/` that `pyproject.toml`'s package data puts in a normal install."""
    targets = sorted(B.TARGETS.glob("*.png"))
    assert len(targets) == 3
    packaged = [p for p in B.packaged_files() if p.suffix == ".png"]
    packaged_bytes = {p.read_bytes() for p in packaged}
    for target in targets:
        assert target.read_bytes() in packaged_bytes, (
            f"{target.name} is not packaged (src/portraits/ + package-data); packaged PNGs: "
            f"{[str(p.relative_to(B.ROOT)) for p in packaged]}"
        )


def test_b4c_draft_check_finds_the_examples_in_a_normal_install_without_the_checkout(tmp_path):
    """Neon 4.4 (targets): installed without the checkout (emulated from the package data), a
    draft check still sends the original, the draft and the owner's three examples."""
    site = B.installed_copy(tmp_path / "site")
    answer = json.dumps(B.f21().canned("draft_pass"))
    done = subprocess.run(
        [sys.executable, "-I", "-c", _SCRIPT, str(site), str(B.SRC), answer],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["images"] == 5
    assert result["passed"] is True
    from PIL import Image

    want = []
    for path in sorted(B.TARGETS.glob("*.png")):
        with Image.open(path) as im:
            want.append(list(im.size))
    assert sorted(result["sizes"]) == sorted(want)
