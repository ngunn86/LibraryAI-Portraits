"""The other versions (D-39): black-and-white (STY-08) and the 500 px copies (STY-09)."""

from __future__ import annotations

from collections.abc import Mapping

import cv2
import numpy as np


def bw_version(layers: Mapping[str, np.ndarray], settings: Mapping) -> np.ndarray:
    """STY-08, option C: inside the figure white where the master has dots, black elsewhere; the
    gap and the line black (white when `bw_edge` is "white"); transparent beyond the line's outer
    edge, so the footprint is the master's. `layers` are the master's (F-15's `Master.layers`)."""
    g, w = settings["outline_gap_px"], settings["outline_width_px"]
    dots = np.asarray(layers["dots"])
    fig, ring, dist = (np.asarray(layers[k]) for k in ("figure", "ring", "dist"))
    outer = np.maximum(np.clip((g + w + 0.5) - dist, 0, 1), fig)  # soft outer edge of the line
    value = dots * fig + (ring if settings["bw_edge"] == "white" else 0)
    out = np.zeros(dots.shape + (4,), np.uint8)
    out[..., :3] = np.round(np.clip(value, 0, 1) * 255)[..., None].astype(np.uint8)
    out[..., 3] = np.round(np.clip(outer, 0, 1) * 255).astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    return out


def small(rgba: np.ndarray, settings: Mapping) -> np.ndarray:
    """STY-09: `small_px` square, area-averaged with premultiplied alpha, so edges stay clean."""
    n = settings["small_px"]
    src = np.asarray(rgba)
    a = src[..., 3:4].astype(np.float32) / 255
    pm = np.concatenate([src[..., :3].astype(np.float32) * a, a], axis=2)
    pm = cv2.resize(pm, (n, n), interpolation=cv2.INTER_AREA)
    a2 = pm[..., 3:4]
    out = np.zeros((n, n, 4), np.uint8)
    out[..., :3] = np.round(np.clip(pm[..., :3] / np.maximum(a2, 1e-6), 0, 255)).astype(np.uint8)
    out[..., 3] = np.round(a2[..., 0] * 255).astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    return out


def check_bw(rgba: np.ndarray, master: np.ndarray | None = None) -> list[str]:
    """STY-08's check: square RGBA; every visible pixel grey (R = G = B); top corners transparent;
    and, given the master, opaque wherever it shows (one pixel in from its edges; over 0.1%
    of that footprint not opaque fails)."""
    a = np.asarray(rgba)
    n = a.shape[0] if a.ndim else 0
    if a.ndim != 3 or a.shape != (n, n, 4):
        return [f"size {a.shape}, expected square RGBA"]
    problems = []
    c = a[..., :3][a[..., 3] > 0].astype(int)
    if (c[:, 0] != c[:, 1]).any() or (c[:, 1] != c[:, 2]).any():
        problems.append("visible pixels that aren't grey")
    if a[0, 0, 3] or a[0, n - 1, 3]:
        problems.append("top corners not transparent")
    if master is not None:
        m = np.asarray(master)
        shows = cv2.erode((m[..., 3] > 0).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        if shows.shape != a.shape[:2]:
            problems.append(f"size {a.shape} differs from the master's {m.shape}")
        elif shows.any() and (a[..., 3][shows] < 255).mean() > 0.001:
            problems.append("not opaque everywhere the master shows")
    return problems
