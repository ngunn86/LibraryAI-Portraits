"""BiRefNet matting through onnxruntime (PIP-25, step 3; PIP-03), and a stand-in for tests."""

from __future__ import annotations

import cv2
import numpy as np

from portraits.restore.upscale import open_session


class Matter:
    """A BiRefNet ONNX export: S x S RGB normalised in, its last output a one-channel matte (or
    its logits), 1 x 1 x H x W, resized from its own size to the picture's."""

    def __init__(self, model_path, settings) -> None:
        self.size = int(settings.value("restore.matte.matte_input_px"))
        self.mean = np.asarray(settings.value("restore.matte.mean"), np.float32)
        self.std = np.asarray(settings.value("restore.matte.std"), np.float32)
        self.logits = bool(settings.value("restore.matte.output_is_logits"))
        self._session = open_session(model_path, settings, "restore.matte")
        self._input = self._session.get_inputs()[0].name
        # multi-output BiRefNet exports put side outputs first and the final matte last
        self._output = self._session.get_outputs()[-1].name
        self.providers = list(self._session.get_providers())

    def matte(self, rgb: np.ndarray) -> np.ndarray:
        """H x W x 3 float RGB 0..1 -> H x W float32 matte 0..1 (1 the figure)."""
        img = np.clip(np.asarray(rgb, np.float32), 0, 1)
        h, w = img.shape[:2]
        n = self.size
        small = cv2.resize(img, (n, n), interpolation=cv2.INTER_LINEAR)
        x = ((small - self.mean) / self.std).transpose(2, 0, 1)[None]
        y = self._session.run([self._output], {self._input: np.ascontiguousarray(x, np.float32)})
        out = np.asarray(y[0], np.float32)
        if out.ndim < 2 or any(d != 1 for d in out.shape[:-2]):
            raise ValueError(f"the matte model gave {out.shape}; expected one channel (1, 1, H, W)")
        m = out.reshape(out.shape[-2:])  # squeezed: 1 x 1 x H x W -> H x W
        if self.logits:
            m = 1 / (1 + np.exp(-np.clip(m, -60, 60)))
        m = np.clip(m, 0, 1).astype(np.float32)
        return np.clip(cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR), 0, 1)


class StubMatter:
    """For tests: the given mask, resized (bilinear) to each picture's size."""

    def __init__(self, mask: np.ndarray) -> None:
        self.mask = np.asarray(mask, np.float32)

    def matte(self, rgb: np.ndarray) -> np.ndarray:
        h, w = np.asarray(rgb).shape[:2]
        out = cv2.resize(self.mask, (w, h), interpolation=cv2.INTER_LINEAR)
        return np.clip(out, 0, 1).astype(np.float32)
