"""F-39's test helpers: the prototype's parity references, read in place, and small images made
in the tests.

Nothing here is product code. The references in `prototype/parity/` are only read, never copied or
changed. Loaded by the F-39 acceptance tests by file path (see `load_helpers` in each test file).
"""

from __future__ import annotations

import io
import json
import struct
import zlib
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
PARITY = REPO / "prototype" / "parity"
YUNET_FILE = REPO / "models" / "face_detection_yunet_2023mar.onnx"
MODELS_README = REPO / "models" / "README.md"
EXAMPLES = ("charles-fillmore", "emilie-cady", "ernest-holmes")
CASES = {"fillmore": "charles-fillmore", "holmes": "ernest-holmes"}
FIVE_MB = 5_000_000

# The warp every warp reference uses (index.json, warp_linear / warp_cubic), as float32.
WARP = np.array([[1.02, 0.03, 1.5], [-0.03, 1.02, -2.0]], np.float32)


# ---------- the parity references ----------


def results() -> dict:
    return json.loads((PARITY / "results.json").read_text())


def sidecar(case: str, op: str) -> dict:
    return json.loads((PARITY / case / f"{op}.json").read_text())


def load_f32(case: str, op: str) -> np.ndarray:
    side = sidecar(case, op)
    return np.fromfile(PARITY / case / f"{op}.f32", dtype="<f4").reshape(side["shape"])


def original_png_bytes(tid: str) -> bytes:
    """One of the owner's three originals as the prototype decoded it (8-bit RGB PNG)."""
    return (PARITY / "inputs" / f"{tid}.rgb.png").read_bytes()


def original_rgb(tid: str) -> np.ndarray:
    """The same original as H x W x 3 uint8, decoded by Pillow (not by the code under test)."""
    return np.asarray(Image.open(PARITY / "inputs" / f"{tid}.rgb.png").convert("RGB"))


def gray8(grey01: np.ndarray) -> np.ndarray:
    """The prototype's 8-bit grey (same_photo.py, export_parity.py): truncated, not rounded."""
    return (np.clip(grey01, 0, 1) * 255).astype(np.uint8)


def yunet_sha256_from_readme() -> str:
    for line in MODELS_README.read_text().splitlines():
        if "face_detection_yunet_2023mar.onnx" in line and line.lstrip().startswith("|"):
            cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
            return cells[-1]
    raise AssertionError("models/README.md has no row for face_detection_yunet_2023mar.onnx")


# ---------- small images, made in the tests ----------


