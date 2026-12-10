"""F-39 acceptance: `portraits.imaging.io`: decoding, PNG encoding, the viewing copy (OUT-05) and
the images sent to models (PIP-22).

Covers the checks: `decode_image` reads JPEG, PNG with alpha, TIFF (8- and 16-bit) and WebP, and
turns a CMYK JPEG and an image with an embedded ICC profile into sRGB; `encode_png` writes 8-bit
RGBA; an alpha channel survives a round trip; an image over `max_decode_megapixels` raises
`ImageTooLargeError` without being decoded; the viewing copy is a PNG at most 1,600 px on its
long side, never enlarged, keeping a PNG's transparency; a 16-bit TIFF and a CMYK JPEG each
become, through `model_image`, an 8-bit sRGB PNG at most `max_model_image_px` on the long side
and under 5 MB.

Shapes fixed here (the card names the functions; where it's silent, the plainest form):
- `decode_image(data: bytes, max_megapixels: float | None = None) -> Picture`. `max_megapixels`
  `None` means the setting `max_decode_megapixels` (F-51); these tests pass it explicitly, so
  they don't depend on the settings' shape. The size is read from the file's header and checked
  before any pixel is decoded (Pillow's own decompression-bomb error is turned into
  `ImageTooLargeError` too).
- `Picture`: attributes `rgb` (H x W x 3 uint8, sRGB) and `alpha` (H x W uint8, or `None` when
  the file has no alpha channel). Grey files come out as three equal channels; 16-bit samples are
  reduced to 8-bit (65535 -> 255, about v / 257); CMYK and ICC-tagged files are converted to
  sRGB.
- `ImageTooLargeError`: defined in `portraits.imaging.io`.
- `encode_png(rgba) -> bytes`: `rgba` is H x W x 4 uint8; the PNG is 8-bit RGBA (IHDR bit depth
  8, colour type 6).
- `viewing_copy(data: bytes) -> bytes`: a PNG, at most 1,600 px on its long side (a larger
  original is reduced to exactly 1,600, aspect kept), never enlarged, keeping a PNG original's
  transparency.
- `model_image(picture: Picture, max_px: int) -> bytes`: an 8-bit RGB or RGBA PNG in sRGB (no ICC
  profile other than sRGB), at most `max_px` on its long side and under 5 MB (5,000,000 bytes),
  reduced further if it would be larger. These tests pass `max_px=1600`, the setting
  `max_model_image_px`.
"""

from __future__ import annotations

import importlib.util
import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageCms

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f39" / "f39_helpers.py"


