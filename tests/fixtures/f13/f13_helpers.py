"""Helpers for F-13's acceptance tests: the prototype read in place, synthetic images, a meter.

Nothing here is product code. The prototype (`prototype/recipe.py`) is loaded from its file under a
private name, without touching `sys.path` and without writing `__pycache__`, so `prototype/` stays
exactly as it is.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
PROTOTYPE = ROOT / "prototype" / "recipe.py"
PARITY = ROOT / "prototype" / "parity"
NAMES = ("charles-fillmore", "emilie-cady", "ernest-holmes")

_proto = None


def prototype():
    """The prototype's recipe module (recipe 0.5.0), loaded once from its file."""
    global _proto
    if _proto is None:
        spec = importlib.util.spec_from_file_location("_f13_prototype_recipe", PROTOTYPE)
        mod = importlib.util.module_from_spec(spec)
        was = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = was
        _proto = mod
    return _proto


def recipe_settings(**changes) -> dict:
    """Recipe 0.5.0's settings as a plain dict (the prototype's SETTINGS), with changes."""
    s = dict(prototype().SETTINGS)
    s.update(changes)
    return s


def original_grey(name: str) -> np.ndarray:
    """results.json's grey: L = 0.299 R + 0.587 G + 0.114 B, float32, from the parity PNG / 255."""
    from PIL import Image

    with Image.open(PARITY / "inputs" / f"{name}.rgb.png") as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
    grey = (rgb.astype(np.float32) / 255) @ np.array([0.299, 0.587, 0.114], np.float32)
    return np.ascontiguousarray(grey.astype(np.float32))


def smooth_base(h: int, w: int) -> np.ndarray:
    """A clean, photo-like grey picture: a soft ramp with a brighter oval 'head', 0..1 float32."""
    import cv2

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    g = 0.3 + 0.4 * xx / w
    d = np.hypot(xx - w * 0.5, (yy - h * 0.42) * 0.8)
    g = np.where(d < w * 0.25, 0.75, g).astype(np.float32)
    return cv2.GaussianBlur(g, (0, 0), 2.0).astype(np.float32)


def lattice(h: int, w: int, freq: float, angle_deg: float, directions: int = 2) -> np.ndarray:
    """A printed-screen stand-in: cosines of `freq` cycles/px at `angle_deg` (and +90 for 2)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    out = np.zeros((h, w))
    for k in range(directions):
        t = np.radians(angle_deg + 90.0 * k)
        out += np.cos(2 * np.pi * freq * (xx * np.cos(t) + yy * np.sin(t)))
    return out.astype(np.float32)


def screen_amplitude(img: np.ndarray, freq: float, angle_deg: float) -> float:
    """How much of the lattice is left: windowed amplitude at its two fundamental frequencies."""
    img = np.asarray(img, np.float64)
    h, w = img.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    win = np.outer(np.hanning(h), np.hanning(w))
    a = img - img.mean()
    total = 0.0
    for k in range(2):
        t = np.radians(angle_deg + 90.0 * k)
        e = np.exp(-2j * np.pi * freq * (xx * np.cos(t) + yy * np.sin(t)))
        total += 2 * abs((win * a * e).sum()) / win.sum()
    return float(total)


def large_screened_original(h: int = 5000, w: int = 4000) -> np.ndarray:
    """A 4,000 x 5,000 (w x h) 8-bit RGB original with a printed screen, built in strips.

    A ramp with a slow wave, plus a two-direction screen of 6 px period at 37 degrees.
    """
    out = np.empty((h, w, 3), np.uint8)
    xx = np.arange(w, dtype=np.float32)[None, :]
    f = 1.0 / 6.0
    t1 = np.radians(37.0)
    t2 = t1 + np.pi / 2
    step = 500
    for y0 in range(0, h, step):
        yy = np.arange(y0, min(y0 + step, h), dtype=np.float32)[:, None]
        base = 0.3 + 0.4 * xx / w + 0.1 * np.sin(yy / 700.0)
        s = np.cos(2 * np.pi * f * (xx * np.cos(t1) + yy * np.sin(t1))) + np.cos(
            2 * np.pi * f * (xx * np.cos(t2) + yy * np.sin(t2))
        )
        v = np.round(np.clip(base + 0.1 * s, 0, 1) * 255).astype(np.uint8)
        out[y0 : y0 + v.shape[0]] = v[..., None]
    return out
