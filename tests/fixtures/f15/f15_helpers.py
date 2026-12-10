"""F-15's test helpers: the examples' frame inputs made by the prototype, read in place, and the
synthetic masks the tests use.

Nothing here is product code. `prototype/recipe.py` is loaded by file path under a private name
(no `sys.path` change, no `__pycache__` written); `prototype/parity/inputs/`,
`prototype/fixtures/` and `prototype/out/` are only read, never copied or changed. Loaded by the
F-15 acceptance tests by file path (see `load_helpers` in each test file).
"""

from __future__ import annotations

import functools
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
PROTOTYPE = REPO / "prototype" / "recipe.py"
PARITY = REPO / "prototype" / "parity"
FIXTURES = REPO / "prototype" / "fixtures"
OUT = REPO / "prototype" / "out"
EXAMPLES = ("charles-fillmore", "emilie-cady", "ernest-holmes")
N = 1000

# PIP-19's limits (requirements.md), the names the tests expect in `LimitResult.failed`.
LIMITS = ("fill", "largest_piece", "face_box", "bottom_edge")


# ---------- the prototype, read in place ----------


@functools.cache
def prototype():
    spec = importlib.util.spec_from_file_location("_f15_prototype_recipe", PROTOTYPE)
    mod = importlib.util.module_from_spec(spec)
    was = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = was
    return mod


def settings(**changes) -> dict:
    """Recipe 0.5.0's settings as a plain dict of the prototype's names (as F-14's tests pass)."""
    s = dict(prototype().SETTINGS)
    s.update(changes)
    return s


def _apply(transform, pts) -> np.ndarray:
    t = np.asarray(transform, np.float64)
    pts = np.asarray(pts, np.float64).reshape(-1, 2)
    return pts @ t[:, :2].T + t[:, 2]


@functools.cache
def _example_frame(tid: str):
    """The prototype's make_master, up to its blend step, for one example (automatic crop, no
    enhanced copy): the descreened grey and the cut-out, each warped into the 1,000 px frame, and
    the face's box and landmarks mapped into the frame."""
    p = prototype()
    s = settings()
    rgb = np.asarray(Image.open(PARITY / "inputs" / f"{tid}.rgb.png").convert("RGB"))
    rgb = rgb.astype(np.float32) / 255
    fx = json.loads((FIXTURES / f"{tid}.json").read_text())
    cutout = np.asarray(Image.open(FIXTURES / f"{tid}.cutout.png")).astype(np.float32) / 255
    face = dict(box=fx["face"]["box"], kps=np.array(fx["face"]["kps"]))
    w = p.crop_transform(face, s)
    grey = rgb @ np.array([0.299, 0.587, 0.114], np.float32)
    pitch = N / s["dots_across"]
    scale = float(np.sqrt(abs(np.linalg.det(w[:, :2]))))
    grey, _ = p.descreen(grey.astype(np.float32), pitch / scale, s)
    grey_frame = cv2.warpAffine(
        grey.astype(np.float32), w, (N, N), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )
    mask_frame = cv2.warpAffine(cutout, w, (N, N), flags=cv2.INTER_LINEAR, borderValue=0)
    box = _apply(w, np.asarray(face["box"]).reshape(2, 2)).ravel()
    kps = _apply(w, face["kps"])
    eye_y, mouth_y = (kps[0, 1] + kps[1, 1]) / 2, (kps[3, 1] + kps[4, 1]) / 2
    chin_y = float(mouth_y + 0.8 * (mouth_y - eye_y))
    master, info = p.make_master(rgb, cutout, face, s, layers=True)
    return dict(
        grey=grey_frame.astype(np.float32),
        mask=mask_frame.astype(np.float32),
        box=[float(v) for v in box],
        kps=kps,
        chin_y=chin_y,
        proto_master=master,
        proto_layers=info["layers"],
    )


def example_frame(tid: str) -> dict:
    """A fresh copy of one example's frame inputs (tests may not share arrays)."""
    f = _example_frame(tid)
    return dict(
        grey=f["grey"].copy(),
        mask=f["mask"].copy(),
        face=SimpleNamespace(box=list(f["box"]), landmarks=f["kps"].copy()),
        face_box=list(f["box"]),
        chin_y=f["chin_y"],
    )


def prototype_master(tid: str) -> tuple[np.ndarray, dict]:
    """The prototype's own master (RGBA uint8) and layers for the example, automatic crop."""
    f = _example_frame(tid)
    return f["proto_master"].copy(), {k: v.copy() for k, v in f["proto_layers"].items()}


