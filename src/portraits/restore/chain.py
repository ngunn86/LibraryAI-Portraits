"""The local enhance chain (PIP-25): descreen, scratch clean-up, upscale, matte, align, drift."""

from __future__ import annotations

import datetime as dt
import math
from contextlib import contextmanager
from dataclasses import dataclass, field

import cv2
import numpy as np

from portraits.imaging import ops
from portraits.imaging.align import Alignment, EnhancedCopy, align_enhanced, local_drift
from portraits.imaging.blend import map_mask_back
from portraits.imaging.checks import LimitResult, check_cutout_limits
from portraits.imaging.compose import chin_row
from portraits.imaging.crop import Region, crop_transform, working_region
from portraits.imaging.descreen import descreen
from portraits.imaging.mask import smooth_mask
from portraits.restore.upscale import ModelChecksumError, ModelMissingError

__all__ = [
    "ChainResult",
    "ModelChecksumError",
    "ModelMissingError",
    "clean_up",
    "run_chain",
]

_LUMA = np.array([0.299, 0.587, 0.114], np.float32)
# A scratch stands at least this far (in tone) above or below what's around it.
_SCRATCH_CONTRAST = 0.12
# ... and crosses calm picture: around it, once thin details are taken out, the tones vary by at
# most this (standard deviation, median along the line). The picture's own line-like detail (eyes,
# a mouth, a plaid, hair) sits among other detail, at 0.05 and more on the three examples, while
# the synthetic scratches' surroundings measure under 0.01.
_CALM_STD = 0.03
# ... and stands alone: beside it, at most this share of the pixels are other thin details (a
# pinstripe or a plaid is a crowd of thin lines, whose surroundings look calm once they're out).
_ALONE_SHARE = 0.05
_INPAINT_RADIUS = 3


# --- the scratch clean-up ------------------------------------------------------------------


def _line_pixels(x0: int, y0: int, x1: int, y1: int) -> tuple[np.ndarray, np.ndarray]:
    n = max(abs(x1 - x0), abs(y1 - y0)) + 1
    xs = np.linspace(x0, x1, n).round().astype(np.intp)
    ys = np.linspace(y0, y1, n).round().astype(np.intp)
    return xs, ys


def _stands_alone(thin: np.ndarray, x0: int, y0: int, x1: int, y1: int, width: int) -> bool:
    """Whether few other thin details lie around the line, along most of its length.

    Measured beside the line's own pixels, as the share of thin pixels within `3 * width + 2`
    of each point, then the median along the line: a scratch crossing another is crowded only
    where they cross, a pinstripe all along.
    """
    reach = 3 * width + 2
    h, w = thin.shape
    ax, ay = max(min(x0, x1) - reach, 0), max(min(y0, y1) - reach, 0)
    bx, by = min(max(x0, x1) + reach + 1, w), min(max(y0, y1) + reach + 1, h)
    roi = thin[ay:by, ax:bx]
    own = np.zeros_like(roi)
    cv2.line(own, (x0 - ax, y0 - ay), (x1 - ax, y1 - ay), 1, 2 * width + 3)
    others = ((roi > 0) & (own == 0)).astype(np.float32)
    crowd = cv2.blur(others, (2 * reach + 1, 2 * reach + 1), borderType=cv2.BORDER_CONSTANT)
    xs, ys = _line_pixels(x0 - ax, y0 - ay, x1 - ax, y1 - ay)
    return float(np.median(crowd[ys, xs])) <= _ALONE_SHARE


