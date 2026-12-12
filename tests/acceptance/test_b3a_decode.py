"""Batch B3a, Neon 3.1: `portraits.imaging.io` (PIP-22, OUT-05) regression tests.

Covers the accepted fix in `brain/reviews/phases-1-4-gemini-triage.md` (row 3.1):

- EXIF orientation is applied in `decode_image` (`ImageOps.exif_transpose` after the pixels are
  loaded, before the alpha channel is split), so `Picture.rgb` and `Picture.alpha` come out the
  way the picture is meant to be seen. Orientation 6 = turned 90 degrees clockwise
  (`numpy.rot90(stored, -1)`), 8 = 90 degrees counter-clockwise (`rot90(stored, 1)`), 3 = 180.
  (Pillow's TIFF reader already turns a TIFF itself and drops the tag, so the TIFF case passes
  today; it stays as a guard against turning a picture twice.)
- Only the raster formats JPEG, PNG, TIFF, WebP, GIF and JPEG 2000 are accepted
  (`Image.open(..., formats=...)`; GIF and JPEG 2000 since Neon R2-3, ruling 2026-12-12).
  Any other file (EPS, BMP) is refused with a `ValueError` or `OSError` (Pillow's
  `UnidentifiedImageError` is an `OSError`; the builder may wrap it), and no other plugin's code
  runs: Pillow's EPS reader is never opened or loaded (it can start Ghostscript).
- A picture whose size is zero in either direction is refused (`ValueError` or `OSError`), never
  returned as an empty `Picture`. Real files with a zero size are already refused by Pillow, so
  the test stands in a zero-size image for `PIL.Image.open` (the call `decode_image` makes).
- Pillow's own decompression-bomb guard follows the size limit `decode_image` is given (or the
  settings' `max_decode_megapixels` when none is): a picture under that limit decodes with no
  `DecompressionBombWarning` and no `DecompressionBombError`, whatever `Image.MAX_IMAGE_PIXELS`
  is. The tests lower `Image.MAX_IMAGE_PIXELS` to stand in for a 90-179 MP scan under the 100 MP
  setting. Any change `decode_image` makes to `Image.MAX_IMAGE_PIXELS` is undone before it
  returns. A picture over the limit is still refused with `ImageTooLargeError`.
- `model_image(picture, max_px)` sends opaque 8-bit RGB: a PNG of mode `RGB` whose pixels are
  `picture.rgb` composited onto white by its alpha (Neon R2-9, ruling 2026-12-12), and `max_px < 1`
  raises `ValueError` whose message names `max_px`, before any work.
- `grey(a)` handles a 2-D picture (returned as float32 0-1, uint8 divided by 255) and an RGBA
  picture (its first three channels; alpha ignored).
"""

from __future__ import annotations

import io
import warnings

import numpy as np
import pytest
from PIL import EpsImagePlugin, Image


def _io():
    from portraits.imaging import io as imaging_io

    return imaging_io


def _marked(w: int = 40, h: int = 24, alpha: bool = False) -> np.ndarray:
    """A black picture with a white 8 x 8 block in its top-left corner (and a grey band)."""
    a = np.zeros((h, w, 4 if alpha else 3), np.uint8)
    a[:8, :8, :3] = 255
    a[-4:, :, :3] = 128
    if alpha:
        a[..., 3] = 255
        a[:, -6:, 3] = 0  # transparent strip on the right
    return a


def _with_orientation(a: np.ndarray, fmt: str, orientation: int) -> bytes:
    im = Image.fromarray(a, "RGBA" if a.shape[2] == 4 else "RGB")
    buf = io.BytesIO()
    if fmt == "TIFF":
        im.save(buf, "TIFF", tiffinfo={274: orientation})
    else:
        exif = Image.Exif()
        exif[0x0112] = orientation
        kwargs = {"quality": 95} if fmt == "JPEG" else {}
        im.save(buf, fmt, exif=exif.tobytes(), **kwargs)
    return buf.getvalue()


_TURN = {6: lambda a: np.rot90(a, -1), 8: lambda a: np.rot90(a, 1), 3: lambda a: np.rot90(a, 2)}


# ---------- EXIF orientation ----------


