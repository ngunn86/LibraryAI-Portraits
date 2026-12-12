"""Tone: cropped tones to white-dot coverage, with levels from the face (STY-01, PIP-06; F-14)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import cv2
import numpy as np


def tone_to_coverage(
    grey: np.ndarray,
    mask: np.ndarray,
    face_box: Sequence[float],
    pitch: float,
    settings: Mapping,
) -> np.ndarray:
    """Map tones (0..1) to white-dot coverage (0..1), with levels taken from the face.

    The face's tones are read at the scale of one dot cell (blurred), inside the face box and well
    inside the figure, so single dark pixels (pupils, nostrils) don't move the levels. Then a light
    unsharp mask, the levels and the gamma. The prototype's ``tone_to_coverage``, moved; it returns
    the coverage only.
    """
    n = grey.shape[0]
    blurred = cv2.GaussianBlur(grey, (0, 0), 0.9 * pitch)
    kernel = np.ones((int(3.3 * pitch) | 1,) * 2, np.uint8)
    inner = cv2.erode((mask > 0.5).astype(np.uint8), kernel) > 0
    x0, y0, x1, y1 = [int(round(v)) for v in face_box]
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, n), min(y1, n)
    sel = np.zeros_like(inner)
    sel[y0:y1, x0:x1] = True
    face_tones = blurred[sel & inner]
    if face_tones.size < 100:  # too little face left inside the figure: use the whole figure
        face_tones = blurred[mask > 0.5]
    if face_tones.size == 0:  # an empty cut-out: the whole picture, so the limits can report it
        face_tones = blurred
    p5, p98 = np.percentile(face_tones, [5, 98])
    white = p98 + settings["white_from_face_p98"]
    black = p5 - settings["black_k"] * (p98 - p5)
    src = grey
    if settings.get("sharpen_amount", 0) > 0:
        soft = cv2.GaussianBlur(grey, (0, 0), settings["sharpen_radius_cells"] * pitch)
        src = grey + settings["sharpen_amount"] * (grey - soft)
    ramp = np.clip((src - black) / max(white - black, 1e-3), 0, 1)
    return ramp ** settings["gamma"]
