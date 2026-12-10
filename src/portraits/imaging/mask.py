"""The figure mask: the cut-out smoothed, head gently and shoulders harder (PIP-07; F-15)."""

from __future__ import annotations

from collections.abc import Mapping

import cv2
import numpy as np

from portraits.imaging import ops


def largest_piece(binary: np.ndarray) -> np.ndarray:
    """The largest 8-connected piece of a 0/1 uint8 image (the image itself when it has one)."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    if n <= 1:
        return binary
    keep = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return (lab == keep).astype(np.uint8)


def fill_holes(binary: np.ndarray) -> np.ndarray:
    """Set to 1 any background not connected to the border through background (4-connected)."""
    _, lab = cv2.connectedComponents((binary == 0).astype(np.uint8), connectivity=4)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    return np.where((binary == 0) & ~np.isin(lab, list(border)), 1, binary).astype(np.uint8)


def smooth_mask(mask: np.ndarray, settings: Mapping, chin_y: float | None = None) -> np.ndarray:
    """Binary figure (uint8 0/1): largest piece only, stray hair rounded off, holes filled.

    The head keeps more of its shape (hair) than the shoulders: below the chin the mask is smoothed
    harder, blending in over `body_blend_px`, so the line runs down the shoulders as a clean curve
    even when the cut-out is ragged there. The prototype's ``smooth_mask``, moved.
    """
    b = largest_piece((np.asarray(mask) > 0.5).astype(np.uint8))
    bf = b.astype(np.float32)
    head = ops.gaussian_blur(bf, settings["mask_smooth_px"])
    if chin_y is not None and settings.get("body_smooth_px", 0) > settings["mask_smooth_px"]:
        body = ops.gaussian_blur(bf, settings["body_smooth_px"])
        rows = np.arange(b.shape[0])
        ramp = np.clip((rows - chin_y) / max(settings["body_blend_px"], 1), 0, 1)
        ramp = ramp.astype(np.float32)[:, None]
        smoothed = head * (1 - ramp) + body * ramp
    else:
        smoothed = head
    return fill_holes((smoothed > 0.5).astype(np.uint8))