@pytest.mark.parametrize("orientation", [6, 8, 3])
def test_b3a_decode_image_applies_exif_orientation_to_a_png(orientation):
    """Neon 3.1 (EXIF): a PNG carrying an orientation tag decodes the way it's meant to be seen."""
    src = _marked()
    pic = _io().decode_image(_with_orientation(src, "PNG", orientation))
    np.testing.assert_array_equal(pic.rgb, _TURN[orientation](src))


@pytest.mark.parametrize("fmt", ["JPEG", "TIFF"])
def test_b3a_decode_image_applies_exif_orientation_to_jpeg_and_tiff(fmt):
    """Neon 3.1 (EXIF): Commons/LoC JPEGs and TIFFs turned 90 degrees by the camera."""
    src = _marked()
    pic = _io().decode_image(_with_orientation(src, fmt, 6))
    want = _TURN[6](src)
    assert pic.rgb.shape == want.shape  # 40 high, 24 wide
    np.testing.assert_allclose(pic.rgb.astype(int), want.astype(int), rtol=0, atol=60)
    assert pic.rgb[:6, -6:].min() > 180  # the white block is now top-right


def test_b3a_decode_image_turns_the_alpha_channel_with_the_picture():
    """Neon 3.1 (EXIF): orientation is applied before the alpha channel is split off."""
    src = _marked(alpha=True)
    pic = _io().decode_image(_with_orientation(src, "PNG", 6))
    want = _TURN[6](src)
    np.testing.assert_array_equal(pic.rgb, want[..., :3])
    assert pic.alpha is not None
    np.testing.assert_array_equal(pic.alpha, want[..., 3])


# ---------- formats ----------

_EPS = (
    b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\n"
    b"newpath 0 0 moveto 10 10 lineto stroke\nshowpage\n%%EOF\n"
)


def test_b3a_decode_image_refuses_an_eps_without_running_pillows_eps_reader(monkeypatch):
    """Neon 3.1 (formats): EPS is refused at open; Pillow's EPS plugin (Ghostscript) never runs."""
    ran = []
    real_open = EpsImagePlugin.EpsImageFile._open

    def spy_open(self, *args, **kwargs):
        ran.append("_open")
        return real_open(self, *args, **kwargs)

    def spy_load(self, *args, **kwargs):
        ran.append("load")
        raise OSError("Ghostscript would have run here")

    monkeypatch.setattr(EpsImagePlugin.EpsImageFile, "_open", spy_open)
    monkeypatch.setattr(EpsImagePlugin.EpsImageFile, "load", spy_load)
    with pytest.raises((ValueError, OSError)):
        _io().decode_image(_EPS)
    assert ran == [], f"Pillow's EPS reader ran: {ran}"


@pytest.mark.parametrize(("fmt", "accepted"), [("BMP", False), ("GIF", True), ("JPEG2000", True)])
def test_b3a_decode_image_accepts_only_jpeg_png_tiff_and_webp(fmt, accepted):
    """Neon 3.1 (formats): a raster file outside JPEG/PNG/TIFF/WebP/GIF/JPEG 2000 is refused,
    not decoded; GIF and JPEG 2000 decode (Neon R2-3, ruling 2026-12-12)."""
    buf = io.BytesIO()
    Image.fromarray(_marked()).save(buf, fmt)
    if accepted:
        pic = _io().decode_image(buf.getvalue())
        np.testing.assert_array_equal(pic.rgb, _marked())
        return
    with pytest.raises((ValueError, OSError)):
        _io().decode_image(buf.getvalue())


# ---------- zero size ----------


@pytest.mark.parametrize("size", [(0, 5), (5, 0)])
def test_b3a_decode_image_refuses_a_picture_of_zero_size(monkeypatch, size):
    """Neon 3.1 (zero size): width or height 0 is refused, never returned as an empty Picture."""
    buf = io.BytesIO()
    Image.fromarray(_marked()).save(buf, "PNG")
    opened = []

    def fake_open(fp, mode="r", formats=None):
        opened.append(formats)
        im = Image.new("RGB", size)
        im.format = "PNG"
        return im

    monkeypatch.setattr(Image, "open", fake_open)
    result = None
    with pytest.raises((ValueError, OSError)):
        result = _io().decode_image(buf.getvalue())
    assert opened, "decode_image didn't open the picture through PIL.Image.open"
    assert result is None


# ---------- Pillow's bomb limit follows the settings ----------


def _png(w: int, h: int) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.full((h, w, 3), 90, np.uint8)).save(buf, "PNG")
    return buf.getvalue()