def clean_up(grey: np.ndarray, settings) -> np.ndarray:
    """Fill thin bright and dark scratches (at most `scratch_max_width_px` wide, at least
    `scratch_min_length_px` long) by inpainting; a clean picture comes back as it was.

    Thin details are found by top-hat (bright) and black-hat (dark) with a disc wider than a
    scratch; straight runs of them at least the minimum length are found by a probabilistic Hough
    transform, and only those standing alone in calm surroundings are taken as scratches.
    """
    g = np.clip(np.asarray(grey, np.float32), 0, 1)
    width = int(settings.value("restore.cleanup.scratch_max_width_px"))
    length = int(settings.value("restore.cleanup.scratch_min_length_px"))
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * width + 1, 2 * width + 1))
    opened = cv2.morphologyEx(g, cv2.MORPH_OPEN, disc)
    closed = cv2.morphologyEx(g, cv2.MORPH_CLOSE, disc)
    bright = g - opened > _SCRATCH_CONTRAST  # the top-hat
    dark = closed - g > _SCRATCH_CONTRAST  # the black-hat
    thin = (bright | dark).astype(np.uint8)
    lines = cv2.HoughLinesP(
        thin, 1, np.pi / 180, threshold=length, minLineLength=length, maxLineGap=2
    )
    if lines is None:
        return g.copy()
    # the surroundings: the picture with its thin details taken out, and how much it varies
    calm = np.where(bright, opened, np.where(dark, closed, g)).astype(np.float32)
    win = (4 * width + 1, 4 * width + 1)
    mean = cv2.blur(calm, win)
    spread = np.sqrt(np.maximum(cv2.blur(calm * calm, win) - mean * mean, 0))
    scratches = np.zeros_like(thin)
    for x0, y0, x1, y1 in np.asarray(lines).reshape(-1, 4).tolist():
        xs, ys = _line_pixels(x0, y0, x1, y1)
        calm_enough = float(np.median(spread[ys, xs])) <= _CALM_STD
        if calm_enough and _stands_alone(thin, x0, y0, x1, y1, width):
            cv2.line(scratches, (x0, y0), (x1, y1), 1, width + 2)
    # the thin details along the scratches, with their soft edges
    scratches &= cv2.dilate(thin, np.ones((3, 3), np.uint8))
    if not scratches.any():
        return g.copy()
    # Navier-Stokes inpainting: OpenCV's Telea method gives wild values on float32 pictures
    filled = cv2.inpaint(g, scratches, _INPAINT_RADIUS, cv2.INPAINT_NS)
    return np.where(scratches > 0, np.clip(filled, 0, 1), g).astype(np.float32)


# --- the chain -----------------------------------------------------------------------------


class _SystemClock:
    def now(self) -> dt.datetime:
        return dt.datetime.now(dt.UTC)


@dataclass(frozen=True, eq=False)
class ChainResult:
    """What the local chain made of one original.

    `enhanced`: the copy and its alignment when it is used, else `None`; `copy`: the copy that
    was made, used or not (kept with its alignment and drift for the record, PIP-13);
    `used` and, when not, the `reason`; `mask`: the cut-out in the original's own frame
    (H x W float32 0..1, > 0.5 the figure); `limits`: PIP-19's verdict on it, in the portrait's
    frame; `steps` in order and the `seconds` each took (RUN-15); `drift_cells`: the local drift,
    when it was measured; `screen`: what the descreen found (PIP-05).
    """

    enhanced: EnhancedCopy | None
    used: bool
    reason: str | None
    mask: np.ndarray
    limits: LimitResult
    steps: list[str] = field(default_factory=list)
    seconds: dict[str, float] = field(default_factory=dict)
    drift_cells: float | None = None
    screen: object | None = None
    copy: EnhancedCopy | None = None


class _Steps:
    """The steps applied, in order, and the seconds each took on the given clock."""

    def __init__(self, clock) -> None:
        self.clock = clock
        self.names: list[str] = []
        self.seconds: dict[str, float] = {}

    @contextmanager
    def step(self, name: str):
        start = self.clock.now()
        yield
        self.names.append(name)
        took = (self.clock.now() - start).total_seconds()
        self.seconds[name] = self.seconds.get(name, 0.0) + max(took, 0.0)


def _grey(rgb: np.ndarray) -> np.ndarray:
    a = np.asarray(rgb)
    f = a.astype(np.float32) / 255 if a.dtype == np.uint8 else a.astype(np.float32)
    if f.ndim == 2:
        return f
    return (f[..., :3] @ _LUMA).astype(np.float32)


