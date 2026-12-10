"""Synthetic 'enhanced copies' for the PIP-13 mechanics (F-30; F-56's and F-19's tests read it).

Moved from the generator in `prototype/test_enhance_mechanics.py` (recipe 0.5.0), which is read in
place and never changed. No image model is involved: a copy is the original's grey, upscaled 2.8x,
sharpened, rescaled by 2% and shifted, optionally with its background replaced by flat green, and
optionally with the eyes and mouth moved by about 1.2 dot cells (a local change no overall
alignment can fix).

Nothing here is product code. Everything is NumPy and OpenCV, float32, tones 0..1.

- `load_example(name)`: one of the owner's three originals with its fixture face and cut-out.
- `cell_px(face, settings)`: one output dot cell in the original's pixels (`pitch / crop scale`).
- `make_copy(grey, mask, ...)`: a synthetic copy, its true figure in the copy's pixels, and the
  nominal 3 x 3 map from the original's pixels to the copy's.
- `move_features(copy, points, cell_px_in_copy, cells=1.2)`: the moved-feature copy.
- `synthetic_original(h, w, ...)`: a head-and-shoulders picture with its true figure and face.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
PARITY_INPUTS = ROOT / "prototype" / "parity" / "inputs"
FIXTURES = ROOT / "prototype" / "fixtures"
EXAMPLES = ("charles-fillmore", "emilie-cady", "ernest-holmes")

# The prototype's copy (test_enhance_mechanics.py): 2.8x, unsharp 0.6 at sigma 3, then x1.02 and
# a shift of (9, -7) copy pixels, on green.
SCALE = 2.8
SHARPEN = 0.6
RESCALE = 1.02
SHIFT = (9.0, -7.0)
GREEN = np.array([0.0, 1.0, 0.0], np.float32)
LUMA = np.array([0.299, 0.587, 0.114], np.float32)


def to_grey(rgb: np.ndarray) -> np.ndarray:
    """L = 0.299 R + 0.587 G + 0.114 B, float32 (rgb in 0..1)."""
    return (np.asarray(rgb, np.float32) @ LUMA).astype(np.float32)


def load_example(name: str):
    """(rgb float32 0..1 H x W x 3, cut-out float32 0..1 H x W, face dict with `box` and `kps`).

    The original is the prototype's own decode (`prototype/parity/inputs/<name>.rgb.png`), the face
    and cut-out are `prototype/fixtures/<name>.json` and `.cutout.png`.
    """
    import json

    with Image.open(PARITY_INPUTS / f"{name}.rgb.png") as im:
        rgb = np.asarray(im.convert("RGB")).astype(np.float32) / 255
    with Image.open(FIXTURES / f"{name}.cutout.png") as im:
        mask = np.asarray(im).astype(np.float32) / 255
    if mask.ndim == 3:
        mask = mask[..., -1]
    fx = json.loads((FIXTURES / f"{name}.json").read_text())
    face = {
        "box": [float(v) for v in fx["face"]["box"]],
        "kps": np.asarray(fx["face"]["kps"], np.float64),
    }
    return rgb, mask, face


def crop_scale(face, settings) -> float:
    """The recipe's crop scale (frame px per original px): eye_mouth_frac * size_px / eye-mouth."""
    k = np.asarray(face["kps"], np.float64)
    em = np.linalg.norm((k[3] + k[4]) / 2 - (k[0] + k[1]) / 2)
    return float(settings["eye_mouth_frac"] * settings["size_px"] / em)


def cell_px(face, settings) -> float:
    """One output dot cell in the original's pixels: (size_px / dots_across) / crop scale."""
    return float(settings["size_px"] / settings["dots_across"] / crop_scale(face, settings))


def copy_matrix(grey_shape, scale=SCALE, rescale=RESCALE, shift=SHIFT) -> np.ndarray:
    """The nominal 3 x 3 map from original pixels to copy pixels (pixel centres, as cv2.resize)."""
    h, w = grey_shape[:2]
    sx = int(w * scale) / w
    sy = int(h * scale) / h
    up = np.array([[sx, 0, 0.5 * sx - 0.5], [0, sy, 0.5 * sy - 0.5], [0, 0, 1]], np.float64)
    mx = np.array([[rescale, 0, shift[0]], [0, rescale, shift[1]], [0, 0, 1]], np.float64)
    return mx @ up


