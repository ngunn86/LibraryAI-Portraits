"""F-12's acceptance tests: face landmarks (YuNet), the crop's transform, the working region.

Covers PIP-04, PIP-23 and STY-03. References are read in place, never copied or changed:
`prototype/parity/inputs/*.rgb.png` (the owner's three originals) and
`prototype/parity/results.json` (`yunet`, `landmarks_from_box`). Synthetic images are made in
the tests. No network, no keys.

Shapes these tests fix (where the card names a thing, its name is used as written):

`src/portraits/imaging/face.py`
- `find_face(rgb, pre_box=None) -> FaceResult`.
  - `rgb`: an H x W x 3 `uint8` RGB array (as F-39's `decode_image` gives).
  - `pre_box`: the pre-check's face box already in this image's pixels, `[x0, y0, x1, y1]`,
    or `None`.
  - YuNet runs through F-39's `portraits.imaging.yunet.run_yunet`, looked up when `find_face` runs
    (either `from portraits.imaging.yunet import run_yunet` in `face.py`, or a call through the
    `yunet` module: the tests patch both names). An image over 640 px on its long side is passed to
    `run_yunet` as a copy reduced to 640 px on its long side; the results are scaled back to the
    image's own pixels. An image of 640 px or less is passed as it is.
  - When YuNet finds several faces, the largest box is used (as the prototype).
  - When YuNet finds a face, it is used even if `pre_box` is given.
  - When YuNet finds none and `pre_box` is given, the landmarks come from
    `landmarks_from_box(pre_box)`.
  - When YuNet finds none and there is no `pre_box`, it raises `NoFaceError` (defined in `face.py`).
- `FaceResult` (a dataclass or similar, read by attribute):
  - `box`: `[x0, y0, x1, y1]` floats in the image's pixels (YuNet's `[x, y, w, h]` turned into
    corners; with landmarks from the pre-check's box, the `pre_box` itself);
  - `landmarks`: five `(x, y)` points, array-like of shape (5, 2), in YuNet's order: left eye,
    right eye, nose tip, left mouth corner, right mouth corner;
  - `score`: YuNet's score (float), or `None` when the landmarks came from the pre-check's box;
  - `from_pre_box`: `True` when the landmarks came from the pre-check's box;
  - `too_small`: `True` when the box is narrower (`x1 - x0`) than the recipe's `min_face_px` (90).
- `landmarks_from_box(box) -> ndarray` of shape (5, 2), PIP-04's proportions.

`src/portraits/imaging/crop.py`
- `crop_transform(face, settings) -> ndarray`, 2 x 3, mapping original pixels to the recipe's
  square frame of `size_px` (1,000) px; `face` is a `FaceResult`; `settings` is what F-51's
  `portraits.config.load_settings()` returns.
- `crop_square(image, transform, size) -> ndarray`: the image sampled through `transform` into a
  `size` x `size` array with the input's channels: output pixel (u, v) is the image at
  transform^-1(u, v).
- `working_region(image, transform, max_working_px) -> Region`. The crop's square is the frame's
  [0, size_px]^2 mapped back into the original; the region is that square plus 25% of its side on
  each side (clipped to the image), cut at full resolution and reduced by area averaging to at most
  `max_working_px` on its long side. An image of `max_working_px` or less on its long side is used
  whole. `Region` (read by attribute):
  - `image`: the region's pixels, same dtype and channels as the input;
  - `offset`: `(x, y)`, the region's top-left corner in the original's pixels;
  - `scale`: region pixels per original pixel (1.0 when not reduced), so original point p sits at
    region point (p - offset) * scale.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
PARITY = ROOT / "prototype" / "parity"
RESULTS = json.loads((PARITY / "results.json").read_text())
MODEL = ROOT / "models" / "face_detection_yunet_2023mar.onnx"
NAMES = ["charles-fillmore", "emilie-cady", "ernest-holmes"]

# STY-03 and PIP-23's fixed values (recipe 0.5.0).
SIZE_PX = 1000
EYE_Y_FRAC = 0.449
EYE_MOUTH_FRAC = 0.221
CENTRE_X_FRAC = 0.50
MIN_FACE_PX = 90
MAX_WORKING_PX = 2000


def _original(name: str) -> np.ndarray:
    with Image.open(PARITY / "inputs" / f"{name}.rgb.png") as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8).copy()


def _no_face(h: int = 400, w: int = 300) -> np.ndarray:
    """A smooth colour gradient: YuNet finds no face in it."""
    yy, xx = np.mgrid[0:h, 0:w]
    rgb = np.stack([xx * 255.0 / w, yy * 255.0 / h, np.full(xx.shape, 128.0)], axis=-1)
    return rgb.astype(np.uint8)


def _pts(face) -> np.ndarray:
    pts = np.asarray(face.landmarks, dtype=np.float64)
    assert pts.shape == (5, 2)
    return pts


def _box(face) -> np.ndarray:
    box = np.asarray(face.box, dtype=np.float64)
    assert box.shape == (4,)
    return box


def _apply(transform, pts) -> np.ndarray:
    t = np.asarray(transform, dtype=np.float64)
    pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    return pts @ t[:, :2].T + t[:, 2]


def _settings():
    from portraits.config import load_settings

    return load_settings()


def _spy_on_yunet(monkeypatch) -> list[np.ndarray]:
    """Wrap F-39's run_yunet so the test sees each image it is given; results pass through."""
    import portraits.imaging.face as face_mod
    import portraits.imaging.yunet as yunet_mod

    real = yunet_mod.run_yunet
    seen: list[np.ndarray] = []

    def spy(rgb, *args, **kwargs):
        seen.append(np.array(rgb, copy=True))
        return real(rgb, *args, **kwargs)

    monkeypatch.setattr(yunet_mod, "run_yunet", spy)
    if hasattr(face_mod, "run_yunet"):
        monkeypatch.setattr(face_mod, "run_yunet", spy)
    return seen


