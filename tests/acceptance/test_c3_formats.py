"""Batch C3, Neon R2-3 and R2-9 (io part): `portraits.imaging.io` regression tests (PIP-22, SRC-05).

Covers the accepted fixes in `brain/reviews/phases-1-4-round2-triage.md`:

- R2-3: `decode_image` (and so `viewing_copy`) reads GIF and JPEG 2000 as well as JPEG, PNG, TIFF
  and WebP: `imaging/io.py`'s `FORMATS` gains `"GIF"` and `"JPEG2000"` (Pillow's raster codecs).
  The adapters' lists stay as they are (*claude*): every extension in `sources/loc.py`'s and
  `sources/commons.py`'s `FORMATS` values, and Wellcome's `jpeg`, must decode. The test maps each
  extension to the Pillow format that writes it (`jpeg` JPEG, `png` PNG, `tiff` TIFF, `gif` GIF,
  `webp` WEBP, `jp2` JPEG2000); an extension an adapter adds later without a mapping here fails
  the test, so the two lists can't drift apart again. BMP and EPS stay refused (B3a's tests).
- R2-9 (io): `model_image(picture, max_px)` composites a picture with alpha onto white before
  encoding: the PNG is still mode `RGB`, a pixel with alpha 255 is `picture.rgb`, alpha 0 is
  (255, 255, 255), and a part-transparent pixel is `rgb * a/255 + 255 * (1 - a/255)` (within 2
  levels). The `Picture` given is not changed.

Fixtures in `tests/fixtures/c3/`, made once with Pillow from the 16 x 12 picture `_source()`
builds (four flat blocks: white, red (200, 30, 30), grey 128, black): `tiny.jp2` (a JP2 file, as
LoC serves `image/jp2`), `tiny.gif` (GIF87a) and `tiny-transparent.gif` (GIF89a, the black block
transparent). Each decodes to `_source()` exactly in Pillow.
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "c3"

# Each extension an adapter can pick -> the Pillow format that writes such a file.
PILLOW_FORMAT = {
    "jpeg": "JPEG",
    "png": "PNG",
    "tiff": "TIFF",
    "gif": "GIF",
    "webp": "WEBP",
    "jp2": "JPEG2000",
}


def _io():
    from portraits.imaging import io as imaging_io

    return imaging_io


def _source() -> np.ndarray:
    a = np.zeros((12, 16, 3), np.uint8)
    a[:6, :8] = (255, 255, 255)
    a[:6, 8:] = (200, 30, 30)
    a[6:, :8] = (128, 128, 128)
    return a


def _encoded(ext: str) -> bytes:
    if ext == "jp2":
        return (FIXTURES / "tiny.jp2").read_bytes()
    if ext == "gif":
        return (FIXTURES / "tiny.gif").read_bytes()
    buf = io.BytesIO()
    kwargs = {"quality": 95, "subsampling": 0} if ext == "jpeg" else {}
    kwargs = {"lossless": True} if ext == "webp" else kwargs
    Image.fromarray(_source()).save(buf, PILLOW_FORMAT[ext], **kwargs)
    return buf.getvalue()


def _adapter_extensions() -> set[str]:
    from portraits.sources import commons, loc

    return set(loc.FORMATS.values()) | set(commons.FORMATS.values()) | {"jpeg"}  # Wellcome: jpeg


# ---------- R2-3: GIF and JPEG 2000 ----------


def test_c3_decode_image_reads_a_jp2_file():
    """Neon R2-3: a JPEG 2000 (JP2) file, as LoC's `image/jp2` masters, decodes to 8-bit RGB."""
    pic = _io().decode_image((FIXTURES / "tiny.jp2").read_bytes())
    assert pic.rgb.dtype == np.uint8 and pic.rgb.shape == (12, 16, 3)
    assert pic.alpha is None
    np.testing.assert_allclose(pic.rgb.astype(int), _source().astype(int), rtol=0, atol=2)


def test_c3_decode_image_reads_a_gif_file():
    """Neon R2-3: a GIF, as LoC and Commons can pick, decodes to its colours."""
    pic = _io().decode_image((FIXTURES / "tiny.gif").read_bytes())
    assert pic.rgb.dtype == np.uint8 and pic.rgb.shape == (12, 16, 3)
    assert pic.alpha is None
    np.testing.assert_array_equal(pic.rgb, _source())


def test_c3_decode_image_keeps_a_gifs_transparency_as_alpha():
    """Neon R2-3: a GIF with a transparent colour decodes with alpha 0 there, 255 elsewhere."""
    pic = _io().decode_image((FIXTURES / "tiny-transparent.gif").read_bytes())
    assert pic.alpha is not None and pic.alpha.shape == (12, 16)
    black = (_source() == 0).all(axis=2)
    assert (pic.alpha[black] == 0).all()
    assert (pic.alpha[~black] == 255).all()
    np.testing.assert_array_equal(pic.rgb[~black], _source()[~black])


