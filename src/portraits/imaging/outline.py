"""The code outline: a band a set gap outside the figure, anti-aliased (STY-02, PIP-07; F-15)."""

from __future__ import annotations

from collections.abc import Mapping

import cv2
import numpy as np

from portraits.imaging import ops


def outline_layers(figure: np.ndarray, settings: Mapping) -> tuple[np.ndarray, ...]:
    """The line's alpha, the anti-aliased figure and the distance outside it (px), all N x N.

    Each is measured on the figure supersampled `supersample` times, as the prototype's
    ``make_master`` does: the line is the band more than `outline_gap_px` and at most
    `outline_gap_px + outline_width_px` outside the figure. Nothing clips it but the square, so
    where the figure leaves the square the line runs off with it.
    """
    n = figure.shape[0]
    ss = int(settings["supersample"])
    fig_ss = cv2.resize(
        np.asarray(figure, np.float32), (n * ss, n * ss), interpolation=cv2.INTER_LINEAR
    )
    inside_ss = (fig_ss > 0.5).astype(np.float32)
    fig_soft = cv2.resize(inside_ss, (n, n), interpolation=cv2.INTER_AREA)
    d_ss = ops.distance_outside(inside_ss) / ss
    g, w = settings["outline_gap_px"], settings["outline_width_px"]
    ring_ss = ((d_ss > g) & (d_ss <= g + w)).astype(np.float32)
    ring = cv2.resize(ring_ss, (n, n), interpolation=cv2.INTER_AREA)
    dist = cv2.resize(d_ss.astype(np.float32), (n, n), interpolation=cv2.INTER_AREA)
    return ring, fig_soft, dist


def draw_outline(mask: np.ndarray, settings: Mapping) -> np.ndarray:
    """The line's alpha (N x N, 0..1) around the smoothed figure `mask` (> 0.5 is the figure)."""
    ring, _, _ = outline_layers(mask, settings)
    return ring
