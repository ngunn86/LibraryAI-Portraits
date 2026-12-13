"""Image files in and out: decoding to 8-bit sRGB, previews, PNG, grey, the viewing copy, model
images."""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps

from portraits.config import SETTINGS

VIEWING_MAX_PX = 1600  # OUT-05
MODEL_MAX_BYTES = 5_000_000  # PIP-22: every image sent to a model server is under 5 MB
_GREY_WEIGHTS = np.array([0.299, 0.587, 0.114], np.float32)
_SRGB = ImageCms.createProfile("sRGB")
# Raster formats only: no other Pillow plugin (EPS would start Ghostscript) ever reads our input.
# GIF and JPEG 2000 are here because the LoC and Commons adapters can pick them (R2-3).
FORMATS = ("JPEG", "PNG", "TIFF", "WEBP", "GIF", "JPEG2000")


class ImageTooLargeError(ValueError):
    """The picture's header says it is over `max_decode_megapixels`; it was not decoded."""


@dataclass(frozen=True)
class Picture:
    """A decoded picture: `rgb` H x W x 3 uint8 in sRGB, `alpha` H x W uint8 or None."""

    rgb: np.ndarray
    alpha: np.ndarray | None = None

    @property
    def width(self) -> int:
        return int(self.rgb.shape[1])

    @property
    def height(self) -> int:
        return int(self.rgb.shape[0])

    def to_pil(self) -> Image.Image:
        if self.alpha is None:
            return Image.fromarray(np.ascontiguousarray(self.rgb), "RGB")
        return Image.fromarray(np.dstack([self.rgb, self.alpha]), "RGBA")


def _too_large(width: int, height: int, limit: float) -> ImageTooLargeError:
    mp = width * height / 1e6
    return ImageTooLargeError(
        f"the picture is {width} x {height} ({mp:.1f} megapixels), over the limit of {limit:g}"
    )


def _sixteen_to_eight(a: np.ndarray) -> np.ndarray:
    return np.round(np.clip(a.astype(np.float64), 0, 65535) / 257).astype(np.uint8)


def _is_srgb(profile: ImageCms.ImageCmsProfile) -> bool:
    try:
        return "srgb" in ImageCms.getProfileDescription(profile).lower()
    except ImageCms.PyCMSError:
        return False


def _open_and_load(data: bytes, limit: float) -> Image.Image:
    """Open (header only), refuse a zero or over-limit size, then decode the pixels.

    Pillow's own bomb guard is set to our limit while this runs, so it neither warns about a
    picture we accept nor stops one under the limit; our own check below gives the error. The
    module-wide value is put back afterwards (decoding isn't run from several threads at once).
    """
    saved = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max(1, int(limit * 1e6))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            # Image.open reads only the header; the pixels are decoded by load() below.
            im = Image.open(io.BytesIO(data), formats=FORMATS)
            width, height = im.size
            if width <= 0 or height <= 0:
                raise ValueError(f"the picture has no pixels ({width} x {height})")
            if width * height > limit * 1e6:
                raise _too_large(width, height, limit)
            im.load()
    except Image.DecompressionBombError as e:
        # Pillow's guard fires at open for a picture over twice the limit.
        raise ImageTooLargeError(f"the picture is too large to decode ({e})") from None
    finally:
        Image.MAX_IMAGE_PIXELS = saved
    return im


def decode_image(data: bytes, max_megapixels: float | None = None) -> Picture:
    """Decode a JPEG, PNG, TIFF, WebP, GIF or JPEG 2000 to 8-bit sRGB, upright, refusing one over
    the size limit first."""
    if max_megapixels is None:
        max_megapixels = SETTINGS.value("max_decode_megapixels")
    limit = float(max_megapixels)
    im = _open_and_load(data, limit)
    icc = im.info.get("icc_profile")
    # Turn the picture the way its EXIF orientation says, before the alpha channel is split off.
    ImageOps.exif_transpose(im, in_place=True)

    # Bring every mode to L, LA, RGB, RGBA or CMYK, 8 bits a sample.
    mode = im.mode
    if mode.startswith("I;16") or mode == "I":
        im = Image.fromarray(_sixteen_to_eight(np.asarray(im)), "L")
    elif mode == "1":
        im = im.convert("L")
    elif mode in ("P", "PA"):
        im = im.convert("RGBA" if mode == "PA" or "transparency" in im.info else "RGB")
    elif mode in ("L", "RGB") and "transparency" in im.info:
        im = im.convert(mode + "A")
    elif mode not in ("L", "LA", "RGB", "RGBA", "CMYK"):
        im = im.convert("RGBA" if "A" in mode else "RGB")

    alpha = None
    if im.mode in ("LA", "RGBA"):
        alpha = np.array(im.getchannel("A"), np.uint8)
        im = im.convert(im.mode[:-1])

    if icc:
        try:
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            if not _is_srgb(src):
                im = ImageCms.profileToProfile(im, src, _SRGB, outputMode="RGB")
        except (ImageCms.PyCMSError, OSError, ValueError):
            pass  # a broken or mismatched profile: decode as if untagged
    rgb = np.array(im.convert("RGB"), np.uint8)
    return Picture(rgb=rgb, alpha=alpha)