def load_helpers():
    spec = importlib.util.spec_from_file_location("f39_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = load_helpers()


def _io():
    from portraits.imaging import io as imaging_io

    return imaging_io


def _png_size(data: bytes) -> tuple[int, int]:
    ihdr = H.png_ihdr(data)
    return ihdr["width"], ihdr["height"]


def _pillow(data: bytes) -> Image.Image:
    im = Image.open(io.BytesIO(data))
    im.load()
    return im


# ---------- decode_image ----------


def test_f39_decode_image_reads_an_rgb_jpeg():
    src = H.gradient_rgb(60, 80)
    pic = _io().decode_image(H.encode_with_pillow(src, "JPEG", quality=95), max_megapixels=50)
    assert pic.rgb.dtype == np.uint8 and pic.rgb.shape == (60, 80, 3)
    assert pic.alpha is None
    assert float(np.abs(pic.rgb.astype(float) - src).mean()) < 3


def test_f39_decode_image_reads_a_grey_jpeg_as_three_equal_channels():
    src = H.gradient_rgb(60, 80)[..., 0]
    pic = _io().decode_image(H.encode_with_pillow(src, "JPEG", quality=95), max_megapixels=50)
    assert pic.rgb.shape == (60, 80, 3)
    assert np.array_equal(pic.rgb[..., 0], pic.rgb[..., 1])
    assert np.array_equal(pic.rgb[..., 1], pic.rgb[..., 2])
    assert float(np.abs(pic.rgb[..., 0].astype(float) - src).mean()) < 3


def test_f39_decode_image_reads_a_png_with_alpha():
    rgba = np.zeros((50, 70, 4), np.uint8)
    rgba[..., :3] = H.gradient_rgb(50, 70)
    rgba[..., 3] = np.tile(np.linspace(0, 255, 70).astype(np.uint8), (50, 1))
    pic = _io().decode_image(H.encode_with_pillow(rgba, "PNG"), max_megapixels=50)
    assert pic.alpha is not None and pic.alpha.dtype == np.uint8
    np.testing.assert_array_equal(pic.alpha, rgba[..., 3])
    visible = rgba[..., 3] > 0
    np.testing.assert_array_equal(pic.rgb[visible], rgba[..., :3][visible])


def test_f39_decode_image_reads_an_8_bit_tiff():
    src = H.gradient_rgb(40, 64)
    pic = _io().decode_image(H.encode_with_pillow(src, "TIFF"), max_megapixels=50)
    np.testing.assert_array_equal(pic.rgb, src)


def test_f39_decode_image_reduces_a_16_bit_rgb_tiff_to_8_bit():
    ramp = np.linspace(0, 65535, 256).astype(np.uint16)
    rgb16 = np.stack(
        [
            np.tile(ramp, (16, 1)),
            np.tile(ramp[::-1], (16, 1)),
            np.full((16, 256), 32896, np.uint16),
        ],
        -1,
    )
    pic = _io().decode_image(H.tiff16_rgb_bytes(rgb16), max_megapixels=50)
    assert pic.rgb.dtype == np.uint8 and pic.rgb.shape == (16, 256, 3)
    want = np.round(rgb16.astype(np.float64) / 257)
    assert float(np.abs(pic.rgb.astype(np.float64) - want).max()) <= 1


def test_f39_decode_image_reduces_a_16_bit_grey_tiff_to_8_bit():
    ramp = np.tile(np.linspace(0, 65535, 256).astype(np.uint16), (16, 1))
    pic = _io().decode_image(H.tiff16_grey_bytes(ramp), max_megapixels=50)
    assert pic.rgb.dtype == np.uint8 and pic.rgb.shape == (16, 256, 3)
    want = np.round(ramp.astype(np.float64) / 257)
    for c in range(3):
        assert float(np.abs(pic.rgb[..., c].astype(np.float64) - want).max()) <= 1


def test_f39_decode_image_reads_a_webp():
    src = H.gradient_rgb(48, 64)
    pic = _io().decode_image(H.encode_with_pillow(src, "WEBP", lossless=True), max_megapixels=50)
    np.testing.assert_array_equal(pic.rgb, src)


def test_f39_decode_image_turns_a_cmyk_jpeg_into_srgb():
    pic = _io().decode_image(H.cmyk_jpeg_bytes(40, 120), max_megapixels=50)
    assert pic.rgb.dtype == np.uint8 and pic.rgb.shape == (40, 120, 3)
    white, cyan, black = (pic.rgb[20, x].astype(int) for x in (20, 60, 100))
    assert (white > 230).all(), white
    assert cyan[0] < 60 and cyan[1] > 150 and cyan[2] > 150, cyan
    assert (black < 60).all(), black


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_f39_decode_image_converts_an_embedded_icc_profile_to_srgb(fmt):
    icc = H.swapped_primaries_icc()
    blocks = H.colour_blocks(30, 90)
    kw = {"quality": 95} if fmt == "JPEG" else {}
    data = H.encode_with_pillow(blocks, fmt, icc_profile=icc, **kw)
    pic = _io().decode_image(data, max_megapixels=50)
    red_in_file, green_in_file, blue_in_file = (pic.rgb[15, x].astype(int) for x in (15, 45, 75))
    # The profile swaps red and blue: stored red is sRGB blue, stored blue is sRGB red.
    assert red_in_file[2] > 200 and red_in_file[0] < 60, red_in_file
    assert blue_in_file[0] > 200 and blue_in_file[2] < 60, blue_in_file
    assert green_in_file[1] > 200 and green_in_file[0] < 60 and green_in_file[2] < 60, green_in_file


def test_f39_decode_image_accepts_a_picture_just_under_the_limit():
    src = H.gradient_rgb(200, 200)  # 0.04 megapixels
    pic = _io().decode_image(H.encode_with_pillow(src, "PNG"), max_megapixels=0.05)
    np.testing.assert_array_equal(pic.rgb, src)


def test_f39_decode_image_over_max_decode_megapixels_raises_image_too_large_error():
    m = _io()
    src = H.gradient_rgb(300, 300)  # 0.09 megapixels
    with pytest.raises(m.ImageTooLargeError):
        m.decode_image(H.encode_with_pillow(src, "PNG"), max_megapixels=0.05)


@pytest.mark.parametrize(("width", "height", "limit"), [(8000, 8000, 50), (30000, 30000, 100)])
def test_f39_an_image_over_the_limit_raises_image_too_large_error_without_being_decoded(
    monkeypatch, width, height, limit
):
    import cv2
    from PIL import ImageFile

    m = _io()
    decoded = []

    def _refuse(*args, **kwargs):
        decoded.append(args)
        raise AssertionError("pixels were decoded before the size was checked")

    monkeypatch.setattr(ImageFile.ImageFile, "load", _refuse)
    monkeypatch.setattr(Image.Image, "load", _refuse)
    monkeypatch.setattr(cv2, "imdecode", _refuse)

    with pytest.raises(m.ImageTooLargeError):
        m.decode_image(H.png_header_only(width, height), max_megapixels=limit)
    assert decoded == []


# ---------- encode_png ----------


def test_f39_encode_png_writes_8_bit_rgba():
    rgba = np.zeros((32, 48, 4), np.uint8)
    rgba[..., :3] = 255
    rgba[8:24, 8:40, 3] = 200
    data = _io().encode_png(rgba)
    ihdr = H.png_ihdr(data)
    assert (ihdr["width"], ihdr["height"]) == (48, 32)
    assert ihdr["bit_depth"] == 8 and ihdr["colour_type"] == 6
    np.testing.assert_array_equal(np.asarray(_pillow(data).convert("RGBA")), rgba)


def test_f39_an_alpha_channel_survives_a_round_trip():
    m = _io()
    rgba = np.zeros((40, 40, 4), np.uint8)
    rgba[..., :3] = H.gradient_rgb(40, 40)
    yy, xx = np.mgrid[0:40, 0:40]
    rgba[..., 3] = np.clip((xx + yy) * 4, 0, 255).astype(np.uint8)
    pic = m.decode_image(m.encode_png(rgba), max_megapixels=50)
    np.testing.assert_array_equal(pic.alpha, rgba[..., 3])
    visible = rgba[..., 3] > 0
    np.testing.assert_array_equal(pic.rgb[visible], rgba[..., :3][visible])


# ---------- viewing_copy (OUT-05) ----------


def test_f39_the_viewing_copy_of_a_large_original_is_a_png_of_1600_px():
    src = H.gradient_rgb(1800, 2400)
    out = _io().viewing_copy(H.encode_with_pillow(src, "JPEG", quality=90))
    w, h = _png_size(out)
    assert w == 1600 and abs(h - 1200) <= 1


def test_f39_the_viewing_copy_of_a_tall_original_is_1600_px_high():
    src = H.gradient_rgb(2000, 1000)
    out = _io().viewing_copy(H.encode_with_pillow(src, "PNG"))
    w, h = _png_size(out)
    assert h == 1600 and abs(w - 800) <= 1


def test_f39_the_viewing_copy_is_never_enlarged_a_300_px_original_stays_300_px():
    src = H.gradient_rgb(200, 300)
    out = _io().viewing_copy(H.encode_with_pillow(src, "JPEG", quality=90))
    assert _png_size(out) == (300, 200)


def test_f39_the_viewing_copy_keeps_a_png_originals_transparency():
    rgba = np.zeros((200, 300, 4), np.uint8)
    rgba[..., :3] = H.gradient_rgb(200, 300)
    rgba[:, 150:, 3] = 255
    rgba[:, 100:150, 3] = 128
    out = _io().viewing_copy(H.encode_with_pillow(rgba, "PNG"))
    im = _pillow(out)
    assert im.size == (300, 200)
    alpha = np.asarray(im.convert("RGBA"))[..., 3].astype(int)
    assert int(np.abs(alpha - rgba[..., 3]).max()) <= 1


def test_f39_the_viewing_copy_of_a_large_transparent_png_keeps_its_transparency():
    rgba = np.zeros((1000, 2000, 4), np.uint8)
    rgba[..., :3] = 255
    rgba[:, 1000:, 3] = 255
    out = _io().viewing_copy(H.encode_with_pillow(rgba, "PNG"))
    im = _pillow(out)
    assert im.size == (1600, 800)
    alpha = np.asarray(im.convert("RGBA"))[..., 3]
    assert int(alpha[:, :780].max()) == 0
    assert int(alpha[:, 820:].min()) == 255


# ---------- model_image (PIP-22) ----------


def _assert_model_png(data: bytes, max_px: int):
    ihdr = H.png_ihdr(data)
    assert ihdr["bit_depth"] == 8
    assert ihdr["colour_type"] in (2, 6), ihdr
    assert max(ihdr["width"], ihdr["height"]) <= max_px
    assert len(data) < H.FIVE_MB, f"{len(data)} bytes"
    im = _pillow(data)
    icc = im.info.get("icc_profile")
    if icc:
        desc = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc)))
        assert "srgb" in desc.lower(), f"a non-sRGB profile: {desc!r}"
    return im