@pytest.mark.parametrize("side", [40, 50])  # 1,600 px: warning range; 2,500 px: error range
def test_b3a_no_decompression_bomb_warning_for_a_picture_under_the_given_limit(monkeypatch, side):
    """Neon 3.1 (bomb limit): Pillow's ~89.5 MP default doesn't fire under our 1 MP limit."""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        pic = _io().decode_image(_png(side, side), max_megapixels=1.0)
    assert pic.rgb.shape == (side, side, 3)
    assert Image.MAX_IMAGE_PIXELS == 1000, "decode_image left Pillow's limit changed"


def test_b3a_no_decompression_bomb_warning_under_the_settings_limit(monkeypatch):
    """Neon 3.1 (bomb limit): with no limit given, the settings' max_decode_megapixels rules."""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        pic = _io().decode_image(_png(40, 40))
    assert pic.rgb.shape == (40, 40, 3)
    assert Image.MAX_IMAGE_PIXELS == 1000


def test_b3a_a_picture_over_the_given_limit_is_still_refused(monkeypatch):
    """Neon 3.1 (bomb limit): raising Pillow's guard doesn't let an over-limit picture through."""
    m = _io()
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10**9)
    with pytest.raises(m.ImageTooLargeError):
        m.decode_image(_png(50, 50), max_megapixels=0.002)
    assert Image.MAX_IMAGE_PIXELS == 10**9


# ---------- model_image ----------


def test_b3a_model_image_sends_opaque_8_bit_rgb_for_a_picture_with_alpha():
    """Neon 3.1 (model_image): models get opaque 8-bit RGB, the picture composited onto white
    by its alpha (Neon R2-9, ruling 2026-12-12)."""
    m = _io()
    rgb = np.zeros((12, 20, 3), np.uint8)
    rgb[..., 0] = np.arange(20, dtype=np.uint8) * 12
    rgb[..., 1] = 70
    alpha = np.zeros((12, 20), np.uint8)
    alpha[:, :10] = 255
    im = Image.open(io.BytesIO(m.model_image(m.Picture(rgb=rgb, alpha=alpha), 100)))
    assert im.format == "PNG"
    assert im.mode == "RGB"
    want = rgb.copy()
    want[alpha == 0] = 255
    np.testing.assert_array_equal(np.asarray(im), want)


@pytest.mark.parametrize("max_px", [0, -1, -500])
def test_b3a_model_image_refuses_max_px_below_1(max_px):
    """Neon 3.1 (model_image): max_px < 1 is a ValueError naming max_px."""
    m = _io()
    with pytest.raises(ValueError, match="max_px"):
        m.model_image(m.Picture(rgb=np.zeros((8, 8, 3), np.uint8)), max_px)


def test_b3a_model_image_with_max_px_1_still_gives_a_png():
    """Neon 3.1 (model_image): the smallest valid max_px works."""
    m = _io()
    im = Image.open(io.BytesIO(m.model_image(m.Picture(rgb=np.zeros((8, 4, 3), np.uint8)), 1)))
    assert max(im.size) == 1 and im.mode == "RGB"


# ---------- grey ----------


def test_b3a_grey_of_a_2d_picture_is_the_picture_itself_0_to_1():
    """Neon 3.1 (grey): a 2-D uint8 picture is divided by 255; a 2-D float one is kept."""
    g = _io().grey
    a = np.arange(48, dtype=np.uint8).reshape(6, 8) * 5
    out = g(a)
    assert out.shape == (6, 8) and out.dtype == np.float32
    np.testing.assert_allclose(out, a / 255, rtol=0, atol=1e-6)
    f = (a / 255).astype(np.float32)
    np.testing.assert_allclose(g(f), f, rtol=0, atol=1e-6)


@pytest.mark.parametrize("dtype", [np.uint8, np.float32])
def test_b3a_grey_of_an_rgba_picture_ignores_alpha(dtype):
    """Neon 3.1 (grey): RGBA is greyed from its first three channels."""
    g = _io().grey
    rng = np.random.default_rng(3)
    rgba = rng.integers(0, 256, (6, 8, 4)).astype(np.uint8)
    if dtype is np.float32:
        rgba = (rgba / 255).astype(np.float32)
    out = g(rgba)
    assert out.shape == (6, 8) and out.dtype == np.float32
    np.testing.assert_allclose(out, g(np.ascontiguousarray(rgba[..., :3])), rtol=0, atol=1e-6)
