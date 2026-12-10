"""Helpers for F-30's acceptance tests: the prototype read in place, the recipe settings, measures.

Nothing here is product code. `prototype/recipe.py` is loaded from its file under a private name,
without touching `sys.path` and without writing `__pycache__`, so `prototype/` stays as it is.
The copy generator is `make_copies.py`, beside this file.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PROTOTYPE = ROOT / "prototype" / "recipe.py"
SYNTHETIC = ROOT / "prototype" / "parity" / "synthetic"
MECHANICS = ROOT / "prototype" / "out" / "enhance-mechanics.json"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    was = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = was
    return mod


_proto = None
_copies = None


def prototype():
    """The prototype's recipe module (recipe 0.5.0), loaded once from its file."""
    global _proto
    if _proto is None:
        _proto = _load("_f30_prototype_recipe", PROTOTYPE)
    return _proto


def copies():
    """`make_copies.py`, the synthetic copy generator."""
    global _copies
    if _copies is None:
        _copies = _load("_f30_make_copies", HERE / "make_copies.py")
    return _copies


def recipe_settings(**changes) -> dict:
    """Recipe 0.5.0's settings as a plain dict (the prototype's SETTINGS), with changes."""
    s = dict(prototype().SETTINGS)
    s.update(changes)
    return s


def mechanics() -> dict:
    """`prototype/out/enhance-mechanics.json`: the prototype's measures on its synthetic copies."""
    return json.loads(MECHANICS.read_text())


def load_synthetic(op: str) -> np.ndarray:
    side = json.loads((SYNTHETIC / f"{op}.json").read_text())
    return np.fromfile(SYNTHETIC / f"{op}.f32", dtype="<f4").reshape(side["shape"])


def synthetic_tolerance(op: str):
    return json.loads((SYNTHETIC / f"{op}.json").read_text())["tolerance"]


def iou(a: np.ndarray, b: np.ndarray) -> float:
    a, b = np.asarray(a, bool), np.asarray(b, bool)
    return float((a & b).sum() / max((a | b).sum(), 1))


def covered(shape, matrix, copy_shape, margin: float = 2.0) -> np.ndarray:
    """The original's pixels whose point in the copy (through the true `matrix`, original -> copy,
    axis-aligned as the generator makes it) lies inside the copy, `margin` copy pixels in from its
    edge. The synthetic shift and rescale push a strip of the picture out of the copy and uncover a
    strip of the copy's border that holds no picture (green, or a repeated edge); the cut-out can't
    be judged there, so the overlaps are measured on the covered pixels."""
    m = np.asarray(matrix, np.float64)
    assert abs(m[0, 1]) < 1e-12 and abs(m[1, 0]) < 1e-12, "covered() takes an axis-aligned map"
    h, w = shape[:2]
    hh, ww = copy_shape[:2]
    x0, x1 = (margin - m[0, 2]) / m[0, 0], (ww - 1 - margin - m[0, 2]) / m[0, 0]
    y0, y1 = (margin - m[1, 2]) / m[1, 1], (hh - 1 - margin - m[1, 2]) / m[1, 1]
    xs = np.arange(w, dtype=np.float64)
    ys = np.arange(h, dtype=np.float64)
    return ((ys >= y0) & (ys <= y1))[:, None] & ((xs >= x0) & (xs <= x1))[None, :]


def crop_transform(face, settings) -> np.ndarray:
    """The recipe's crop (2 x 3, original -> frame), the prototype's formula, computed here so the
    blend test needs no other card's crop code."""
    n = settings["size_px"]
    k = np.asarray(face["kps"], np.float64)
    eye = (k[0] + k[1]) / 2
    scale = copies().crop_scale(face, settings)
    cx = (face["box"][0] + face["box"][2]) / 2
    tx = settings["face_centre_x_frac"] * n - scale * cx
    ty = settings["eye_y_frac"] * n - scale * eye[1]
    return np.array([[scale, 0, tx], [0, scale, ty]], np.float32)


def copy_in_frame(copy_rgb, matrix, crop, settings) -> np.ndarray:
    """The copy's grey sampled into the portrait's frame through `matrix` (original -> copy, 3 x 3)
    and the crop (original -> frame), then given the original's edge-preserving blur: what the
    prototype's make_master blends (PIP-13). Done here with OpenCV, as the prototype does it."""
    n = settings["size_px"]
    eg = copies().to_grey(copy_rgb)
    w3 = np.vstack([np.asarray(crop, np.float64), [0, 0, 1]])
    t = (np.asarray(matrix, np.float64) @ np.linalg.inv(w3))[:2].astype(np.float32)
    ec = cv2.warpAffine(
        eg, t, (n, n), flags=cv2.INTER_CUBIC + cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE
    )
    pitch = n / settings["dots_across"]
    return cv2.bilateralFilter(
        np.clip(ec, 0, 1).astype(np.float32),
        -1,
        settings["edge_blur_color"],
        settings["edge_blur_cells"] * pitch,
    )


def edge_agreement(a: np.ndarray, b: np.ndarray, sigma: float = 2.0) -> float:
    """Correlation of the two pictures' edges (Sobel x and y of a light blur). A soft double image
    (a misplaced copy) puts a second edge beside each first one and lowers it."""

    def edges(x):
        x = cv2.GaussianBlur(np.asarray(x, np.float32), (0, 0), sigma)
        return np.concatenate(
            [cv2.Sobel(x, cv2.CV_32F, 1, 0).ravel(), cv2.Sobel(x, cv2.CV_32F, 0, 1).ravel()]
        )

    return float(np.corrcoef(edges(a), edges(b))[0, 1])
