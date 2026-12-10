"""Code checks on the master (STY-06) and on the cut-out's sanity limits (PIP-19; F-15)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from portraits.imaging import ops

# PIP-19's limits: fixed numbers, not recipe settings. The face-box share is proposed (rulings,
# 2026-12-09): PIP-19 says "inside it" without a number; the examples measure 0.96 to 0.98.
FILL_MIN, FILL_MAX = 0.35, 0.80
LARGEST_PIECE_MIN = 0.98
FACE_BOX_MIN = 0.90
BOTTOM_EDGE_MIN = 0.40


def check_master(rgba: np.ndarray, size: int = 1000) -> list[str]:
    """STY-06: size x size RGBA, every visible pixel pure white, top corners transparent."""
    a = np.asarray(rgba)
    if a.shape != (size, size, 4):
        return [f"size {a.shape}, expected {(size, size, 4)}"]
    problems = []
    visible = a[..., 3] > 0
    if (a[..., :3][visible] != 255).any():
        problems.append("non-white visible pixels")
    if a[0, 0, 3] or a[0, size - 1, 3]:
        problems.append("top corners not transparent")
    return problems


@dataclass(frozen=True)
class LimitResult:
    """PIP-19's verdict: `ok`, the broken limits' names in order, and each limit's measure."""

    ok: bool
    failed: list[str] = field(default_factory=list)
    measures: dict[str, float | None] = field(default_factory=dict)


def _face_box_share(figure: np.ndarray, face_box: Sequence[float]) -> float:
    n_rows, n_cols = figure.shape
    x0, y0, x1, y1 = [int(round(float(v))) for v in face_box]
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, n_cols), min(y1, n_rows)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return float(figure[y0:y1, x0:x1].mean())


def check_cutout_limits(
    raw_mask: np.ndarray, *, figure: np.ndarray | None = None, face_box=None
) -> LimitResult:
    """PIP-19's limits in the frame: the largest piece's share on the raw cut-out (before
    smoothing), and the fill, face-box and bottom-edge shares on the smoothed `figure` (or on the
    raw cut-out when none is given). Without a `face_box`, that limit isn't checked."""
    raw = np.asarray(raw_mask) > 0.5
    fig = raw if figure is None else np.asarray(figure) > 0.5

    areas = ops.component_areas(raw)
    total = sum(areas)
    measures: dict[str, float | None] = {
        "fill": float(fig.mean()),
        "largest_piece": areas[-1] / total if total else 0.0,
        "face_box": None if face_box is None else _face_box_share(fig, face_box),
        "bottom_edge": float(fig[-1].mean()),
    }
    failed = []
    if not FILL_MIN <= measures["fill"] <= FILL_MAX:
        failed.append("fill")
    if measures["largest_piece"] < LARGEST_PIECE_MIN:
        failed.append("largest_piece")
    if measures["face_box"] is not None and measures["face_box"] < FACE_BOX_MIN:
        failed.append("face_box")
    if measures["bottom_edge"] < BOTTOM_EDGE_MIN:
        failed.append("bottom_edge")
    return LimitResult(ok=not failed, failed=failed, measures=measures)
