"""The enhanced copy (PIP-13, PIP-03): the green key, alignment to the original, the drift check."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import cv2
import numpy as np

from portraits.imaging import ops

_LUMA = np.array([0.299, 0.587, 0.114], np.float32)
# Moved from recipe 0.5.0 unchanged: ECC runs up to 300 steps to 1e-6 on a 1.5 px blur of both
# pictures, over the figure eroded by 5 px (its edge, where the matte is soft, is left out).
_ECC_CRITERIA = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 300, 1e-6)
_ECC_BLUR = 1.5
_ERODE = np.ones((5, 5), np.uint8)


@dataclass(frozen=True, eq=False)
class Alignment:
    """The copy's map onto the original (3 x 3, original px -> copy px), or why it was refused."""

    matrix: np.ndarray | None
    correlation: float
    refused: bool
    reason: str | None
    grey_shape: tuple[int, int]


@dataclass(frozen=True, eq=False)
class EnhancedCopy:
    """An enhanced copy of an original (H' x W' x 3 RGB 0..1) and its alignment."""

    rgb: np.ndarray
    alignment: Alignment


def to_grey(rgb: np.ndarray) -> np.ndarray:
    """The copy's grey: 0.299 R + 0.587 G + 0.114 B, float32."""
    return (np.asarray(rgb, np.float32) @ _LUMA).astype(np.float32)


def key_mask(rgb: np.ndarray, settings: Mapping) -> np.ndarray:
    """Cut-out from a copy on flat green: 1 the person, 0 the background, soft between.

    The portraits are black-and-white, so 'how much greener than grey' separates them cleanly.
    """
    rgb = np.asarray(rgb, np.float32)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    greenness = g - np.maximum(r, b)  # ~0 for grey or sepia, ~1 for pure green
    lo, hi = settings["key_lo"], settings["key_hi"]
    return (1 - np.clip((greenness - lo) / (hi - lo), 0, 1)).astype(np.float32)


def _refused(reason: str, shape: tuple[int, int], correlation: float = 0.0, matrix=None):
    return Alignment(matrix, float(correlation), True, reason, shape)


def align_enhanced(
    grey: np.ndarray,
    enhanced_rgb: np.ndarray,
    settings: Mapping,
    figure_mask: np.ndarray | None = None,
) -> Alignment:
    """Align the copy to `grey` (the descreened original, or its working region) over the figure.

    Image models re-render at their own size and often shift or rescale slightly, so the copy is
    first reduced to the original's size, then aligned by ECC (affine) over the figure only: the
    `figure_mask` when given (the copy's own pixels, > 0.5 the figure), otherwise the green key.
    The drift check is separate (`local_drift`). Unlike the prototype, which then aligned the whole
    picture, a copy whose figure is empty once eroded is refused; a `figure_mask` that isn't the
    copy's size is refused too.
    """
    grey = np.asarray(grey, np.float32)
    e = np.asarray(enhanced_rgb, np.float32)
    h, w = grey.shape
    shape = (h, w)
    he, we = e.shape[:2]
    eg = to_grey(e)
    if figure_mask is None:
        fig = key_mask(e, settings)
    else:
        fig = np.asarray(figure_mask, np.float32)
        if fig.shape != (he, we):
            return _refused(f"figure_mask is {fig.shape[:2]}, not the copy's {(he, we)}", shape)
    d = np.diag([w / we, h / he, 1.0])  # copy -> original-sized copy
    er = cv2.resize(eg, (w, h), interpolation=cv2.INTER_AREA)
    region = (cv2.resize(fig, (w, h), interpolation=cv2.INTER_AREA) > 0.5).astype(np.uint8)
    region = cv2.erode(region, _ERODE)
    if not region.any():
        return _refused("the copy shows no figure to align", shape)
    try:
        cc, m = ops.find_transform_ecc(
            ops.gaussian_blur(grey, _ECC_BLUR),
            ops.gaussian_blur(er, _ECC_BLUR),
            np.eye(2, 3, dtype=np.float32),
            cv2.MOTION_AFFINE,
            _ECC_CRITERIA,
            region,
            1,
        )
    except cv2.error:
        return _refused(
            "the copy could not be aligned to the original (ECC did not converge)", shape
        )
    m3 = np.vstack([m, [0, 0, 1]]).astype(np.float64)  # original -> original-sized copy
    matrix = np.linalg.inv(d) @ m3  # original -> copy
    if not np.isfinite(matrix).all() or not np.isfinite(cc):
        return _refused("the copy could not be aligned to the original", shape)
    least = settings["enhance_min_align"]
    if cc < least:
        reason = f"alignment correlation {cc:.3f} is below enhance_min_align {least}"
        return _refused(reason, shape, cc, matrix)
    return Alignment(matrix, cc, False, None, shape)


def local_drift(
    grey: np.ndarray,
    aligned_grey: np.ndarray,
    alignment: Alignment,
    face_box,
    cell_px: float,
    settings: Mapping,
) -> float:
    """How far details inside the face still sit apart after the alignment, in dot cells.

    An image model can move an eye or a mouth without shifting the whole picture; overall
    alignment can't fix that, and the blend would show it as a soft double image. `aligned_grey`
    is the copy's grey at its own size; it is warped onto `grey` here. Returns the 95th percentile
    of the dense optical flow's magnitude inside the face box shrunk by `drift_box_inset`, or
    infinity when that box, clamped to the frame, is empty.
    """
    if alignment.matrix is None:
        raise ValueError("local_drift needs an alignment with a matrix")
    grey = np.asarray(grey, np.float32)
    h, w = grey.shape
    warped = ops.warp_affine(
        np.asarray(aligned_grey, np.float32), alignment.matrix, (w, h), inverse=True
    )
    bx0, by0, bx1, by1 = (float(v) for v in face_box)
    inset = settings["drift_box_inset"]
    dx, dy = inset * (bx1 - bx0), inset * (by1 - by0)
    x0, y0, x1, y1 = (int(round(v)) for v in (bx0 + dx, by0 + dy, bx1 - dx, by1 - dy))
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, w), min(y1, h)
    if x1 <= x0 or y1 <= y0:
        # nothing of the face is left to measure: refuse the copy rather than guess (Neon 3.4)
        return float("inf")
    box = (x0, y0, x1, y1)
    flow = ops.optical_flow(ops.flow_input(grey, box), ops.flow_input(warped, box))
    mag = np.hypot(flow[..., 0], flow[..., 1])[y0:y1, x0:x1]
    return float(np.percentile(mag, 95)) / max(cell_px, 1e-6)
