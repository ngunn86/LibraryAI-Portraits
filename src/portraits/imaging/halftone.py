"""Halftone: round white dots on a 45 degree grid, supersampled, on transparency (STY-01; F-14)."""

from __future__ import annotations

import threading
from collections.abc import Mapping

import cv2
import numpy as np

_maps: dict[tuple[int, int, float, float], np.ndarray] = {}
_builds = 0
_lock = threading.Lock()


def _build_threshold_map(n: int, ss: int, pitch: float, angle_deg: float) -> np.ndarray:
    """Euclidean round-dot screen: per (super)pixel threshold in 0..1 (low = turns white first)."""
    m = n * ss
    y, x = np.mgrid[:m, :m].astype(np.float32)
    x = (x + 0.5) / ss
    y = (y + 0.5) / ss
    a = np.radians(angle_deg)
    u = (x * np.cos(a) + y * np.sin(a)) / pitch
    v = (-x * np.sin(a) + y * np.cos(a)) / pitch
    u = 2 * (u - np.floor(u)) - 1  # -1..1 within the cell
    v = 2 * (v - np.floor(v)) - 1
    au, av = np.abs(u), np.abs(v)
    centre = (au + av) <= 1
    key = np.where(centre, 2 - (au**2 + av**2), (1 - au) ** 2 + (1 - av) ** 2)
    # rank-normalise the key over one cell so coverage maps to area exactly
    g = np.linspace(-1, 1, 401, dtype=np.float32)
    gu, gv = np.meshgrid(g, g)
    gau, gav = np.abs(gu), np.abs(gv)
    gk = np.sort(
        np.where(gau + gav <= 1, 2 - (gau**2 + gav**2), (1 - gau) ** 2 + (1 - gav) ** 2).ravel()
    )
    rank = np.searchsorted(gk, key.ravel()).reshape(key.shape) / gk.size
    return (1 - rank).astype(np.float32)


def threshold_map(n: int, supersample: int, pitch: float, angle_deg: float) -> np.ndarray:
    """The screen's threshold map, ``(n * supersample)`` square, built once per recipe and kept.

    The kept map is read-only, so no caller can change it for the next portrait.
    """
    global _builds
    key = (int(n), int(supersample), float(pitch), float(angle_deg))
    with _lock:
        found = _maps.get(key)
        if found is None:
            found = _build_threshold_map(*key)
            found.flags.writeable = False
            _maps[key] = found
            _builds += 1
    return found


def halftone(coverage: np.ndarray, settings: Mapping) -> np.ndarray:
    """Screen the coverage (N x N, 0..1) as dots: the dots' alpha, not yet clipped to the figure."""
    n = coverage.shape[0]
    ss = int(settings["supersample"])
    thr = threshold_map(n, ss, n / settings["dots_across"], settings["grid_angle_deg"])
    cov_ss = cv2.resize(
        np.asarray(coverage, np.float32), (n * ss, n * ss), interpolation=cv2.INTER_LINEAR
    )
    dots_ss = (cov_ss > thr).astype(np.float32)
    return cv2.resize(dots_ss, (n, n), interpolation=cv2.INTER_AREA)


def halftone_stats() -> dict:
    """Counts for tests: how many threshold maps have actually been built."""
    return {"threshold_map_builds": _builds}
