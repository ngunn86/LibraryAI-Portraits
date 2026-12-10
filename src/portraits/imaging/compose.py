"""The white master: dots clipped to the figure, with the code outline laid over them (PIP-08)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from portraits.imaging import ops
from portraits.imaging.halftone import halftone
from portraits.imaging.mask import smooth_mask
from portraits.imaging.outline import outline_layers
from portraits.imaging.tone import tone_to_coverage


@dataclass(frozen=True)
class Master:
    """The white master (N x N x 4 uint8) and the layers the other versions are made from.

    `layers`: `dots` (clipped to the figure), `figure` (anti-aliased), `ring` (the line), all
    0..1, and `dist` (each pixel's distance outside the figure, px).
    """

    rgba: np.ndarray
    layers: Mapping[str, np.ndarray]
    chin_y: float


def chin_row(landmarks) -> float:
    """The chin's row from five landmarks: 0.8 of the eye-to-mouth height below the mouth."""
    k = np.asarray(landmarks, np.float64)
    eye_y, mouth_y = (k[0, 1] + k[1, 1]) / 2, (k[3, 1] + k[4, 1]) / 2
    return float(mouth_y + 0.8 * (mouth_y - eye_y))


def composite(dots: np.ndarray, ring: np.ndarray) -> np.ndarray:
    """White on transparency: the line over the dots; transparent pixels carry no colour."""
    alpha = np.clip(np.maximum(dots, ring), 0, 1)
    out = np.zeros(dots.shape + (4,), np.uint8)
    out[..., :3] = 255
    out[..., 3] = np.round(alpha * 255).astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    return out


def make_master(cropped_grey, cropped_mask, face, settings: Mapping) -> Master:
    """The prototype's ``make_master`` from just after its blend step, moved.

    `cropped_grey` (tones 0..1) and `cropped_mask` (> 0.5 is the figure) are N x N, in the frame;
    `face.box` and `face.landmarks` are in the frame's pixels. None of them is changed.
    """
    grey = np.asarray(cropped_grey, np.float32)
    mask = np.asarray(cropped_mask, np.float32)
    n = grey.shape[0]
    pitch = n / settings["dots_across"]
    box = [float(v) for v in face.box]

    coverage = tone_to_coverage(grey, mask, box, pitch, settings)
    coverage = ops.gaussian_blur(coverage, max(pitch * settings["tone_blur_cells"], 0.1))
    chin_y = chin_row(face.landmarks)
    figure = smooth_mask(mask, settings, chin_y=chin_y)

    dots = halftone(coverage, settings)
    ring, fig_soft, dist = outline_layers(figure, settings)
    dots = dots * fig_soft  # soft edge from the supersampled figure

    layers = {"dots": dots, "figure": fig_soft, "ring": ring, "dist": dist}
    return Master(rgba=composite(dots, ring), layers=layers, chin_y=chin_y)
