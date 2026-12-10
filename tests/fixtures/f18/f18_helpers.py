"""Helpers for F-18's acceptance tests: canned verdicts, candidates, preview images, teachers and
contexts. Nothing here is product code.

- Candidates are a plain dataclass with the attributes `precheck` reads (see the tests'
  docstring): `candidate_id`, `teacher_id`, `preview` (the preview file's bytes, as fetched),
  `width` and `height` (the original's full size from the source's metadata, or None), and
  `run_id` (the run making the portrait, or None; conductor's ruling 2026-12-10).
- Previews are made here in memory: the owner's three originals read in place from
  `prototype/parity/inputs/` (Fillmore and Cady are printed screens, Holmes isn't: F-13), a
  synthetic screened print and a clean synthetic picture built with F-13's helpers (read-only),
  a 16-bit TIFF and an oversized JPEG.
- F-17's helpers (`tests/fixtures/f17/f17_helpers.py`, read-only) give the settings, the
  recording HTTP port and the llama-server and OpenRouter reply shapes for the tests that use
  F-17's real client.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
PARITY_INPUTS = ROOT / "prototype" / "parity" / "inputs"

# The teachers the tests use, as F-04's `teachers` rows: (teacher_id, name, aliases).
TEACHERS = {
    "charles-fillmore": ("Charles Fillmore", ["Charles Sherlock Fillmore"]),
    "ernest-holmes": ("Ernest Holmes", ["Ernest Shurtleff Holmes"]),
    "emilie-cady": ("H. Emilie Cady", ["Harriet Emilie Cady"]),
}


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    was = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


def f17():
    """F-17's test helpers (read-only)."""
    return _load("f17_helpers", ROOT / "tests" / "fixtures" / "f17" / "f17_helpers.py")


def f13():
    """F-13's test helpers (read-only)."""
    return _load("f13_helpers", ROOT / "tests" / "fixtures" / "f13" / "f13_helpers.py")


# --- canned verdicts -----------------------------------------------------------------------


def canned(name: str, **changes) -> dict:
    """A deep copy of one canned answer, with fields changed."""
    data = json.loads((HERE / "canned_verdicts.json").read_text(encoding="utf-8"))
    answer = copy.deepcopy(data[name])
    answer.update(changes)
    return answer


def all_canned() -> dict[str, dict]:
    data = json.loads((HERE / "canned_verdicts.json").read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


# --- candidates and previews ---------------------------------------------------------------


@dataclass(eq=False)
class Candidate:
    candidate_id: str
    teacher_id: str
    preview: bytes
    width: int | None
    height: int | None
    run_id: int | None = None


def candidate(
    preview: bytes,
    *,
    teacher_id="charles-fillmore",
    width=1000,
    height=1400,
    key=None,
    run_id=None,
):
    cid = key or "cand-" + hashlib.sha256(preview).hexdigest()[:12]
    return Candidate(cid, teacher_id, preview, width, height, run_id)


def start_run(db) -> int:
    """A started run row (F-04's `runs`, through F-17's helper); its `run_id`."""
    return f17().add_run(db)


def encode(arr: np.ndarray, fmt: str = "PNG", **save) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(arr)).save(buf, format=fmt, **save)
    return buf.getvalue()


def example_preview(name: str) -> bytes:
    """One of the owner's three originals (`prototype/parity/inputs/<name>.rgb.png`), its bytes."""
    return (PARITY_INPUTS / f"{name}.rgb.png").read_bytes()


def screened_print_preview() -> bytes:
    """A synthetic screened print, 280 x 360 px, as an 8-bit grey PNG: F-13's soft picture with a
    two-direction lattice of 0.19 cycles/px at 37 degrees over it (as F-13's own synthetic
    screen)."""
    h = f13()
    base = h.smooth_base(360, 280)
    scr = np.clip(base + 0.08 * h.lattice(360, 280, 0.19, 37.0), 0, 1)
    return encode(np.round(scr * 255).astype(np.uint8))


def clean_preview(width: int = 280, height: int = 360, *, seed: int = 18) -> bytes:
    """A clean, photo-like synthetic picture (no screen), as an 8-bit RGB PNG."""
    rng = np.random.default_rng(seed)
    base = f13().smooth_base(height, width)
    noise = rng.normal(0, 0.02, (height, width)).astype(np.float32)
    grey = np.round(np.clip(base + noise, 0, 1) * 255).astype(np.uint8)
    return encode(np.dstack([grey, grey, grey]))


def tiff16_preview(width: int = 900, height: int = 1200) -> bytes:
    """A small 16-bit grey TIFF, as a source may give a file under 1,600 px whole."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    arr = (20000 + 30000 * xx / width + 10000 * np.sin(yy / 90.0)).astype(np.uint16)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="TIFF")
    return buf.getvalue()


def big_jpeg_preview(width: int = 2400, height: int = 1800) -> bytes:
    """An RGB JPEG larger than 1,600 px on its long side."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    rgb = np.stack([xx / width * 220, yy / height * 220, (xx + yy) / (width + height) * 255], -1)
    return encode(np.clip(rgb, 0, 255).astype(np.uint8), "JPEG", quality=90)


def decode(png: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(png))
    img.load()
    return img


# --- teachers and contexts -----------------------------------------------------------------


def add_teachers(db) -> None:
    for teacher_id, (name, aliases) in TEACHERS.items():
        db.execute(
            "INSERT OR IGNORE INTO teachers (teacher_id, name, aliases) VALUES (?, ?, ?)",
            (teacher_id, name, json.dumps(aliases)),
        )
    db.commit()


def stub_ctx(answers, *, settings=None):
    """A test context (F-04) with F-17's stub client answering the `precheck` step, and the
    teachers in its database. `answers`: a list or a function, as `stub_model_client` takes."""
    from portraits.context import make_test_ctx
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"precheck": answers})
    parts = {"models": stub}
    if settings is not None:
        parts["settings"] = settings
    ctx = make_test_ctx(**parts)
    add_teachers(ctx.db)
    return ctx, stub


def client_ctx(tmp_path, monkeypatch, respond, *, cloud=False, overrides=None):
    """A test context with F-17's real client over F-17's `RecordingHttp` (no socket opened):
    `respond(url, body, headers) -> dict` answers each POST. Returns `(ctx, http)`."""
    from portraits.context import make_test_ctx
    from portraits.models.client import make_model_client

    h = f17()
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=cloud, overrides=overrides)
    clock = h.FakeClock()
    http = h.RecordingHttp(respond, clock=clock)
    ctx = make_test_ctx(settings=settings, env=env, http=http, clock=clock)
    ctx.models = make_model_client(ctx)
    add_teachers(ctx.db)
    return ctx, http


def count(db, table: str) -> int:
    return int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