def encode_png(rgba: np.ndarray) -> bytes:
    """An H x W x 4 uint8 array as an 8-bit RGBA PNG."""
    a = np.ascontiguousarray(rgba, dtype=np.uint8)
    if a.ndim != 3 or a.shape[2] != 4:
        raise ValueError(f"encode_png wants H x W x 4, got {a.shape}")
    buf = io.BytesIO()
    Image.fromarray(a, "RGBA").save(buf, "PNG")
    return buf.getvalue()


def grey(rgb: np.ndarray) -> np.ndarray:
    """L = 0.299 R + 0.587 G + 0.114 B as float32 0-1 (uint8 is divided by 255 first).

    A 2-D picture is already grey; an RGBA one is greyed from its first three channels.
    """
    a = np.asarray(rgb)
    a = a.astype(np.float32) / 255 if a.dtype == np.uint8 else a.astype(np.float32)
    if a.ndim == 2:
        return a
    return (a[..., :3] @ _GREY_WEIGHTS).astype(np.float32)


def _fit(im: Image.Image, max_px: int) -> Image.Image:
    """Reduce so the long side is at most max_px; never enlarge. RGBA is resized premultiplied."""
    w, h = im.size
    if max(w, h) <= max_px:
        return im
    s = max_px / max(w, h)
    size = (max_px, max(1, round(h * s))) if w >= h else (max(1, round(w * s)), max_px)
    return im.resize(size, Image.LANCZOS)


def _png(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def viewing_copy(data: bytes) -> bytes:
    """The original's viewing copy (OUT-05): a PNG at most 1,600 px, never enlarged, alpha kept."""
    return _png(_fit(decode_image(data).to_pil(), VIEWING_MAX_PX))


def _on_white(picture: Picture) -> np.ndarray:
    """The picture's RGB composited onto white by its alpha (a new array; the picture is kept)."""
    if picture.alpha is None:
        return picture.rgb
    a = picture.alpha.astype(np.float32)[..., None] / 255
    out = picture.rgb.astype(np.float32) * a + 255 * (1 - a)
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def decode_preview(data: bytes, max_px: int, max_megapixels: float | None = None) -> np.ndarray:
    """A source's preview as the pipeline keeps it (F-11's `Copy.image`): decoded by
    `decode_image` (the format list, the size limit, upright, 16-bit scaled), composited onto
    white, RGB uint8, at most `max_px` on its long side and never enlarged (PIP-22, Neon 5.12)."""
    if max_px < 1:
        raise ValueError(f"max_px must be at least 1, got {max_px}")
    a = _on_white(decode_image(data, max_megapixels))
    h, w = a.shape[:2]
    if max(h, w) > max_px:
        s = max_px / max(h, w)
        size = (max(1, round(w * s)), max(1, round(h * s)))
        a = cv2.resize(np.ascontiguousarray(a), size, interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(a, dtype=np.uint8)


def model_image(picture: Picture, max_px: int) -> bytes:
    """An opaque 8-bit sRGB PNG for a model (PIP-22): at most max_px on its long side and under
    5 MB. A picture with alpha is composited onto white first (R2-9), so hidden pixels don't
    show."""
    if max_px < 1:
        raise ValueError(f"max_px must be at least 1, got {max_px}")
    im = Picture(rgb=_on_white(picture)).to_pil()
    side = min(max_px, max(im.size))
    while True:
        data = _png(_fit(im, side))
        if len(data) < MODEL_MAX_BYTES or side <= 64:
            return data
        side = int(side * 0.85)
