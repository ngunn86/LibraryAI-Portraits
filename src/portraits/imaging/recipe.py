"""The whole code recipe in one call, `render_portrait` (recipe 0.5.0's `make_master` flow)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np

from portraits.config import Settings
from portraits.imaging import blend, ops
from portraits.imaging.align import EnhancedCopy, local_drift
from portraits.imaging.align import to_grey as copy_grey
from portraits.imaging.checks import LimitResult, check_cutout_limits
from portraits.imaging.compose import make_master
from portraits.imaging.crop import Region, crop_transform, working_region
from portraits.imaging.descreen import ScreenInfo, descreen
from portraits.imaging.io import grey as to_grey
from portraits.imaging.versions import bw_version, small


@dataclass(frozen=True, eq=False)
class PortraitInput:
    """One original and what the recipe needs with it, all in the original's pixels.

    `face`: anything with `box` [x0, y0, x1, y1] and five `landmarks` (F-12's `FaceResult`);
    `mask`: the cut-out, > 0.5 the figure; `enhanced`: an F-30 copy, or None; `framing`: a 2 x 3
    transform to the frame that replaces the automatic crop, or None.

    The copy must be aligned to the descreened working grey of this same crop (the whole original
    when it is at most `max_working_px`, else F-12's working region for the crop in use, `framing`
    included); a copy aligned to a grey of another shape is not blended.
    """

    original: np.ndarray
    face: object
    mask: np.ndarray
    enhanced: EnhancedCopy | None = None
    framing: np.ndarray | None = None


@dataclass(frozen=True, eq=False)
class PortraitImages:
    """The four versions (`white-1000`, `white-500`, `bw-1000`, `bw-500`) and what the steps found.

    `crop`: the transform used (original px -> frame); `blend_reason`: why a given copy wasn't
    blended, else None; `limits`: PIP-19's verdict on the cut-out in the frame (F-15).
    """

    images: Mapping[str, np.ndarray]
    screen: ScreenInfo
    crop: np.ndarray
    blended: bool
    blend_reason: str | None
    limits: LimitResult


def _to_region(region: Region) -> np.ndarray:
    """3 x 3: original px -> region px."""
    s = float(region.scale)
    ox, oy = (float(v) for v in region.offset)
    return np.array([[s, 0, -s * ox], [0, s, -s * oy], [0, 0, 1]], np.float64)


def _apply(points, transform: np.ndarray) -> np.ndarray:
    p = np.asarray(points, np.float64).reshape(-1, 2)
    t = np.asarray(transform, np.float64)
    return p @ t[:2, :2].T + t[:2, 2]


def _copy_to_blend(
    enhanced: EnhancedCopy,
    grey: np.ndarray,
    to_frame: np.ndarray,
    face_box_grey: np.ndarray,
    cell_px: float,
    recipe: Mapping,
) -> tuple[np.ndarray | None, str | None]:
    """The copy's grey in the frame, ready to blend, or (None, why not). `grey` is what the copy
    was aligned to (the descreened original or its working region), `to_frame` its 3 x 3 crop.
    The drift check is repeated here, as the prototype's make_master does."""
    alignment = enhanced.alignment
    if alignment.refused or alignment.matrix is None:
        return None, f"the enhanced copy's alignment was refused: {alignment.reason or 'no reason'}"
    if tuple(alignment.grey_shape) != tuple(grey.shape[:2]):
        # aligned to another grey (say the automatic crop's region when framing is given):
        # its matrix would place the copy out of position in this frame
        return None, (
            f"the enhanced copy was aligned to a grey of {tuple(alignment.grey_shape)}, "
            f"not this crop's working grey of {tuple(grey.shape[:2])}"
        )
    drift = local_drift(grey, copy_grey(enhanced.rgb), alignment, face_box_grey, cell_px, recipe)
    if not math.isfinite(drift) or drift > recipe["enhance_max_drift_cells"]:
        why = f"face drift {drift:.2f} cells is over enhance_max_drift_cells"
        return None, f"{why} {recipe['enhance_max_drift_cells']}"
    return blend.copy_in_frame(enhanced.rgb, alignment, to_frame[:2], recipe), None


def render_portrait(inp: PortraitInput, settings: Settings) -> PortraitImages:
    """Descreen, crop, blend the copy (if given and usable), the white master, then the
    black-and-white version and the 500 px copies, in the prototype's order. Changes no input."""
    recipe = settings.recipe
    n = recipe["size_px"]
    pitch = n / recipe["dots_across"]

    crop = crop_transform(inp.face, settings) if inp.framing is None else inp.framing
    crop = np.array(crop, np.float32)
    w3 = np.vstack([np.asarray(crop, np.float64), [0, 0, 1]])

    # PIP-23: a large original is worked on through its region (the crop's square plus 25%)
    max_px = settings.value("max_working_px")
    region = working_region(to_grey(inp.original), crop, max_px, size_px=n)
    to_region = _to_region(region)
    to_frame = w3 @ np.linalg.inv(to_region)  # region px -> frame
    scale = float(np.sqrt(abs(np.linalg.det(to_frame[:2, :2]))))
    grey, screen = descreen(region.image, pitch / scale, recipe)
    cropped = ops.warp_affine(grey, to_frame, (n, n), "cubic")

    blended, reason = False, None
    if inp.enhanced is not None:
        box_grey = _apply(np.asarray(inp.face.box, np.float64), to_region).ravel()
        aligned, reason = _copy_to_blend(
            inp.enhanced, grey, to_frame, box_grey, pitch / scale, recipe
        )
        if aligned is not None:
            cropped = blend.blend_enhanced(cropped, aligned, recipe["enhance_blend"])
            blended = True

    cropped_mask = ops.warp_affine(
        np.asarray(inp.mask, np.float32), crop, (n, n), "linear", border_value=0.0
    )
    face_frame = SimpleNamespace(
        box=_apply(np.asarray(inp.face.box, np.float64), crop).ravel().tolist(),
        landmarks=_apply(inp.face.landmarks, crop),
    )
    master = make_master(cropped, cropped_mask, face_frame, recipe)
    limits = check_cutout_limits(
        cropped_mask, figure=master.layers["figure"], face_box=face_frame.box
    )

    white = master.rgba
    bw = bw_version(master.layers, recipe)
    images = {
        "white-1000": white,
        "white-500": small(white, recipe),
        "bw-1000": bw,
        "bw-500": small(bw, recipe),
    }
    return PortraitImages(
        images=images,
        screen=screen,
        crop=crop,
        blended=blended,
        blend_reason=reason,
        limits=limits,
    )