def make_copy(
    grey: np.ndarray,
    mask: np.ndarray,
    *,
    scale: float = SCALE,
    rescale: float = RESCALE,
    shift=SHIFT,
    sharpen: float = SHARPEN,
    green: bool = True,
):
    """A synthetic enhanced copy of `grey` (H x W float32 0..1).

    Returns (copy H' x W' x 3 float32 0..1, figure float32 0..1 in the copy's pixels, 3 x 3 map
    original -> copy). With `green`, the background (where `mask` is 0) is flat pure green and the
    border the shift uncovers is green too; without it, the copy keeps the original's background and
    the uncovered border repeats the edge (as an upscaler's copy would look).
    """
    grey = np.asarray(grey, np.float32)
    h, w = grey.shape
    size = (int(w * scale), int(h * scale))
    up = cv2.resize(grey, size, interpolation=cv2.INTER_CUBIC)
    if sharpen:
        up = up + sharpen * (up - cv2.GaussianBlur(up, (0, 0), 3))
    up = np.clip(up, 0, 1).astype(np.float32)
    mu = np.clip(cv2.resize(np.asarray(mask, np.float32), size), 0, 1).astype(np.float32)
    rgb = np.dstack([up, up, up])
    if green:
        rgb = rgb * mu[..., None] + GREEN * (1 - mu[..., None])
    mx = np.array([[rescale, 0, shift[0]], [0, rescale, shift[1]]], np.float32)
    if green:
        rgb = cv2.warpAffine(
            rgb, mx, size, borderMode=cv2.BORDER_CONSTANT, borderValue=(0.0, 1.0, 0.0)
        )
    else:
        rgb = cv2.warpAffine(rgb, mx, size, borderMode=cv2.BORDER_REPLICATE)
    fig = cv2.warpAffine(mu, mx, size, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return (
        np.clip(rgb, 0, 1).astype(np.float32),
        np.clip(fig, 0, 1).astype(np.float32),
        copy_matrix(grey.shape, scale, rescale, shift),
    )


def map_points(matrix: np.ndarray, pts) -> np.ndarray:
    m = np.asarray(matrix, np.float64)
    p = np.asarray(pts, np.float64).reshape(-1, 2)
    return p @ m[:2, :2].T + m[:2, 2]


def move_features(copy: np.ndarray, points, cell_px_in_copy: float, cells: float = 1.2):
    """The copy with a smooth local warp around `points` (the eyes and mouth corners, in the copy's
    pixels) that moves them by about `cells` dot cells sideways, as the prototype's moved copy."""
    copy = np.asarray(copy, np.float32)
    hh, ww = copy.shape[:2]
    yy, xx = np.mgrid[:hh, :ww].astype(np.float32)
    bump = np.zeros_like(xx)
    for px, py in np.asarray(points, np.float64).reshape(-1, 2):
        bump += np.exp(-(((xx - px) ** 2 + (yy - py) ** 2) / (2 * (0.06 * ww) ** 2)))
    return cv2.remap(
        copy,
        (xx - bump * cells * cell_px_in_copy).astype(np.float32),
        yy,
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )


def example_copies(name: str, settings):
    """The prototype's three copies of one example, built as test_enhance_mechanics.py builds them.

    Returns a dict: `rgb`, `grey`, `mask`, `face`, `cell_px` (in the original), `keyed` (on green),
    `plain_bg` (same copy, original background), `moved` (keyed, eyes and mouth moved by about 1.2
    cells), `figure` (the true figure in the copy's pixels) and `matrix` (original -> copy).
    """
    rgb, mask, face = load_example(name)
    grey = to_grey(rgb)
    keyed, figure, matrix = make_copy(grey, mask, green=True)
    plain_bg, _, _ = make_copy(grey, mask, green=False)
    # the prototype's points: kps * 2.8 * 1.02 + shift; its cell: 2.8 x the original's cell
    pts = np.asarray(face["kps"])[[0, 1, 3, 4]] * SCALE * RESCALE + np.asarray(SHIFT)
    c = cell_px(face, settings)
    moved = move_features(keyed, pts, SCALE * c)
    return {
        "rgb": rgb,
        "grey": grey,
        "mask": mask,
        "face": face,
        "cell_px": c,
        "keyed": keyed,
        "plain_bg": plain_bg,
        "moved": moved,
        "figure": figure,
        "matrix": matrix,
    }


def synthetic_original(h: int, w: int, seed: int = 30, face_frac: float = 0.22):
    """A head-and-shoulders picture on a textured background.

    Returns (rgb float32 H x W x 3, true figure float32 0..1, face dict `box` and `kps`). The head
    is an ellipse centred at x = w/2 with features (eyes, nose, mouth) drawn darker; the shoulders
    are a wide rounded body below it. Sizes scale with the picture, so the same call works at 300 px
    and at 4,000 x 5,000.
    """
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    fw = face_frac * w
    cx, cy = w / 2, 0.36 * h
    head = ((xx - cx) / (0.5 * fw)) ** 2 + ((yy - cy) / (0.68 * fw)) ** 2 <= 1
    neck = (np.abs(xx - cx) < 0.22 * fw) & (yy > cy) & (yy < cy + 1.0 * fw)
    body = (((xx - cx) / (1.25 * fw)) ** 2 + ((yy - (cy + 1.75 * fw)) / (0.95 * fw)) ** 2 <= 1) | (
        (np.abs(xx - cx) < 1.25 * fw) & (yy >= cy + 1.75 * fw)
    )
    fig = (head | neck | body).astype(np.float32)
    fig = (cv2.GaussianBlur(fig, (0, 0), max(1.0, w / 400)) > 0.5).astype(np.float32)

    # background: a soft ramp with coarse texture; figure: lighter skin, darker coat
    # coarse texture for the background, finer texture (cloth, hair, skin) on the figure: like a
    # photograph, the figure has detail of its own for the alignment to hold on to
    coarse = (max(8, h // 40), max(8, w // 40))
    fine = (max(16, h // 12), max(16, w // 12))
    tex = cv2.resize(rng.random(coarse).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    det = cv2.resize(rng.random(fine).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    bg = 0.25 + 0.25 * xx / w + 0.15 * (tex - 0.5)
    grey = np.where(fig > 0.5, 0.35 + 0.1 * (tex - 0.5) + 0.25 * (det - 0.5), bg)
    shade = 0.12 * (xx - cx) / fw - 0.08 * (yy - cy) / fw
    grey = np.where(head, 0.68 + shade + 0.15 * (det - 0.5), grey)
    kps = np.array(
        [
            [cx - 0.21 * fw, cy - 0.12 * fw],
            [cx + 0.21 * fw, cy - 0.12 * fw],
            [cx, cy + 0.12 * fw],
            [cx - 0.17 * fw, cy + 0.34 * fw],
            [cx + 0.17 * fw, cy + 0.34 * fw],
        ]
    )
    r = 0.07 * fw
    for i, (px, py) in enumerate(kps):
        d = ((xx - px) / (r * (1.6 if i >= 3 else 1.0))) ** 2 + ((yy - py) / r) ** 2
        grey = np.where(d <= 1, 0.18, grey)
    grey = cv2.GaussianBlur(grey.astype(np.float32), (0, 0), max(0.8, w / 600))
    grey = np.clip(grey + rng.normal(0, 0.01, grey.shape).astype(np.float32), 0, 1)
    rgb = np.dstack([grey, grey, grey]).astype(np.float32)
    box = [cx - 0.5 * fw, cy - 0.68 * fw, cx + 0.5 * fw, cy + 0.68 * fw]
    return rgb, fig, {"box": [float(v) for v in box], "kps": kps}
