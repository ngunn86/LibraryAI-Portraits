"""The enhanced copy's blend in the portrait's frame (PIP-13, STY-04) and its mask mapped back."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from portraits.imaging import ops
from portraits.imaging.align import Alignment, to_grey
from portraits.imaging.crop import Region


def copy_in_frame(
    copy_rgb: np.ndarray, alignment: Alignment, crop: np.ndarray, settings: Mapping
) -> np.ndarray:
    """The copy's grey sampled into the portrait's frame, with the original's edge-preserving blur.

    `crop` is the 2 x 3 map from the aligned grey's pixels to the N x N frame. The copy is sampled
    through the alignment (cubic, edges replicated), then given the same bilateral blur as the
    original got, so the copy's own fine texture can't beat with the dots (make_master, PIP-13).
    """
    if alignment.matrix is None:
        raise ValueError("copy_in_frame needs an alignment with a matrix")
    n = settings["size_px"]
    w3 = np.vstack([np.asarray(crop, np.float64)[:2], [0, 0, 1]])
    frame_to_copy = np.asarray(alignment.matrix, np.float64) @ np.linalg.inv(w3)
    grey = to_grey(copy_rgb) if np.ndim(copy_rgb) == 3 else np.asarray(copy_rgb, np.float32)
    ec = ops.warp_affine(grey, frame_to_copy, (n, n), "cubic", inverse=True)
    pitch = n / settings["dots_across"]
    return ops.bilateral_filter(
        np.clip(ec, 0, 1).astype(np.float32),
        settings["edge_blur_color"],
        settings["edge_blur_cells"] * pitch,
    )


def blend_enhanced(cropped_grey: np.ndarray, aligned_crop: np.ndarray, share: float) -> np.ndarray:
    """`(1 - share) * cropped_grey + share * aligned_crop`: the copy gives at most `share`."""
    a = np.asarray(cropped_grey, np.float32)
    b = np.asarray(aligned_crop, np.float32)
    return ((1 - share) * a + share * b).astype(np.float32)


def map_mask_back(
    mask: np.ndarray,
    alignment: Alignment,
    region: Region | None = None,
    *,
    original_shape: tuple[int, int] | None = None,
) -> np.ndarray:
    """A mask in the copy's pixels, sampled onto the aligned grey (or, through `region`, onto the
    original's own pixels, of `original_shape`); 0 outside the copy."""
    if alignment.matrix is None:
        raise ValueError("map_mask_back needs an alignment with a matrix")
    to_copy = np.asarray(alignment.matrix, np.float64)
    if region is None:
        h, w = alignment.grey_shape
    else:
        if original_shape is None:
            raise ValueError("map_mask_back with a region needs original_shape")
        h, w = original_shape[:2]
        s = float(region.scale)
        ox, oy = (float(v) for v in region.offset)
        to_region = np.array([[s, 0, -s * ox], [0, s, -s * oy], [0, 0, 1]], np.float64)
        to_copy = to_copy @ to_region
    out = ops.warp_affine(
        np.asarray(mask, np.float32), to_copy, (w, h), inverse=True, border_value=0.0
    )
    return np.clip(out, 0, 1).astype(np.float32)