def test_f39_a_16_bit_tiff_becomes_an_8_bit_srgb_png_within_the_limits_through_model_image():
    m = _io()
    h, w = 1700, 2300
    y, x = np.mgrid[0:h, 0:w]
    rgb16 = np.stack(
        [(x * 65535 // (w - 1)), (y * 65535 // (h - 1)), np.full((h, w), 20000)], -1
    ).astype(np.uint16)
    pic = m.decode_image(H.tiff16_rgb_bytes(rgb16), max_megapixels=50)
    im = _assert_model_png(m.model_image(pic, 1600), 1600)
    arr = np.asarray(im.convert("RGB")).astype(np.float64)
    assert abs(arr[..., 2].mean() - 20000 / 257) < 3
    assert abs(arr[..., 0].mean() - 127.5) < 3


def test_f39_a_cmyk_jpeg_becomes_an_8_bit_srgb_png_within_the_limits_through_model_image():
    m = _io()
    pic = m.decode_image(H.cmyk_jpeg_bytes(1500, 2100), max_megapixels=50)
    im = _assert_model_png(m.model_image(pic, 1600), 1600)
    arr = np.asarray(im.convert("RGB")).astype(int)
    hh, ww = arr.shape[:2]
    cyan = arr[hh // 2, ww // 2]
    assert cyan[0] < 60 and cyan[1] > 150 and cyan[2] > 150, cyan


def test_f39_model_image_keeps_a_noisy_picture_under_5_mb():
    m = _io()
    rng = np.random.default_rng(39)
    noise = rng.integers(0, 256, (1600, 1600, 3), dtype=np.uint8)
    pic = m.decode_image(H.encode_with_pillow(noise, "PNG", compress_level=1), max_megapixels=50)
    _assert_model_png(m.model_image(pic, 1600), 1600)
