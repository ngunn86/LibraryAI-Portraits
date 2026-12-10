"""Descreen and edge-preserving blur (PIP-05): the prototype's detect_screen and descreen, moved."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from portraits.imaging import ops

# Moved from recipe 0.5.0 unchanged: at most 12 candidates, peaks 0.02 cycles/px apart, directions
# 20 degrees apart, and each peak's first harmonic notched with it.
_MAX_CANDIDATES = 12
_MIN_PEAK_SEPARATION = 0.02
_MIN_DIRECTION_DEG = 20
_HARMONICS = (1, 2)
_MEDIAN_REACH = 7  # half of ops.median_filter_15's window
_MAX_REACH = 2  # half of ops.maximum_filter_5's window


@dataclass(frozen=True)
class ScreenInfo:
    """What descreen found and applied (PIP-05: recorded)."""

    screen_found: bool
    screen_peaks: list[list[float]] = field(default_factory=list)
    edge_blur_sigma_px: float = 0.5


def _frequencies(h: int, w: int) -> tuple[np.ndarray, np.ndarray]:
    """The fftshifted frequency grid in cycles/px: a column of fy and a row of fx."""
    fy = (np.arange(h) - h // 2)[:, None] / h
    fx = (np.arange(w) - w // 2)[None, :] / w
    return fy, fx


def detect_screen(grey: np.ndarray, settings: Mapping) -> list[tuple[float, float]]:
    """Find a printed dot screen: compact spectral peaks standing well above their surroundings.

    Returns the peak frequencies (fy, fx) in cycles/px, strongest first, one of each symmetric
    pair, or [] when there aren't peaks in at least `screen_min_peaks` directions.
    """
    h, w = grey.shape
    m = ops.log_spectrum(np.asarray(grey, np.float32))
    # Peaks are taken only where fy >= 0 (the rows from h // 2 down), so the slow 15 x 15 median
    # is worked out on those rows alone, with the rows above them the median and the 5 x 5 maximum
    # reach: the same values as the whole spectrum's, in about half the time.
    top = max(h // 2 - _MAX_REACH - _MEDIAN_REACH, 0)
    near = m[top:] - ops.median_filter_15(m[top:])
    row0 = h // 2 - top
    d = near[row0:]
    fy, fx = _frequencies(h, w)
    fy = fy[h // 2 :]
    fr = np.hypot(fy, fx)
    cand = (
        (d > settings["screen_peak_log"])
        & (fr > settings["screen_min_cyc_px"])
        & (d == ops.maximum_filter_5(near)[row0:])
    )
    ys, xs = np.nonzero(cand)
    order = np.argsort(-d[ys, xs])
    peaks: list[tuple[float, float]] = []
    for i in order[:_MAX_CANDIDATES]:
        f = (float(fy[ys[i], 0]), float(fx[0, xs[i]]))
        if all(np.hypot(f[0] - p[0], f[1] - p[1]) > _MIN_PEAK_SEPARATION for p in peaks):
            peaks.append(f)
    # a screen needs at least two directions (a lattice), not just one line pattern
    dirs: list[float] = []
    for f in peaks:
        a = np.degrees(np.arctan2(f[0], f[1])) % 180
        if all(min(abs(a - x), 180 - abs(a - x)) > _MIN_DIRECTION_DEG for x in dirs):
            dirs.append(a)
    return peaks if len(dirs) >= settings["screen_min_peaks"] else []


def _notch(h: int, w: int, peaks: list[tuple[float, float]], sigma_bins: float) -> np.ndarray:
    """Gaussian notches at each peak, its mirror and their first harmonics, on the shifted grid."""
    fy, fx = _frequencies(h, w)
    notch = np.ones((h, w), np.float32)
    sig_y, sig_x = sigma_bins / h, sigma_bins / w
    for py, px in peaks:
        for k in _HARMONICS:
            for sy, sx in ((py, px), (-py, -px)):
                cy, cx = k * sy, k * sx
                if abs(cy) < 0.5 and abs(cx) < 0.5:
                    notch *= 1 - np.exp(-(((fy - cy) / sig_y) ** 2 + ((fx - cx) / sig_x) ** 2) / 2)
    return notch


def descreen(grey: np.ndarray, cell_px: float, settings: Mapping) -> tuple[np.ndarray, ScreenInfo]:
    """Notch out a printed dot screen, if any, then blur with an edge-preserving filter.

    `cell_px`: one output dot cell in `grey`'s own pixels. The blur is `descreen_blur_cells`
    cells when a screen was found, else `edge_blur_cells`, and never under half a pixel.
    """
    h, w = grey.shape
    peaks = detect_screen(grey, settings)
    out = np.array(grey, dtype=np.float32)  # a copy: the caller's grey is left as it is
    if peaks:
        spectrum = np.fft.fftshift(np.fft.fft2(out))
        spectrum *= _notch(h, w, peaks, settings["notch_sigma_bins"])
        out = np.real(np.fft.ifft2(np.fft.ifftshift(spectrum))).astype(np.float32)
        del spectrum
    blur_cells = settings["descreen_blur_cells"] if peaks else settings["edge_blur_cells"]
    sigma_space = max(blur_cells * float(cell_px), 0.5)
    out = ops.bilateral_filter(np.clip(out, 0, 1), settings["edge_blur_color"], sigma_space)
    info = ScreenInfo(
        screen_found=bool(peaks),
        screen_peaks=[[round(a, 4), round(b, 4)] for a, b in peaks],
        edge_blur_sigma_px=round(float(sigma_space), 2),
    )
    return np.clip(out, 0, 1).astype(np.float32, copy=False), info
