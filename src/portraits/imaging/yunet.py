"""YuNet's raw face output through cv2.FaceDetectorYN, the model file checked by SHA-256 first."""

from __future__ import annotations

import hashlib
import importlib.resources
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from portraits.config import SETTINGS, Settings

# models/README.md's SHA-256 for face_detection_yunet_2023mar.onnx
YUNET_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
SCORE_THRESHOLD = 0.6
NMS_THRESHOLD = 0.3
TOP_K = 5000


class ModelChecksumError(RuntimeError):
    """The model file's SHA-256 isn't the one expected; it was not loaded."""


@dataclass(frozen=True)
class YunetFace:
    """One face: YuNet's raw [x, y, w, h], five landmarks (5 x 2) and score."""

    box_xywh: tuple[float, float, float, float]
    landmarks: np.ndarray
    score: float


def default_model_path(settings: Settings | None = None) -> Path:
    """The YuNet file named in settings; a relative path is taken from the installed package.

    The model ships as package data (`src/portraits/models/`), so a normal, non-editable install
    finds it too (PIP-04).
    """
    p = Path((settings or SETTINGS).value("paths.yunet_file"))
    return p if p.is_absolute() else Path(str(importlib.resources.files("portraits"))) / p


def check_model(path: Path, sha256: str = YUNET_SHA256) -> None:
    """Refuse a model file whose SHA-256 differs, naming it."""
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != sha256:
        raise ModelChecksumError(f"{path}: SHA-256 {digest} is not the expected {sha256}")


def run_yunet(rgb: np.ndarray, model_path: Path | None = None) -> list[YunetFace]:
    """Every face YuNet finds in an H x W x 3 uint8 RGB picture, at its own size."""
    path = Path(model_path) if model_path is not None else default_model_path()
    check_model(path)
    img = np.asarray(rgb)
    if img.dtype != np.uint8:  # a float picture 0-1, converted as the prototype does
        img = (np.clip(img, 0, 1) * 255).astype(np.uint8)
    if img.ndim == 2:
        img = np.repeat(img[..., None], 3, -1)
    img = img[..., :3]  # an RGBA picture: its colour channels only (R2-8)
    h, w = img.shape[:2]
    det = cv2.FaceDetectorYN.create(str(path), "", (w, h), SCORE_THRESHOLD, NMS_THRESHOLD, TOP_K)
    _, faces = det.detect(np.ascontiguousarray(img[..., ::-1]))  # OpenCV expects BGR
    if faces is None:
        return []
    out = []
    for f in np.asarray(faces, np.float64):
        out.append(
            YunetFace(
                box_xywh=tuple(float(v) for v in f[:4]),
                landmarks=f[4:14].reshape(5, 2).copy(),
                score=float(f[14]),
            )
        )
    return out
