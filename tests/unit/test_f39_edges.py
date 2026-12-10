"""F-39 builder's unit tests: edge cases of the imaging foundations."""

from __future__ import annotations

import io

import numpy as np
from PIL import Image

from portraits.imaging import io as imaging_io
from portraits.imaging import ops


def _png(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def test_f39_a_palette_png_with_transparency_keeps_its_alpha():
    im = Image.new("P", (10, 6))
    im.putpalette([255, 0, 0, 0, 0, 255] + [0] * 762)
    px = np.zeros((6, 10), np.uint8)
    px[:, 5:] = 1
    im = Image.fromarray(px, "P")
    im.putpalette([255, 0, 0, 0, 0, 255] + [0] * 762)
    im.info["transparency"] = 0
    pic = imaging_io.decode_image(_png(im), max_megapixels=1)
    assert pic.alpha is not None
    assert int(pic.alpha[:, :5].max()) == 0 and int(pic.alpha[:, 5:].min()) == 255
    assert tuple(pic.rgb[0, 9]) == (0, 0, 255)


def test_f39_a_one_bit_png_decodes_to_three_equal_channels():
    im = Image.fromarray((np.arange(40).reshape(5, 8) % 2 * 255).astype(np.uint8)).convert("1")
    pic = imaging_io.decode_image(_png(im), max_megapixels=1)
    assert pic.rgb.shape == (5, 8, 3) and pic.alpha is None
    assert set(np.unique(pic.rgb)) <= {0, 255}


def test_f39_model_image_never_enlarges():
    pic = imaging_io.Picture(rgb=np.full((40, 60, 3), 90, np.uint8))
    out = Image.open(io.BytesIO(imaging_io.model_image(pic, 1600)))
    assert out.size == (60, 40)


def test_f39_warp_affine_inverse_and_constant_border():
    src = np.ones((20, 20), np.float32)
    shift = np.array([[1, 0, 5], [0, 1, 0]], np.float32)
    fwd = ops.warp_affine(src, shift, (20, 20), border_value=0.0)
    inv = ops.warp_affine(src, shift, (20, 20), inverse=True, border_value=0.0)
    assert fwd[:, :5].max() == 0 and fwd[:, 5:].min() == 1
    assert inv[:, 15:].max() == 0 and inv[:, :15].min() == 1


def test_f39_sift_ransac_inliers_on_flat_pictures_is_zero():
    flat = np.full((100, 100), 128, np.uint8)
    assert ops.sift_ransac_inliers(flat, flat) == 0


def test_f39_find_transform_ecc_leaves_the_callers_warp_alone():
    import cv2

    rng = np.random.default_rng(0)
    a = ops.gaussian_blur(rng.random((64, 64)).astype(np.float32), 2.0)
    warp = np.eye(2, 3, dtype=np.float32)
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 50, 1e-6)
    cc, _ = ops.find_transform_ecc(a, a, warp, cv2.MOTION_AFFINE, crit, None, 1)
    assert cc > 0.99
    np.testing.assert_array_equal(warp, np.eye(2, 3, dtype=np.float32))
