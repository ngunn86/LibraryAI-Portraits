"""The face box and five landmarks: YuNet (reduced past 640 px), or the pre-check's box."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from portraits.config import SETTINGS, Settings
from portraits.imaging import yunet

# YuNet finds faces of about 10-300 px, so a larger original is searched on a reduced copy (PIP-04)
SEARCH_MAX_PX = 640
_REPO = Path(__file__).resolve().parents[3]


class NoFaceError(LookupError):
    """YuNet found no face and there was no pre-check box to estimate the landmarks from."""


@dataclass(frozen=True)
class FaceResult:
    """A face in the image's own pixels: corners, five landmarks (5 x 2), score and flags."""

    box: list[float]
    landmarks: np.ndarray
    score: float | None
    from_pre_box: bool
    too_small: bool


def landmarks_from_box(box, settings: Settings | None = None) -> np.ndarray:
    """Five estimated landmarks from a face box [x0, y0, x1, y1], by PIP-04's proportions."""
    p = (settings or SETTINGS).recipe["box_landmarks"]
    x0, y0, x1, y1 = (float(v) for v in box)
    w, h, cx = x1 - x0, y1 - y0, (x0 + x1) / 2
    return np.array(
        [
            [cx - p["eye_dx"] * w, y0 + p["eye_y"] * h],
            [cx + p["eye_dx"] * w, y0 + p["eye_y"] * h],
            [cx, y0 + p["nose_y"] * h],
            [cx - p["mouth_dx"] * w, y0 + p["mouth_y"] * h],
            [cx + p["mouth_dx"] * w, y0 + p["mouth_y"] * h],
        ],
        np.float64,
    )


def model_path(settings: Settings) -> Path:
    """The YuNet file named in settings; a relative path is taken from the repo's root."""
    p = Path(settings.value("paths.yunet_file"))
    return p if p.is_absolute() else _REPO / p


def _search_copy(rgb: np.ndarray) -> tuple[np.ndarray, float]:
    """An 8-bit RGB copy at most SEARCH_MAX_PX on its long side, and its scale (as prototype)."""
    img = np.asarray(rgb)
    if img.dtype != np.uint8:  # a float picture 0-1
        img = (np.clip(img, 0, 1) * 255).astype(np.uint8)
    if img.ndim == 2:
        img = np.repeat(img[..., None], 3, -1)
    h, w = img.shape[:2]
    sc = min(1.0, SEARCH_MAX_PX / max(h, w))
    if sc < 1:
        size = (int(round(w * sc)), int(round(h * sc)))
        img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    return img, sc


def find_face(rgb: np.ndarray, pre_box=None, *, settings: Settings | None = None) -> FaceResult:
    """The largest face YuNet finds, else landmarks from `pre_box`; NoFaceError with neither."""
    settings = settings or SETTINGS
    min_face_px = settings.recipe["min_face_px"]
    img, sc = _search_copy(rgb)
    faces = yunet.run_yunet(img, model_path(settings))
    if faces:
        f = max(faces, key=lambda f: f.box_xywh[2] * f.box_xywh[3])
        x, y, bw, bh = (v / sc for v in f.box_xywh)
        box = [float(x), float(y), float(x + bw), float(y + bh)]
        landmarks = np.asarray(f.landmarks, np.float64) / sc
        return FaceResult(box, landmarks, float(f.score), False, bw < min_face_px)
    if pre_box is None:
        raise NoFaceError("no face found, and no pre-check box to estimate one from")
    box = [float(v) for v in pre_box]
    return FaceResult(
        box, landmarks_from_box(box, settings), None, True, box[2] - box[0] < min_face_px
    )
