"""Helpers for batch C5's regression tests (Gemini Neon's round 2 audit, R2-4, R2-11, R2-13, the
model client's parts): F-17's helpers loaded read-only, a cloud context on F-17's
`RecordingHttp`, model requests, image answers carrying any data URL, and the pictures the
image tests need (a truncated PNG, a JPEG with an EXIF orientation, RGBA PNG and WebP).
"""

from __future__ import annotations

import base64
import importlib.util
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image

FIXTURES = Path(__file__).resolve().parents[1]

TEACHER = "emma-curtis-hopkins"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def f17():
    return _load("f17_helpers", FIXTURES / "f17" / "f17_helpers.py")


h = f17()


# --- contexts and requests -----------------------------------------------------------------


def cloud_ctx(tmp_path, monkeypatch, respond, *, overrides=None, post_seconds=0.0):
    """A context with the cloud on (the fake key in the test's secrets file), the pre-check
    routed to the cloud, F-17's `RecordingHttp` answering with `respond`, and a fake clock."""
    ov = {"models.steps.precheck.route": "cloud"}
    ov.update(overrides or {})
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=True, overrides=ov)
    clock = h.FakeClock()
    http = h.RecordingHttp(respond, clock=clock, post_seconds=post_seconds)
    ctx = h.make_ctx(settings, env, http=http, clock=clock)
    h.add_teacher(ctx.db, TEACHER)
    return ctx, http, clock


def json_request(run_id, **changes):
    from portraits.models.client import ModelRequest

    args = {
        "step": "precheck",
        "prompt_name": "precheck.md",
        "prompt_version": "2",
        "text": "Is this photograph usable? Answer in the schema.",
        "schema": h.SCHEMA,
        "images": [h.png(64, 48, seed=1)],
        "teacher_id": TEACHER,
        "run_id": run_id,
    }
    args.update(changes)
    return ModelRequest(**args)


def image_request(run_id, **changes):
    from portraits.models.client import ModelRequest

    args = {
        "step": "enhance",
        "prompt_name": "enhance_keyed.md",
        "prompt_version": "1",
        "text": "Restore this photograph.",
        "schema": None,
        "images": [h.png(300, 400, seed=12)],
        "teacher_id": TEACHER,
        "run_id": run_id,
    }
    args.update(changes)
    return ModelRequest(**args)


def answers(*items):
    """A `respond` giving `items` in turn (an exception in the list is raised)."""
    it = iter(items)

    def respond(url, body, headers):
        item = next(it)
        if isinstance(item, BaseException):
            raise item
        return item

    return respond


# --- image answers -------------------------------------------------------------------------


def data_url(mime: str, data: bytes) -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def image_answer(url: str, *, cost: float = 0.134) -> dict:
    """OpenRouter's image answer (F-17's fixture) carrying `url` as its first image."""
    data = h.openrouter_image_answer(h.png(8, 8, seed=99), cost=cost)
    data["choices"][0]["message"]["images"][0]["image_url"]["url"] = url
    return data


def truncated_png(width: int = 96, height: int = 96, *, seed: int = 21) -> bytes:
    """A PNG cut in half: the signature and IHDR are whole, the pixels are not."""
    whole = h.png(width, height, seed=seed)
    cut = whole[: len(whole) // 2]
    assert cut.startswith(b"\x89PNG\r\n\x1a\n") and cut[12:16] == b"IHDR"
    return cut


def jpeg_with_orientation(width: int, height: int, orientation: int, *, seed: int = 5) -> bytes:
    """A JPEG of smooth bands (so JPEG keeps them) whose EXIF says `orientation`."""
    rng = np.random.default_rng(seed)
    base = rng.integers(0, 256, size=(4, 3, 3), dtype=np.uint8)
    arr = np.kron(base, np.ones((height // 4, width // 3, 1), np.uint8))
    img = Image.fromarray(np.ascontiguousarray(arr), "RGB")
    exif = img.getexif()
    exif[0x0112] = orientation
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95, exif=exif.tobytes())
    return buf.getvalue()


def half_transparent(fmt: str, width: int = 64, height: int = 48) -> bytes:
    """An RGBA picture: its left half opaque black, its right half fully transparent (black
    underneath), saved as `fmt` (PNG, or lossless WEBP)."""
    arr = np.zeros((height, width, 4), np.uint8)
    arr[:, : width // 2, 3] = 255
    img = Image.fromarray(arr, "RGBA")
    buf = io.BytesIO()
    if fmt == "WEBP":
        img.save(buf, format="WEBP", lossless=True, exact=True)
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


def png_pixels(data: bytes) -> tuple[Image.Image, np.ndarray]:
    """Open an answer's image and check it is a whole, clean 8-bit PNG; return it and its
    pixels."""
    assert data.startswith(b"\x89PNG\r\n\x1a\n"), "the answer's image is not a PNG"
    assert data[24] == 8, f"the answer's PNG is {data[24]}-bit, not 8-bit"
    with Image.open(io.BytesIO(data)) as img:
        assert img.format == "PNG"
        img.load()  # a truncated PNG fails here
        # upright already: no EXIF orientation left for a later reader to turn again
        assert img.getexif().get(0x0112, 1) == 1
        return img.copy(), np.asarray(img)


def cache_rows(db) -> int:
    return h.count(db, "step_cache")
