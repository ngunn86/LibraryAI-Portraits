"""Helpers for F-21's acceptance tests: F-17's helpers (read-only), the canned answers, the draft,
the original's viewing copy, the owner's three targets, pictures on the page colour, and a PNG
header reader. Nothing here writes a file; images are read in place."""

from __future__ import annotations

import copy
import importlib.util
import io
import json
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TARGETS = ROOT / "design" / "portraits" / "targets"
ORIGINALS = ROOT / "design" / "portraits" / "originals"
VERSIONS = ROOT / "prototype" / "out" / "versions"
EXAMPLES = ("charles-fillmore", "emilie-cady", "ernest-holmes")
CRITERIA = ("outline", "cutout", "texture", "likeness", "crop")
PAGE = (28, 30, 38)  # check_page_rgb's committed value (PIP-09)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 5 * 1024 * 1024


def f17():
    """F-17's test helpers, read-only (shared under the name F-17's own tests use)."""
    name = "f17_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "tests" / "fixtures" / "f17" / "f17_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def canned(name: str) -> dict:
    data = json.loads((HERE / "canned_answers.json").read_text(encoding="utf-8"))
    return copy.deepcopy(data[name])


# --- images --------------------------------------------------------------------------------


def rgba(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.array(im.convert("RGBA"), np.uint8)


def draft(tid: str = "charles-fillmore", size: int = 1000) -> np.ndarray:
    """The prototype's white version of an example (H x W x 4 uint8), standing in for a draft."""
    return rgba(VERSIONS / tid / f"white-{size}.png")


def target(tid: str) -> np.ndarray:
    return rgba(TARGETS / f"{tid}.png")


def original_file(tid: str = "charles-fillmore") -> bytes:
    (path,) = sorted(ORIGINALS.glob(f"{tid}.*"))
    return path.read_bytes()


def viewing(tid: str = "charles-fillmore") -> bytes:
    """The original's viewing copy (OUT-05), by F-39's `viewing_copy`."""
    from portraits.imaging.io import viewing_copy

    return viewing_copy(original_file(tid))


def on_page(rgba_img: np.ndarray, page=PAGE) -> np.ndarray:
    """An RGBA picture laid over the page colour, as float RGB (H x W x 3)."""
    a = rgba_img[..., 3:4].astype(np.float64) / 255.0
    return rgba_img[..., :3].astype(np.float64) * a + np.asarray(page, np.float64) * (1.0 - a)


def decode(png: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(png))
    img.load()
    return img


def sent_rgb(png: bytes) -> np.ndarray:
    """A sent image as float RGB; it must be opaque if it has an alpha channel."""
    img = decode(png)
    if "A" in img.getbands():
        alpha = np.asarray(img.getchannel("A"))
        assert alpha.min() == 255, "an image on the page colour must be opaque"
    return np.asarray(img.convert("RGB"), np.float64)


def ihdr(png: bytes) -> tuple[int, int, int, int]:
    """(width, height, bit depth, colour type) from a PNG's header."""
    assert png[:8] == PNG_SIGNATURE, "not a PNG"
    assert png[12:16] == b"IHDR"
    width, height, depth, colour = struct.unpack(">IIBB", png[16:26])
    return width, height, depth, colour


def noisy_tiff(width: int, height: int, seed: int = 5) -> bytes:
    """A noisy RGB TIFF: too large in pixels, and still over 5 MB as a PNG at 1,600 px."""
    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr, "RGB").save(buf, format="TIFF")
    return buf.getvalue()


def smooth_rgb_png(width: int, height: int) -> bytes:
    """A smooth, recognisable RGB picture as PNG bytes (an original that's easy to compare)."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    arr = np.stack(
        [xx / width * 230, yy / height * 230, (xx + yy) / (width + height) * 200 + 20], axis=-1
    )
    buf = io.BytesIO()
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").save(buf, format="PNG")
    return buf.getvalue()
