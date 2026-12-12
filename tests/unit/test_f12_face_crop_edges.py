"""F-12 builder's unit tests: the model path from settings, float and grey input, region edges."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from portraits.imaging import yunet
from portraits.imaging.crop import working_region
from portraits.imaging.face import find_face, model_path

ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = ROOT / "prototype" / "parity" / "inputs" / "ernest-holmes.rgb.png"


def _rgb() -> np.ndarray:
    with Image.open(ORIGINAL) as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8).copy()


def test_f12_model_path_comes_from_settings_and_is_passed_to_run_yunet(monkeypatch):
    from portraits.config import load_settings

    settings = load_settings()
    # the packaged copy (Neon 3.2, ruled for B3a): taken from the package, not the checkout
    packaged = ROOT / "src" / "portraits" / "models" / "face_detection_yunet_2023mar.onnx"
    assert model_path(settings) == packaged
    seen = []
    real = yunet.run_yunet

    def spy(rgb, path=None):
        seen.append(path)
        return real(rgb, path)

    monkeypatch.setattr(yunet, "run_yunet", spy)
    find_face(_rgb(), settings=settings)
    assert seen == [model_path(settings)]


def test_f12_float_and_grey_input_find_the_same_face():
    rgb = _rgb()
    ref = find_face(rgb)
    as_float = find_face(rgb.astype(np.float32) / 255)
    np.testing.assert_allclose(as_float.box, ref.box, atol=1.0)
    grey = find_face(rgb.mean(axis=2).astype(np.uint8))
    assert abs(grey.box[0] - ref.box[0]) < 10


def test_f12_working_region_is_clipped_at_the_image_edge():
    image = np.zeros((3000, 2500), np.uint8)
    # a 1,000 px crop square whose top-left is the image's own corner: the margin falls outside
    transform = np.array([[1.0, 0, 0], [0, 1.0, 0]], np.float32)
    region = working_region(image, transform, 2000, size_px=1000)
    assert region.offset == (0.0, 0.0)
    assert region.image.shape == (1250, 1250)
    assert region.scale == 1.0  # cut, but small enough not to be reduced
