"""Image files in and out: decoding to 8-bit sRGB, PNG, grey, the viewing copy, model images."""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageCms

from portraits.config import SETTINGS

VIEWING_MAX_PX = 1600  # OUT-05
MODEL_MAX_BYTES = 5_000_000  # PIP-22: every image sent to a model server is under 5 MB
_GREY_WEIGHTS = np.array([0.299, 0.587, 0.114], np.float32)
_SRGB = ImageCms.createProfile("sRGB")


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


def decode_image(data: bytes, max_megapixels: float | None = None) -> Picture:
    """Decode a JPEG, PNG, TIFF or WebP to 8-bit sRGB, refusing one over the size limit first."""
    if max_megapixels is None:
        max_megapixels = SETTINGS.value("max_decode_megapixels")
    limit = float(max_megapixels)
    try:
        # Image.open reads only the header; the pixels are decoded by load() below.
        im = Image.open(io.BytesIO(data))
    except Image.DecompressionBombError as e:
        # Pillow's own guard fires (at open) for pictures far beyond any sensible limit.
        raise ImageTooLargeError(f"the picture is too large to decode ({e})") from None
    width, height = im.size
    if width * height > limit * 1e6:
        raise _too_large(width, height, limit)
    icc = im.info.get("icc_profile")
    try:
        im.load()
    except Image.DecompressionBombError as e:
        raise ImageTooLargeError(f"the picture is too large to decode ({e})") from None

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
    """L = 0.299 R + 0.587 G + 0.114 B as float32 0-1 (uint8 is divided by 255 first)."""
    a = np.asarray(rgb)
    a = a.astype(np.float32) / 255 if a.dtype == np.uint8 else a.astype(np.float32)
    return (a @ _GREY_WEIGHTS).astype(np.float32)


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


def model_image(picture: Picture, max_px: int) -> bytes:
    """An 8-bit sRGB PNG for a model (PIP-22): at most max_px on its long side and under 5 MB."""
    im = picture.to_pil()
    side = min(max_px, max(im.size))
    while True:
        data = _png(_fit(im, side))
        if len(data) < MODEL_MAX_BYTES or side <= 64:
            return data
        side = int(side * 0.85)
