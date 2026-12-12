"""Batch B3a, Neon 3.2 (and the targets for B4c): data files shipped inside the package (PIP-04).

Covers the accepted fix in `brain/reviews/phases-1-4-gemini-triage.md` (row 3.2): the YuNet model
is package data, loaded through `importlib.resources`, and the code reads the active settings.
The owner's three example portraits are packaged the same way, for batch B4c (Neon 4.4).

Shapes fixed here:

- A relative `paths.yunet_file` is taken from the `portraits` package's own folder,
  `importlib.resources.files("portraits")`, never from the checkout's root. The committed default
  `models/face_detection_yunet_2023mar.onnx` therefore resolves to
  `src/portraits/models/face_detection_yunet_2023mar.onnx`: a byte-for-byte copy of the repo's
  `models/face_detection_yunet_2023mar.onnx` (its SHA-256 is `YUNET_SHA256`). An absolute
  `paths.yunet_file` is used as it is.
- `portraits.imaging.yunet.default_model_path(settings: Settings | None = None) -> Path` reads
  the settings it is given (`SETTINGS` when `None`). `portraits.imaging.face.model_path(settings)`
  gives the same path.
- The three example portraits are a packaged folder `targets` inside `portraits.models`:
  `importlib.resources.files("portraits.models").joinpath("targets")` holds
  `charles-fillmore.png`, `emilie-cady.png` and `ernest-holmes.png`, byte-for-byte the files in
  `design/portraits/targets/` (which stay where they are).
- Both are listed in `pyproject.toml`'s `[tool.setuptools.package-data]`, so a normal
  `pip install .` ships them. The install test stands in for one: it copies the `.py` files and
  the package-data files (as a wheel would hold them) to a folder outside the checkout and runs a
  fresh interpreter there (`b3a_helpers.simulate_install`, `probe_install`).
"""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "b3a" / "b3a_helpers.py"
_spec = importlib.util.spec_from_file_location("b3a_helpers", _HELPERS)
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)


def _settings(**overrides):
    from portraits.config import load_settings

    return load_settings(overrides=overrides or None)


def _package_root() -> Path:
    import importlib.resources

    return Path(str(importlib.resources.files("portraits")))


def test_b3a_default_model_path_reads_the_settings_it_is_given(tmp_path):
    """Neon 3.2: default_model_path(settings) honours the caller's paths.yunet_file."""
    from portraits.imaging import face, yunet

    own = tmp_path / "my-yunet.onnx"
    own.write_bytes(H.YUNET_FILE.read_bytes())
    s = _settings(**{"paths.yunet_file": str(own)})
    assert Path(yunet.default_model_path(s)) == own
    assert Path(face.model_path(s)) == own


def test_b3a_a_relative_yunet_file_is_taken_from_the_package_not_the_checkout():
    """Neon 3.2: the default relative path resolves inside the installed package."""
    from portraits.imaging import face, yunet

    s = _settings()
    p = Path(yunet.default_model_path(s))
    want = _package_root() / "models" / "face_detection_yunet_2023mar.onnx"
    assert p == want, f"{p} is not the packaged {want}"
    assert p.is_file()
    assert hashlib.sha256(p.read_bytes()).hexdigest() == yunet.YUNET_SHA256
    assert Path(face.model_path(s)) == want
    # with no settings given, the module's SETTINGS are read
    assert Path(yunet.default_model_path()) == want


def test_b3a_the_three_targets_are_a_packaged_folder_found_by_importlib_resources():
    """Neon 3.2 / 4.4 (for B4c): portraits.models/targets holds the owner's three PNGs."""
    import importlib.resources

    folder = importlib.resources.files("portraits.models").joinpath("targets")
    for name in H.TARGET_NAMES:
        packaged = folder.joinpath(name)
        assert packaged.is_file(), f"{name} isn't packaged in portraits.models/targets"
        assert packaged.read_bytes() == (H.TARGETS / name).read_bytes(), name


def test_b3a_yunet_and_the_targets_work_from_a_normal_install_outside_the_checkout(tmp_path):
    """Neon 3.2: in a non-editable install (no checkout), YuNet loads and the targets are found."""
    site = H.simulate_install(tmp_path / "site")
    work = tmp_path / "work"
    work.mkdir()
    out = H.probe_install(site, work)

    assert Path(out["package_file"]).resolve().is_relative_to(site.resolve()), out["package_file"]
    model = Path(out["model_path"])
    assert model.resolve().is_relative_to(site.resolve()), f"YuNet resolved to {model}"
    assert out["model_is_file"], f"{model} isn't installed (not in package-data?)"
    assert Path(out["face_model_path"]) == model
    assert "yunet_error" not in out, out.get("yunet_error")
    assert out["yunet_faces"] == 0  # a blank picture; the point is that the model loaded
    assert "find_face_error" not in out, out.get("find_face_error")
    assert out["find_face_from_pre_box"] is True
    assert "targets_error" not in out, out.get("targets_error")
    for name in H.TARGET_NAMES:
        assert name in out["targets"], f"{name} isn't installed (not in package-data?)"
        assert bytes.fromhex(out["targets"][name]) == (H.TARGETS / name).read_bytes(), name