def test_c3_viewing_copy_of_a_large_jp2_master_is_a_png_at_most_1600_px():
    """Neon R2-3: `viewing_copy` of a JP2 master over 1,600 px gives a reduced PNG, no error."""
    a = np.zeros((90, 2000, 3), np.uint8)
    a[:, :1000] = (230, 220, 200)
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, "JPEG2000")
    im = Image.open(io.BytesIO(_io().viewing_copy(buf.getvalue())))
    assert im.format == "PNG"
    assert max(im.size) == 1600


def test_c3_every_format_an_adapter_can_pick_decodes():
    """Neon R2-3: each extension in the LoC and Commons `FORMATS` (and Wellcome's jpeg) decodes,
    so no candidate an adapter returns crashes `decode_image` or `viewing_copy`."""
    m = _io()
    exts = _adapter_extensions()
    unmapped = exts - set(PILLOW_FORMAT)
    assert not unmapped, f"an adapter picks a format this test can't write: {sorted(unmapped)}"
    failed = {}
    for ext in sorted(exts):
        data = _encoded(ext)
        try:
            pic = m.decode_image(data)
            view = Image.open(io.BytesIO(m.viewing_copy(data)))
        except Exception as e:  # noqa: BLE001 - the test reports every format that fails
            failed[ext] = f"{type(e).__name__}: {e}"
            continue
        if pic.rgb.shape != (12, 16, 3) or view.size != (16, 12):
            failed[ext] = f"decoded as {pic.rgb.shape}, viewing copy {view.size}"
            continue
        tol = 12 if ext == "jpeg" else 2
        diff = int(np.abs(pic.rgb.astype(int) - _source().astype(int)).max())
        if diff > tol:
            failed[ext] = f"pixels off by {diff}"
    assert not failed, failed


# ---------- R2-9 (io): model_image composites alpha onto white ----------


def test_c3_model_image_composites_alpha_onto_white():
    """Neon R2-9 (io): hidden pixels (alpha 0, here magenta junk) come out white, opaque ones
    keep their colour, and a part-transparent one is blended with white; the PNG is RGB."""
    m = _io()
    rgb = np.zeros((10, 30, 3), np.uint8)
    rgb[...] = (255, 0, 255)  # junk left under the erased background
    rgb[:, 20:] = (40, 90, 160)
    alpha = np.zeros((10, 30), np.uint8)
    alpha[:, 10:20] = 128
    alpha[:, 20:] = 255
    pic = m.Picture(rgb=rgb.copy(), alpha=alpha.copy())
    im = Image.open(io.BytesIO(m.model_image(pic, 100)))
    assert im.format == "PNG" and im.mode == "RGB"
    out = np.asarray(im).astype(int)
    assert out.shape == (10, 30, 3)
    np.testing.assert_allclose(out[:, :10], 255, rtol=0, atol=0)
    np.testing.assert_allclose(out[:, 20:], np.broadcast_to([40, 90, 160], (10, 10, 3)), atol=0)
    a = 128 / 255
    half = np.array([255 * a + 255 * (1 - a), 0 * a + 255 * (1 - a), 255 * a + 255 * (1 - a)])
    np.testing.assert_allclose(out[:, 10:20], np.broadcast_to(half, (10, 10, 3)), rtol=0, atol=2)
    # the picture given isn't changed
    np.testing.assert_array_equal(pic.rgb, rgb)
    np.testing.assert_array_equal(pic.alpha, alpha)


def test_c3_model_image_of_an_opaque_picture_is_unchanged():
    """Neon R2-9 (io): a picture without alpha is sent as it is."""
    m = _io()
    rgb = np.zeros((8, 12, 3), np.uint8)
    rgb[..., 1] = np.arange(12, dtype=np.uint8) * 20
    im = Image.open(io.BytesIO(m.model_image(m.Picture(rgb=rgb), 100)))
    assert im.mode == "RGB"
    np.testing.assert_array_equal(np.asarray(im), rgb)


@pytest.mark.parametrize("value", [0, 255])
def test_c3_model_image_with_uniform_alpha(value):
    """Neon R2-9 (io): all-hidden is all white; all-opaque is the picture's own colours."""
    m = _io()
    rgb = np.full((6, 6, 3), (10, 200, 30), np.uint8)
    pic = m.Picture(rgb=rgb, alpha=np.full((6, 6), value, np.uint8))
    out = np.asarray(Image.open(io.BytesIO(m.model_image(pic, 100))).convert("RGB"))
    want = np.full_like(rgb, 255) if value == 0 else rgb
    np.testing.assert_array_equal(out, want)
