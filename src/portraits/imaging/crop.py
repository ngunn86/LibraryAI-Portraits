"""The crop (STY-03): the transform to the square frame, the square, the working region."""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from portraits.config import SETTINGS, Settings
from portraits.imaging import ops
from portraits.imaging.face import FaceResult

# PIP-23: the working region is the crop's square plus this share of its side on each side
REGION_MARGIN = 0.25


@dataclass(frozen=True)
class Region:
    """Pixels cut from an original; original point p sits at region point (p - offset) * scale."""

    image: np.ndarray
    offset: tuple[float, float]
    scale: float


def crop_transform(face: FaceResult, settings: Settings | None = None) -> np.ndarray:
    """2 x 3 similarity transform (no rotation) from original pixels to the square frame."""
    r = (settings or SETTINGS).recipe
    n = r["size_px"]
    k = np.asarray(face.landmarks, np.float64)
    eye = (k[0] + k[1]) / 2
    mouth = (k[3] + k[4]) / 2
    distance = float(np.linalg.norm(mouth - eye))
    if not math.isfinite(distance) or distance <= 0:
        raise ValueError(f"the eyes and the mouth are {distance} px apart: no crop can be made")
    scale = r["eye_mouth_frac"] * n / distance
    cx = (face.box[0] + face.box[2]) / 2
    tx = r["face_centre_x_frac"] * n - scale * cx
    ty = r["eye_y_frac"] * n - scale * eye[1]
    return np.array([[scale, 0, tx], [0, scale, ty]], np.float32)


def crop_square(
    image: np.ndarray, transform: np.ndarray, size: int, interpolation: str = "linear"
) -> np.ndarray:
    """The image sampled through `transform` into a size x size array (edges replicated)."""
    return ops.warp_affine(image, transform, (size, size), interpolation)


def working_region(
    image: np.ndarray,
    transform: np.ndarray,
    max_working_px: int,
    *,
    size_px: int | None = None,
) -> Region:
    """The whole image up to `max_working_px`; else the crop's square plus 25% a side, reduced."""
    img = np.asarray(image)
    h, w = img.shape[:2]
    if max(h, w) <= max_working_px:
        return Region(img, (0.0, 0.0), 1.0)
    n = size_px if size_px is not None else SETTINGS.recipe["size_px"]
    inv = cv2.invertAffineTransform(np.asarray(transform, np.float64)[:2])
    corners = np.array([[0, 0], [n, 0], [0, n], [n, n]], np.float64)
    pts = corners @ inv[:, :2].T + inv[:, 2]
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    margin = REGION_MARGIN * float((hi - lo).max())
    x0 = max(0, math.floor(lo[0] - margin))
    y0 = max(0, math.floor(lo[1] - margin))
    x1 = min(w, math.ceil(hi[0] + margin))
    y1 = min(h, math.ceil(hi[1] + margin))
    if x1 <= x0 or y1 <= y0:
        raise ValueError("the crop's square lies wholly outside the picture: no region to cut")
    cut = img[y0:y1, x0:x1]
    ch, cw = cut.shape[:2]
    long_side = max(ch, cw)
    if long_side <= max_working_px:
        return Region(np.ascontiguousarray(cut), (float(x0), float(y0)), 1.0)
    scale = max_working_px / long_side
    size = (max(1, int(round(cw * scale))), max(1, int(round(ch * scale))))
    reduced = cv2.resize(np.ascontiguousarray(cut), size, interpolation=cv2.INTER_AREA)
    return Region(reduced, (float(x0), float(y0)), scale)