def _three(grey: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(np.dstack([grey, grey, grey]), dtype=np.float32)


def _to_region(points: np.ndarray, region: Region) -> np.ndarray:
    return (np.asarray(points, np.float64) - np.asarray(region.offset)) * region.scale


def _region_to_original(mask: np.ndarray, region: Region, shape: tuple[int, int]) -> np.ndarray:
    """A mask in the working region's pixels, sampled onto the original's; 0 outside it."""
    s = float(region.scale)
    ox, oy = (float(v) for v in region.offset)
    to_region = np.array([[s, 0, -s * ox], [0, s, -s * oy]], np.float64)
    h, w = shape
    out = ops.warp_affine(
        np.asarray(mask, np.float32), to_region, (w, h), inverse=True, border_value=0.0
    )
    return np.clip(out, 0, 1).astype(np.float32)


def _limits_in_frame(mask: np.ndarray, face, settings) -> LimitResult:
    """PIP-19's limits on the cut-out in the portrait's frame (the automatic crop)."""
    recipe = settings.recipe
    n = int(recipe["size_px"])
    t = crop_transform(face, settings).astype(np.float64)
    frame = ops.warp_affine(np.asarray(mask, np.float32), t, (n, n), border_value=0.0)
    kps = np.asarray(face.landmarks, np.float64) @ t[:, :2].T + t[:, 2]
    x0, y0, x1, y1 = (float(v) for v in face.box)
    corners = np.array([[x0, y0], [x1, y1]]) @ t[:, :2].T + t[:, 2]
    box = [*corners[0], *corners[1]]
    figure = smooth_mask(frame, recipe, chin_y=chin_row(kps))
    return check_cutout_limits(frame, figure=figure, face_box=box)


def run_chain(
    original_rgb: np.ndarray, face, settings, *, upscaler, matter, clock=None
) -> ChainResult:
    """The local chain on one original (PIP-25): working region (PIP-23), descreen (PIP-05),
    scratch clean-up, reduction to the upscaler's input size, upscale, matte, alignment and
    drift check (PIP-13), the matte mapped back and checked against PIP-19.

    When the copy is refused (alignment or drift), the matte is made from the descreened working
    region instead. `upscaler.upscale` and `matter.matte` take H x W x 3 float32 RGB 0..1.
    """
    recipe = settings.recipe
    steps = _Steps(clock if clock is not None else _SystemClock())
    original = np.asarray(original_rgb)
    shape = original.shape[:2]

    with steps.step("region"):
        transform = crop_transform(face, settings)
        region = working_region(
            _grey(original),
            transform,
            int(settings.value("max_working_px")),
            size_px=int(recipe["size_px"]),
        )
        grey = np.asarray(region.image, np.float32)
        # one dot cell, and the face box, in the region's own pixels
        cell = recipe["size_px"] / recipe["dots_across"] / float(transform[0, 0]) * region.scale
        b = _to_region(np.reshape(face.box, (2, 2)), region)
        box = [b[0, 0], b[0, 1], b[1, 0], b[1, 1]]

    with steps.step("descreen"):
        descreened, screen = descreen(grey, cell, recipe)

    with steps.step("clean_up"):
        cleaned = clean_up(descreened, settings)

    limit = int(settings.value("restore.upscaler.upscale_input_max_px"))
    h, w = cleaned.shape
    if max(h, w) > limit:
        with steps.step("reduce"):  # never enlarged: only a region over the limit is reduced
            f = limit / max(h, w)
            size = (min(limit, max(1, round(w * f))), min(limit, max(1, round(h * f))))
            cleaned = cv2.resize(cleaned, size, interpolation=cv2.INTER_AREA)

    with steps.step("upscale"):
        copy = np.clip(np.asarray(upscaler.upscale(_three(cleaned)), np.float32), 0, 1)

    with steps.step("matte"):
        matte = np.clip(np.asarray(matter.matte(copy), np.float32), 0, 1)

    with steps.step("align"):
        alignment: Alignment = align_enhanced(descreened, copy, recipe, figure_mask=matte)
    enhanced = EnhancedCopy(rgb=copy, alignment=alignment)

    reason, drift = alignment.reason, None
    if not alignment.refused:
        with steps.step("drift"):
            drift = local_drift(descreened, _grey(copy), alignment, box, cell, recipe)
        most = recipe["enhance_max_drift_cells"]
        if not math.isfinite(drift) or drift > most:  # a NaN drift refuses too (Neon 3.4)
            reason = f"local drift {drift:.2f} dot cells is above enhance_max_drift_cells {most}"
    used = reason is None

    if used:
        with steps.step("map_back"):
            mask = map_mask_back(matte, alignment, region, original_shape=shape)
    else:
        with steps.step("matte_original"):
            own = np.clip(np.asarray(matter.matte(_three(descreened)), np.float32), 0, 1)
        with steps.step("map_back"):
            mask = _region_to_original(own, region, shape)

    with steps.step("limits"):
        limits = _limits_in_frame(mask, face, settings)

    return ChainResult(
        enhanced=enhanced if used else None,
        used=used,
        reason=reason,
        mask=mask,
        limits=limits,
        steps=list(steps.names),
        seconds=dict(steps.seconds),
        drift_cells=drift,
        screen=screen,
        copy=enhanced,
    )
