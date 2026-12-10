"""F-39 acceptance: `portraits.imaging.yunet.run_yunet`, YuNet's raw output, with the model file
checked.

Covers the check: `run_yunet` on the three originals (`prototype/parity/inputs/`) matches
`results.json`'s `yunet` within 1 px, with scores within 0.01; a model file whose SHA-256 differs
is refused, naming it.

Shapes fixed here (the card names `run_yunet(rgb) -> list[YunetFace]`; the rest is the plainest
form):
- `run_yunet(rgb, model_path: Path | None = None) -> list[YunetFace]`. `rgb` is H x W x 3 uint8
  RGB (what `decode_image` gives). YuNet runs at the picture's own size (reducing a large
  original is F-12's job), through `cv2.FaceDetectorYN` with the prototype's thresholds (score
  0.6, NMS 0.3, top 5000). It returns every face YuNet finds, in pixel coordinates of `rgb`; an
  empty list when there is none. `model_path` `None` means the YuNet file named in settings
  (F-51; the repo's `models/face_detection_yunet_2023mar.onnx` by default). These tests always
  pass it explicitly.
- `YunetFace`: attributes `box_xywh` (YuNet's raw `[x, y, w, h]`, four floats), `landmarks` (5 x
  2: left eye, right eye, nose tip, left and right mouth corners; anything `numpy.asarray` turns
  into 5 x 2) and `score` (float).
- `YUNET_SHA256`: the 2023mar file's SHA-256, as `models/README.md` lists it. Before loading, the
  file's SHA-256 is compared with it; a different file raises `ModelChecksumError` (defined in
  `portraits.imaging.yunet`) whose message names the file, and nothing is loaded.
"""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f39" / "f39_helpers.py"


def load_helpers():
    spec = importlib.util.spec_from_file_location("f39_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = load_helpers()


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f39_run_yunet_on_the_three_originals_matches_results_json_within_1_px(tid):
    from portraits.imaging.yunet import run_yunet

    ref = H.results()["yunet"][tid]
    faces = run_yunet(H.original_rgb(tid), model_path=H.YUNET_FILE)
    assert faces, f"{tid}: no face found"
    face = max(faces, key=lambda f: float(f.box_xywh[2]) * float(f.box_xywh[3]))

    raw = ref["raw_xywh_kps_score"]
    np.testing.assert_allclose(
        np.asarray(face.box_xywh, np.float64), raw[:4], rtol=0, atol=ref["tolerance"]["box_px"]
    )
    landmarks = np.asarray(face.landmarks, np.float64)
    assert landmarks.shape == (5, 2)
    np.testing.assert_allclose(
        landmarks, np.array(ref["kps"]), rtol=0, atol=ref["tolerance"]["kps_px"]
    )
    assert abs(float(face.score) - ref["score"]) <= ref["tolerance"]["score"]


def test_f39_run_yunet_finds_no_face_in_a_flat_grey_picture():
    from portraits.imaging.yunet import run_yunet

    flat = np.full((240, 320, 3), 128, np.uint8)
    assert list(run_yunet(flat, model_path=H.YUNET_FILE)) == []


def test_f39_yunet_sha256_is_the_one_models_readme_lists():
    from portraits.imaging import yunet

    assert yunet.YUNET_SHA256 == H.yunet_sha256_from_readme()


def test_f39_a_byte_identical_copy_of_the_model_file_is_accepted(tmp_path):
    from portraits.imaging.yunet import run_yunet

    copy = tmp_path / "yunet-copy.onnx"
    shutil.copyfile(H.YUNET_FILE, copy)
    faces = run_yunet(H.original_rgb("ernest-holmes"), model_path=copy)
    assert len(faces) >= 1


def test_f39_a_model_file_whose_sha256_differs_is_refused_naming_it(tmp_path, monkeypatch):
    import cv2

    from portraits.imaging import yunet

    data = bytearray(H.YUNET_FILE.read_bytes())
    data[-1] ^= 0x01
    altered = tmp_path / "altered-yunet.onnx"
    altered.write_bytes(bytes(data))

    created = []

    class _NoLoad:
        @staticmethod
        def create(*args, **kwargs):
            created.append(args)
            raise AssertionError("the model was loaded before its SHA-256 was checked")

    monkeypatch.setattr(cv2, "FaceDetectorYN", _NoLoad)

    with pytest.raises(yunet.ModelChecksumError) as err:
        yunet.run_yunet(H.original_rgb("ernest-holmes"), model_path=altered)
    assert "altered-yunet.onnx" in str(err.value)
    assert created == []
    # The altered file is left as it was.
    assert altered.read_bytes() == bytes(data)