def prototype_smooth(tid: str) -> np.ndarray:
    f = _example_frame(tid)
    return prototype().smooth_mask(f["mask"].copy(), settings(), chin_y=f["chin_y"])


def reference_master(tid: str) -> np.ndarray:
    """The stored reference, `prototype/out/<tid>.auto-crop.png`, as RGBA uint8."""
    return np.asarray(Image.open(OUT / f"{tid}.auto-crop.png").convert("RGBA"))


# ---------- measures ----------


def dist_outside(figure: np.ndarray) -> np.ndarray:
    """Distance (px) of each pixel outside the figure (> 0.5) to the figure; 0 inside it."""
    outside = (np.asarray(figure, np.float32) <= 0.5).astype(np.uint8)
    return cv2.distanceTransform(outside, cv2.DIST_L2, 5)


def pieces(binary: np.ndarray) -> list[dict]:
    """8-connected pieces of a binary image: each with its area and bounding box (x, y, w, h)."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(
        (np.asarray(binary) > 0).astype(np.uint8), connectivity=8
    )
    return [
        dict(area=int(stats[i, cv2.CC_STAT_AREA]), box=tuple(int(v) for v in stats[i, :4]))
        for i in range(1, n)
    ]


def touches_border(box: tuple, n: int = N) -> bool:
    x, y, w, h = box
    return x == 0 or y == 0 or x + w == n or y + h == n


def filled(alpha01: np.ndarray) -> np.ndarray:
    """The figure a master shows: everything not reached from the border through transparency
    (the prototype's `run_examples.filled`)."""
    b = (alpha01 > 0.3).astype(np.uint8)
    b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    _, lab = cv2.connectedComponents((b == 0).astype(np.uint8), connectivity=4)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    ext = np.isin(lab, list(border)) & (b == 0)
    return ~ext


def overlap(a: np.ndarray, b: np.ndarray) -> float:
    return float((a & b).sum() / max((a | b).sum(), 1))


def left_edge_ripple(binary: np.ndarray, r0: int, r1: int, period: int) -> float:
    """Amplitude (px) of the figure's left edge at one period (rows), after removing its trend."""
    b = np.asarray(binary) > 0
    xs = np.array([np.flatnonzero(b[y])[0] for y in range(r0, r1)], np.float64)
    t = np.arange(xs.size, dtype=np.float64)
    xs = xs - np.polyval(np.polyfit(t, xs, 3), t)
    w = 2 * np.pi / period
    return float(2 * np.hypot((xs * np.cos(w * t)).mean(), (xs * np.sin(w * t)).mean()))


# ---------- synthetic masks, made in the tests ----------

FACE_BOX = [400.0, 240.0, 600.0, 470.0]  # inside the synthetic head


def head_and_shoulders() -> np.ndarray:
    """A smooth head-and-shoulders figure (float32 0/1, 1,000 px) that leaves the square only at
    the bottom: about 47% of the square, meeting the bottom across about 88% of it."""
    m = np.zeros((N, N), np.uint8)
    cv2.ellipse(m, (500, 360), (200, 250), 0, 0, 360, 1, -1)
    cv2.rectangle(m, (400, 560), (600, 760), 1, -1)
    cv2.ellipse(m, (500, 1070), (470, 400), 0, 0, 360, 1, -1)
    return m.astype(np.float32)


def bumpy(figure: np.ndarray, period: int = 40) -> np.ndarray:
    """The figure with 28 x 16 px bumps on both side edges every `period` rows (ragged hair and a
    ragged cut-out on the shoulders alike)."""
    m = (np.asarray(figure) > 0.5).astype(np.uint8)
    b = m.copy()
    for y in range(150, N, period):
        row = np.flatnonzero(m[y])
        if row.size == 0:
            continue
        for x in (int(row[0]), int(row[-1])):
            cv2.rectangle(b, (x - 14, y), (x + 14, y + 16), 1, -1)
    return b.astype(np.float32)


def with_fragment(figure: np.ndarray, side: int = 150) -> np.ndarray:
    """The figure plus a floating square in the top-left corner, well away from it."""
    m = np.asarray(figure, np.float32).copy()
    m[40 : 40 + side, 40 : 40 + side] = 1.0
    return m


def head_only() -> np.ndarray:
    """A figure cut off above the shoulders: a large head that never reaches the bottom edge
    (about 41% of the square, so only the bottom-edge limit is broken)."""
    m = np.zeros((N, N), np.uint8)
    cv2.ellipse(m, (500, 470), (330, 400), 0, 0, 360, 1, -1)
    return m.astype(np.float32)


def full_square() -> np.ndarray:
    return np.ones((N, N), np.float32)
