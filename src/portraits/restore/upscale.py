"""The Real-ESRGAN upscaler through onnxruntime (PIP-25, step 2), and a stand-in for tests."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)

_CPU = "CPUExecutionProvider"


class ModelMissingError(FileNotFoundError):
    """A model file named in settings isn't there; the message names the path."""


class ModelChecksumError(ValueError):
    """A model file's SHA-256 differs from the one in settings; the message names the path."""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_model_file(
    model_path, sha256: str | None, *, setting: str, allow_unchecked: bool
) -> Path:
    """The model file's path, once it exists and matches `sha256`.

    With no SHA-256 the file is refused, naming `setting`, unless `allow_unchecked` is on (the
    stand-in models tests build; `restore.allow_unchecked_models`). A SHA-256 that differs is
    always refused.
    """
    path = Path(model_path)
    if not path.is_file():
        raise ModelMissingError(f"model file not found: {path}")
    if not sha256:
        if allow_unchecked:
            return path
        raise ModelChecksumError(
            f"model file {path} has no SHA-256 to check against: set {setting}"
        )
    actual = _sha256(path)
    if actual != sha256.lower():
        raise ModelChecksumError(
            f"model file {path} has SHA-256 {actual}, but settings give {sha256}"
        )
    return path


def open_session(model_path, settings, prefix: str):
    """An onnxruntime session on a checked model file (`<prefix>.sha256`), with the settings'
    providers and at most `restore.cpu_threads` CPU threads.

    A provider this onnxruntime doesn't have is skipped with a warning naming it; the CPU is
    always kept last, so the session still runs.
    """
    path = check_model_file(
        model_path,
        settings.value(f"{prefix}.sha256"),
        setting=f"{prefix}.sha256",
        allow_unchecked=bool(settings.value("restore.allow_unchecked_models")),
    )
    import onnxruntime as ort

    available = set(ort.get_available_providers())
    use = []
    for p in settings.value("restore.providers"):
        if p in available:
            use.append(p)
        else:
            log.warning("onnxruntime provider %s is not available here; using %s", p, _CPU)
    if _CPU not in use:
        use.append(_CPU)
    threads = int(settings.value("restore.cpu_threads"))
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1  # the graphs run one node at a time (sequential mode)
    return ort.InferenceSession(str(path), sess_options=options, providers=use)


class Upscaler:
    """A Real-ESRGAN ONNX export: RGB 0..1, NCHW, enlarged by `restore.upscaler.scale`, tiled."""

    def __init__(self, model_path, settings) -> None:
        self.scale = int(settings.value("restore.upscaler.scale"))
        self.tile_px = int(settings.value("restore.upscaler.tile_px"))
        self.overlap_px = int(settings.value("restore.upscaler.tile_overlap_px"))
        self._session = open_session(model_path, settings, "restore.upscaler")
        self._input = self._session.get_inputs()[0].name
        self._output = self._session.get_outputs()[0].name
        self.providers = list(self._session.get_providers())

    def _run(self, tile: np.ndarray) -> np.ndarray:
        """One H x W x 3 tile through the model; (H * scale) x (W * scale) x 3."""
        x = np.ascontiguousarray(tile.transpose(2, 0, 1)[None], dtype=np.float32)
        y = np.asarray(self._session.run([self._output], {self._input: x})[0], np.float32)
        h, w = tile.shape[:2]
        want = (1, 3, h * self.scale, w * self.scale)
        if y.shape != want:
            raise ValueError(
                f"the upscaler gave {y.shape} for a {h} x {w} tile; restore.upscaler.scale "
                f"{self.scale} expects {want}"
            )
        return y[0].transpose(1, 2, 0)

    def upscale(self, rgb: np.ndarray) -> np.ndarray:
        """H x W x 3 float RGB 0..1 -> (H * scale) x (W * scale) x 3 float32 0..1."""
        img = np.clip(np.asarray(rgb, np.float32), 0, 1)
        h, w = img.shape[:2]
        s, t, o = self.scale, self.tile_px, self.overlap_px
        if h <= t and w <= t:
            return np.clip(self._run(img), 0, 1).astype(np.float32)
        out = np.empty((h * s, w * s, 3), np.float32)
        for y0 in range(0, h, t):
            for x0 in range(0, w, t):
                y1, x1 = min(y0 + t, h), min(x0 + t, w)
                # each tile is fed with its overlaps, which are cropped away from the output
                ya, xa = max(y0 - o, 0), max(x0 - o, 0)
                yb, xb = min(y1 + o, h), min(x1 + o, w)
                big = self._run(img[ya:yb, xa:xb])
                core = big[(y0 - ya) * s : (y1 - ya) * s, (x0 - xa) * s : (x1 - xa) * s]
                out[y0 * s : y1 * s, x0 * s : x1 * s] = core
        return np.clip(out, 0, 1).astype(np.float32)


class StubUpscaler:
    """For tests: x4 by interpolation, then an optional `distortion` of the enlarged picture."""

    scale = 4

    def __init__(self, distortion: Callable[[np.ndarray], np.ndarray] | None = None) -> None:
        self.distortion = distortion

    def upscale(self, rgb: np.ndarray) -> np.ndarray:
        img = np.asarray(rgb, np.float32)
        h, w = img.shape[:2]
        big = cv2.resize(img, (w * self.scale, h * self.scale), interpolation=cv2.INTER_CUBIC)
        big = np.clip(big, 0, 1).astype(np.float32)
        if self.distortion is not None:
            big = np.clip(np.asarray(self.distortion(big), np.float32), 0, 1)
        return big.astype(np.float32)