def gradient_rgb(h: int, w: int, seed: int = 0) -> np.ndarray:
    """A smooth colour picture with some texture, H x W x 3 uint8."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    r = 255 * x / max(w - 1, 1)
    g = 255 * y / max(h - 1, 1)
    b = 127 + 100 * np.sin(x / 17.0) * np.cos(y / 23.0)
    img = np.stack([r, g, b], -1) + rng.normal(0, 3, (h, w, 3))
    return np.clip(np.round(img), 0, 255).astype(np.uint8)


def encode_with_pillow(arr: np.ndarray, fmt: str, **kw) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, fmt, **kw)
    return buf.getvalue()


def tiff16_rgb_bytes(rgb16: np.ndarray) -> bytes:
    """A 16-bit RGB TIFF (written by OpenCV, which takes BGR)."""
    ok, enc = cv2.imencode(".tiff", np.ascontiguousarray(rgb16[..., ::-1]))
    assert ok
    return enc.tobytes()


def tiff16_grey_bytes(grey16: np.ndarray) -> bytes:
    """A 16-bit greyscale TIFF (Pillow mode I;16)."""
    assert grey16.dtype == np.uint16
    return encode_with_pillow(grey16, "TIFF")


def cmyk_jpeg_bytes(h: int = 40, w: int = 120) -> bytes:
    """Three blocks, left to right: white (no ink), pure cyan, pure black (K)."""
    a = np.zeros((h, w, 4), np.uint8)
    a[:, w // 3 : 2 * w // 3, 0] = 255
    a[:, 2 * w // 3 :, 3] = 255
    buf = io.BytesIO()
    Image.fromarray(a, "CMYK").save(buf, "JPEG", quality=95)
    return buf.getvalue()


def colour_blocks(h: int = 30, w: int = 90) -> np.ndarray:
    """Three blocks, left to right: pure red, pure green, pure blue (uint8 RGB)."""
    img = np.zeros((h, w, 3), np.uint8)
    img[:, : w // 3] = (255, 0, 0)
    img[:, w // 3 : 2 * w // 3] = (0, 255, 0)
    img[:, 2 * w // 3 :] = (0, 0, 255)
    return img


def _s15(v: float) -> bytes:
    return struct.pack(">i", int(round(v * 65536)))


def swapped_primaries_icc() -> bytes:
    """A small ICC v2 RGB display profile whose red and blue primaries are swapped against sRGB's.

    A pixel stored as pure red in this space is sRGB's blue, so a decoder that converts to sRGB
    turns red into blue, and one that ignores the profile leaves it red.
    """

    def xyz(x, y, z):
        return b"XYZ " + b"\0" * 4 + _s15(x) + _s15(y) + _s15(z)

    def curv(gamma):
        return (
            b"curv"
            + b"\0" * 4
            + struct.pack(">I", 1)
            + struct.pack(">H", int(round(gamma * 256)))
            + b"\0\0"
        )

    def desc(text):
        t = text.encode() + b"\0"
        return (
            b"desc" + b"\0" * 4 + struct.pack(">I", len(t)) + t + b"\0" * 8 + b"\0" * 3 + b"\0" * 67
        )

    red, green, blue = (0.4361, 0.2225, 0.0139), (0.3851, 0.7169, 0.0971), (0.1431, 0.0606, 0.7141)
    tags = [
        (b"desc", desc("f39 swapped primaries")),
        (b"cprt", b"text" + b"\0" * 4 + b"none\0"),
        (b"wtpt", xyz(0.9642, 1.0, 0.8249)),
        (b"rXYZ", xyz(*blue)),
        (b"gXYZ", xyz(*green)),
        (b"bXYZ", xyz(*red)),
        (b"rTRC", curv(2.2)),
        (b"gTRC", curv(2.2)),
        (b"bTRC", curv(2.2)),
    ]
    offset = 128 + 4 + 12 * len(tags)
    table, data = b"", b""
    for sig, body in tags:
        body += b"\0" * (-len(body) % 4)
        table += sig + struct.pack(">II", offset + len(data), len(body))
        data += body
    size = offset + len(data)
    header = (
        struct.pack(">I", size)
        + b"lcms"
        + bytes([2, 0x10, 0, 0])
        + b"mntr"
        + b"RGB "
        + b"XYZ "
        + b"\0" * 12
        + b"acsp"
        + b"APPL"
        + b"\0" * 24
        + _s15(0.9642)
        + _s15(1.0)
        + _s15(0.8249)
        + b"\0" * 48
    )
    assert len(header) == 128
    return header + struct.pack(">I", len(tags)) + table + data


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)


def png_header_only(width: int, height: int) -> bytes:
    """A PNG whose header claims width x height RGB but whose pixel data is only a few bytes.

    Its size can be read from the header; decoding it fails (truncated), so a decoder that checks
    the size first raises its size error, and one that decodes first fails some other way.
    """
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(b"\0" * 64))
        + _png_chunk(b"IEND", b"")
    )


def png_ihdr(data: bytes) -> dict:
    """Width, height, bit depth and colour type from a PNG's IHDR (2 = RGB, 6 = RGBA)."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    assert data[12:16] == b"IHDR"
    w, h, depth, colour = struct.unpack(">IIBB", data[16:26])
    return {"width": w, "height": h, "bit_depth": depth, "colour_type": colour}


def png_chunk_types(data: bytes) -> list[str]:
    out, pos = [], 8
    while pos + 8 <= len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        out.append(data[pos + 4 : pos + 8].decode("ascii", "replace"))
        pos += 12 + length
    return out