def _reference_yunet(rgb_u8: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """The test's own YuNet run, with the prototype's model and thresholds.

    Returns (corners, landmarks, score) of the largest face.
    """
    params = RESULTS["yunet"]["ernest-holmes"]["params"]
    h, w = rgb_u8.shape[:2]
    det = cv2.FaceDetectorYN.create(
        str(MODEL), "", (w, h), params["score_threshold"], params["nms_threshold"], params["top_k"]
    )
    _, faces = det.detect(np.ascontiguousarray(rgb_u8[..., ::-1]))
    assert faces is not None and len(faces) > 0
    f = faces[int(np.argmax(faces[:, 2] * faces[:, 3]))].astype(np.float64)
    x, y, bw, bh = f[:4]
    return np.array([x, y, x + bw, y + bh]), f[4:14].reshape(5, 2), float(f[14])


# --- face box and landmarks (PIP-04) ------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_f12_box_and_landmarks_match_the_prototype_within_1_px(name):
    from portraits.imaging.face import find_face

    ref = RESULTS["yunet"][name]
    face = find_face(_original(name))
    np.testing.assert_allclose(_box(face), ref["box_corners"], atol=ref["tolerance"]["box_px"])
    np.testing.assert_allclose(_pts(face), ref["kps"], atol=ref["tolerance"]["kps_px"])
    assert face.score == pytest.approx(ref["score"], abs=ref["tolerance"]["score"])
    assert bool(face.from_pre_box) is False
    assert bool(face.too_small) is False


@pytest.mark.parametrize("name", NAMES)
def test_f12_yunet_xywh_becomes_corners(name):
    """A known box: results.json's raw `[x, y, w, h]` comes back as `[x, y, x + w, y + h]`."""
    from portraits.imaging.face import find_face

    x, y, w, h = RESULTS["yunet"][name]["raw_xywh_kps_score"][:4]
    box = _box(find_face(_original(name)))
    np.testing.assert_allclose(box, [x, y, x + w, y + h], atol=1.0)
    # Not left as a width and height.
    assert box[2] > box[0] + 0.5 * w
    assert abs(box[2] - w) > 10 and abs(box[3] - h) > 10


def test_f12_an_original_over_640_px_is_searched_reduced_to_640_and_scaled_back(monkeypatch):
    from portraits.imaging.face import find_face

    small = _original("ernest-holmes")  # 340 x 496
    big = cv2.resize(small, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)  # 1360 x 1984
    seen = _spy_on_yunet(monkeypatch)

    face = find_face(big)

    assert len(seen) >= 1, "find_face must search through portraits.imaging.yunet.run_yunet"
    searched = seen[-1]
    assert max(searched.shape[:2]) == pytest.approx(640, abs=1)
    # Same shape as the original, reduced uniformly.
    aspect = big.shape[1] / big.shape[0]
    assert searched.shape[1] / searched.shape[0] == pytest.approx(aspect, rel=0.01)

    # The result is YuNet's answer on the reduced copy, scaled back to the big image's pixels.
    box_r, kps_r, score_r = _reference_yunet(searched.astype(np.uint8))
    factor = big.shape[0] / searched.shape[0]
    tol = factor * 1.0 + 1.0
    np.testing.assert_allclose(_box(face), box_r * factor, atol=tol)
    np.testing.assert_allclose(_pts(face), kps_r * factor, atol=tol)
    assert face.score == pytest.approx(score_r, abs=0.01)
    # And it is near the small original's face, four times over (a sanity check, not a parity one).
    ref = np.asarray(RESULTS["yunet"]["ernest-holmes"]["box_corners"]) * 4
    assert np.abs(_box(face) - ref).max() < 0.1 * (ref[2] - ref[0])


def test_f12_an_original_of_640_px_or_less_is_searched_as_it_is(monkeypatch):
    from portraits.imaging.face import find_face

    rgb = _original("charles-fillmore")  # 250 x 350
    seen = _spy_on_yunet(monkeypatch)
    find_face(rgb)
    assert len(seen) >= 1
    assert seen[-1].shape[:2] == rgb.shape[:2]


# --- the crop (STY-03) --------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_f12_crop_puts_eye_line_at_0449_eye_mouth_at_0221_face_centred(name):
    from portraits.imaging.crop import crop_transform
    from portraits.imaging.face import find_face

    face = find_face(_original(name))
    t = np.asarray(crop_transform(face, _settings()), dtype=np.float64)
    assert t.shape == (2, 3)

    k = _apply(t, _pts(face))
    eye = (k[0] + k[1]) / 2
    mouth = (k[3] + k[4]) / 2
    box = _apply(t, _box(face).reshape(2, 2))
    assert eye[1] / SIZE_PX == pytest.approx(EYE_Y_FRAC, rel=0.01)
    assert np.linalg.norm(mouth - eye) / SIZE_PX == pytest.approx(EYE_MOUTH_FRAC, rel=0.01)
    assert box[:, 0].mean() / SIZE_PX == pytest.approx(CENTRE_X_FRAC, rel=0.01)

    # A similarity transform with no rotation, as the prototype's (results.json's crop_from_real).
    ref = np.asarray(RESULTS["landmarks_from_box"][name]["crop_from_real"])
    assert t[0, 1] == pytest.approx(0, abs=1e-6) and t[1, 0] == pytest.approx(0, abs=1e-6)
    assert t[0, 0] == pytest.approx(t[1, 1], rel=1e-6)
    assert t[0, 0] == pytest.approx(ref[0, 0], rel=0.01)
    np.testing.assert_allclose(t[:, 2], ref[:, 2], atol=5.0)


def test_f12_crop_square_samples_the_image_through_the_transform():
    from portraits.imaging.crop import crop_square

    h, w = 300, 400
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    image = np.stack([xx / w, yy / h, np.full_like(xx, 0.5)], axis=-1).astype(np.float32)
    s, tx, ty = 0.5, 10.0, 20.0
    transform = np.array([[s, 0, tx], [0, s, ty]], np.float32)

    out = np.asarray(crop_square(image, transform, 150), dtype=np.float64)

    assert out.shape == (150, 150, 3)
    for u, v in [(20, 20), (75, 60), (130, 140), (50, 100)]:
        x, y = (u - tx) / s, (v - ty) / s
        np.testing.assert_allclose(out[v, u], [x / w, y / h, 0.5], atol=2e-3)


# --- no face found: landmarks from the pre-check's box ------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_f12_landmarks_from_box_match_the_prototype(name):
    from portraits.imaging.face import landmarks_from_box

    ref = RESULTS["landmarks_from_box"][name]
    pts = np.asarray(landmarks_from_box(ref["box"]), dtype=np.float64)
    assert pts.shape == (5, 2)
    np.testing.assert_allclose(pts, ref["kps"], atol=ref["tolerance"]["kps_px"])


def test_f12_landmarks_from_box_use_pip04_proportions():
    from portraits.imaging.face import landmarks_from_box

    # w = 100, h = 200, cx = 50
    pts = np.asarray(landmarks_from_box([0, 0, 100, 200]), dtype=np.float64)
    np.testing.assert_allclose(
        pts, [[28, 78], [72, 78], [50, 116], [31, 148], [69, 148]], atol=1e-6
    )


def test_f12_with_no_face_found_the_landmarks_come_from_the_pre_check_box():
    from portraits.imaging.face import find_face, landmarks_from_box

    pre_box = [80.0, 60.0, 200.0, 220.0]
    face = find_face(_no_face(), pre_box=pre_box)
    assert bool(face.from_pre_box) is True
    assert face.score is None
    np.testing.assert_allclose(_box(face), pre_box, atol=1e-6)
    np.testing.assert_allclose(_pts(face), landmarks_from_box(pre_box), atol=1e-6)
    assert bool(face.too_small) is False


def test_f12_a_found_face_wins_over_the_pre_check_box():
    from portraits.imaging.face import find_face

    ref = RESULTS["yunet"]["ernest-holmes"]
    face = find_face(_original("ernest-holmes"), pre_box=[10.0, 10.0, 150.0, 200.0])
    assert bool(face.from_pre_box) is False
    np.testing.assert_allclose(_box(face), ref["box_corners"], atol=1.0)


def test_f12_no_face_and_no_pre_check_box_raises_no_face_error():
    from portraits.imaging.face import NoFaceError, find_face

    with pytest.raises(NoFaceError):
        find_face(_no_face())


@pytest.mark.parametrize("name", NAMES)
def test_f12_a_crop_from_the_box_estimate_is_close_to_the_real_crop(name):
    """PIP-04: from YuNet's box alone, the eye line is within 0.03 of the side, scale within 10%."""
    from portraits.imaging.crop import crop_transform
    from portraits.imaging.face import find_face

    rgb = _original(name)
    settings = _settings()
    real = find_face(rgb)
    estimate = find_face(_no_face(*rgb.shape[:2]), pre_box=list(_box(real)))
    assert bool(estimate.from_pre_box) is True

    t_real = np.asarray(crop_transform(real, settings), dtype=np.float64)
    t_est = np.asarray(crop_transform(estimate, settings), dtype=np.float64)

    k = _apply(t_est, _pts(real))  # the real eyes, placed by the estimated crop
    eye_y = (k[0, 1] + k[1, 1]) / 2 / SIZE_PX
    assert abs(eye_y - EYE_Y_FRAC) <= 0.03
    assert t_est[0, 0] == pytest.approx(t_real[0, 0], rel=0.10)

    ref = np.asarray(RESULTS["landmarks_from_box"][name]["crop_from_estimate"])
    assert t_est[0, 0] == pytest.approx(ref[0, 0], rel=0.01)
    np.testing.assert_allclose(t_est[:, 2], ref[:, 2], atol=5.0)


# --- too small ----------------------------------------------------------------------------


def test_f12_a_face_narrower_than_min_face_px_is_reported_as_too_small():
    from portraits.imaging.face import find_face

    rgb = _original("charles-fillmore")  # face box about 104 px wide
    reduced = cv2.resize(rgb, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)
    face = find_face(reduced)
    width = _box(face)[2] - _box(face)[0]
    assert width < MIN_FACE_PX
    assert bool(face.too_small) is True
    assert bool(face.from_pre_box) is False

    # The same rule for a pre-check box, when no face is found.
    narrow = find_face(_no_face(), pre_box=[100.0, 100.0, 160.0, 180.0])  # 60 px wide
    assert bool(narrow.too_small) is True
    wide = find_face(_no_face(), pre_box=[100.0, 100.0, 100.0 + MIN_FACE_PX + 5, 220.0])
    assert bool(wide.too_small) is False


# --- the working region (PIP-23) ----------------------------------------------------------


def _gradient_u8(h: int, w: int) -> np.ndarray:
    """R follows x, G follows y, B is flat: a pixel's position can be read back from its colour."""
    r = np.linspace(0, 255, w, dtype=np.float32)[None, :].repeat(h, 0)
    g = np.linspace(0, 255, h, dtype=np.float32)[:, None].repeat(w, 1)
    b = np.full((h, w), 128, np.float32)
    return np.stack([r, g, b], axis=-1).round().astype(np.uint8)


def test_f12_working_region_of_4000x5000_is_at_most_2000_px_and_contains_the_crop_square():
    from portraits.imaging.crop import working_region

    h, w = 5000, 4000
    image = _gradient_u8(h, w)
    # A crop square of 2,500 original px (frame scale 0.4) with its top-left at (750, 1000):
    # plus 25% a side it is 3,750 px, inside the image, so it must be reduced.
    s = 0.4
    transform = np.array([[s, 0, -s * 750], [0, s, -s * 1000]], np.float32)

    region = working_region(image, transform, MAX_WORKING_PX)
    rimg = np.asarray(region.image)
    rh, rw = rimg.shape[:2]
    scale = float(region.scale)
    ox, oy = (float(v) for v in region.offset)

    assert rimg.dtype == image.dtype and rimg.shape[2] == 3
    assert max(rh, rw) <= MAX_WORKING_PX
    assert max(rh, rw) >= MAX_WORKING_PX - 2  # reduced to the limit, not far below it
    assert scale < 1

    # The whole crop square (the frame's corners mapped back to the original) is in the region.
    corners = np.array([[0, 0], [SIZE_PX, 0], [0, SIZE_PX], [SIZE_PX, SIZE_PX]], np.float64)
    inv = cv2.invertAffineTransform(transform).astype(np.float64)
    in_original = _apply(inv, corners)
    in_region = (in_original - [ox, oy]) * scale
    assert (in_region >= -0.5).all()
    assert (in_region[:, 0] <= rw + 0.5).all() and (in_region[:, 1] <= rh + 0.5).all()

    # The margin is 25% of the square's side on each side: 625 original px.
    assert ox == pytest.approx(750 - 625, abs=3)
    assert oy == pytest.approx(1000 - 625, abs=3)
    assert rw / scale == pytest.approx(3750, rel=0.01)
    assert rh / scale == pytest.approx(3750, rel=0.01)

    # Offset and scale say where each region pixel came from (area averaging keeps the gradient).
    for u, v in [(100, 100), (1000, 1000), (1900, 300), (400, 1800)]:
        x, y = ox + (u + 0.5) / scale - 0.5, oy + (v + 0.5) / scale - 0.5
        expected = [x * 255 / (w - 1), y * 255 / (h - 1), 128]
        np.testing.assert_allclose(rimg[v, u].astype(np.float64), expected, atol=2.5)


def test_f12_an_original_of_2000_px_or_less_is_used_whole():
    from portraits.imaging.crop import working_region

    image = _gradient_u8(2000, 1600)
    s = 1.0
    transform = np.array([[s, 0, -300], [0, s, -400]], np.float32)  # a 1,000 px square inside it

    region = working_region(image, transform, MAX_WORKING_PX)

    assert np.asarray(region.image).shape == image.shape
    np.testing.assert_array_equal(np.asarray(region.image), image)
    assert tuple(float(v) for v in region.offset) == (0.0, 0.0)
    assert float(region.scale) == 1.0
