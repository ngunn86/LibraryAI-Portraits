"""Helpers for F-56's acceptance tests: the examples read in place, settings in isolation, a fake
clock, spies around the chain's two models, tiny ONNX stand-ins and synthetic pictures.

Nothing here is product code. The prototype's fixtures (`prototype/fixtures/*.json`, `*.cutout.png`)
and the owner's originals as parity inputs (`prototype/parity/inputs/*.rgb.png`) are only read,
never copied or changed. Loaded by the F-56 acceptance tests by file path (see `load_helpers`).

F-30's shapes (its locked tests, build/F-30 75edd88; ruling 2026-12-09) are read here and nowhere
else: `copy_image(enhanced)` (the `EnhancedCopy`'s picture, `.rgb`) and `copy_correlation(enhanced)`
(its `Alignment`'s correlation, `.alignment.correlation`). The moved-features copy is F-30's
generator, `tests/fixtures/f30/make_copies.py`'s `move_features`, loaded by file path (read-only).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
PARITY_INPUTS = REPO / "prototype" / "parity" / "inputs"
PROTO_FIXTURES = REPO / "prototype" / "fixtures"
EXAMPLES = ("charles-fillmore", "emilie-cady", "ernest-holmes")

# recipe 0.5.0's crop and dot pitch (STY-03), for the dot cell in the original's pixels
SIZE_PX = 1000
DOTS_ACROSS = 110
EYE_MOUTH_FRAC = 0.221


# ---------- the examples, read in place ----------


def original_rgb(name: str) -> np.ndarray:
    """The owner's original as F-39's `decode_image` gives it: H x W x 3 uint8 RGB."""
    with Image.open(PARITY_INPUTS / f"{name}.rgb.png") as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8).copy()


def grey_of(rgb: np.ndarray) -> np.ndarray:
    """L = 0.299 R + 0.587 G + 0.114 B, float32 0..1 (uint8 input is divided by 255)."""
    a = np.asarray(rgb, np.float32)
    if np.asarray(rgb).dtype == np.uint8:
        a = a / 255
    return (a @ np.array([0.299, 0.587, 0.114], np.float32)).astype(np.float32)


def cutout(name: str) -> np.ndarray:
    """The example's stand-in cut-out, in the original's own frame: H x W float32 0..1."""
    with Image.open(PROTO_FIXTURES / f"{name}.cutout.png") as im:
        return np.asarray(im.convert("L"), dtype=np.float32) / 255


def face(name: str) -> SimpleNamespace:
    """The fixture's face (given, not detected), with F-12's `FaceResult` attributes."""
    fx = json.loads((PROTO_FIXTURES / f"{name}.json").read_text())["face"]
    return SimpleNamespace(
        box=[float(v) for v in fx["box"]],
        landmarks=np.asarray(fx["kps"], np.float64),
        score=float(fx["score"]),
        from_pre_box=False,
        too_small=False,
    )


def cell_px(face_obj) -> float:
    """One dot cell in the original's pixels: (size_px / dots_across) / the crop's scale."""
    k = np.asarray(face_obj.landmarks, np.float64)
    eye_mouth = np.linalg.norm((k[3] + k[4]) / 2 - (k[0] + k[1]) / 2)
    scale = EYE_MOUTH_FRAC * SIZE_PX / eye_mouth
    return (SIZE_PX / DOTS_ACROSS) / scale


def iou(a: np.ndarray, b: np.ndarray) -> float:
    fa, fb = np.asarray(a) > 0.5, np.asarray(b) > 0.5
    return float((fa & fb).sum() / max((fa | fb).sum(), 1))


# ---------- F-30's shapes, read in one place ----------


def copy_image(enhanced) -> np.ndarray:
    return np.asarray(enhanced.rgb)


def copy_correlation(enhanced) -> float:
    return float(enhanced.alignment.correlation)


# ---------- settings in isolation ----------


def settings(monkeypatch, tmp_path: Path, overrides: dict | None = None):
    """F-51's settings with no workstation file read: the local settings and secrets files point
    at paths under tmp_path that don't exist."""
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(tmp_path / "no-local-settings.toml"))
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(tmp_path / "no-env-file"))
    monkeypatch.delenv("LIBRARY_API_URL", raising=False)
    from portraits.config import load_settings

    return load_settings(overrides=dict(overrides or {}))


def sha256_of(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------- a fake clock (F-04's clock shape: now() gives an aware datetime) ----------


class FakeClock:
    def __init__(self) -> None:
        self._now = dt.datetime(2026, 12, 9, 1, 0, tzinfo=dt.UTC)

    def now(self) -> dt.datetime:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += dt.timedelta(seconds=seconds)

    def sleep(self, seconds: float) -> None:
        self.advance(seconds)


# ---------- spies around the chain's two models ----------


class Stop(Exception):
    """Raised by a spy to end a run early, once it has seen what the test needs."""


class SpyUpscaler:
    """Wraps an upscaler; records every input; optionally advances a clock or stops the run."""

    def __init__(
        self, inner, clock: FakeClock | None = None, seconds: float = 0.0, stop: bool = False
    ) -> None:
        self.inner, self.clock, self.seconds, self.stop = inner, clock, seconds, stop
        self.inputs: list[np.ndarray] = []

    def upscale(self, rgb):
        self.inputs.append(np.array(rgb, copy=True))
        if self.stop:
            raise Stop("upscaler input recorded")
        out = self.inner.upscale(rgb)
        if self.clock is not None:
            self.clock.advance(self.seconds)
        return out


class SpyMatter:
    """Wraps a matter; records every input; optionally advances a clock."""

    def __init__(self, inner, clock: FakeClock | None = None, seconds: float = 0.0) -> None:
        self.inner, self.clock, self.seconds = inner, clock, seconds
        self.inputs: list[np.ndarray] = []

    def matte(self, rgb):
        self.inputs.append(np.array(rgb, copy=True))
        out = self.inner.matte(rgb)
        if self.clock is not None:
            self.clock.advance(self.seconds)
        return out


# ---------- the moved-features copy (F-30's generator, read-only) ----------

F30_COPIES = REPO / "tests" / "fixtures" / "f30" / "make_copies.py"


def f30_copies():
    """F-30's `make_copies.py`, loaded by file path under a private name."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("_f56_f30_make_copies", F30_COPIES)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def move_features(
    copy_rgb: np.ndarray, landmarks_in_copy, cell_in_copy: float, cells: float = 1.2
) -> np.ndarray:
    """Move the eyes and mouth corners (landmarks 0, 1, 3 and 4, in the copy's pixels) by about
    `cells` dot cells, a local change no overall alignment can fix: F-30's `move_features`."""
    k = np.asarray(landmarks_in_copy, np.float64)[[0, 1, 3, 4]]
    out = f30_copies().move_features(np.asarray(copy_rgb, np.float32), k, cell_in_copy, cells)
    return np.clip(out, 0, 1).astype(np.float32)


# ---------- tiny ONNX stand-ins (built with the `onnx` dev package; no real weights) ----------


def _save(model, path: Path) -> Path:
    import onnx

    model.ir_version = 8
    onnx.checker.check_model(model)
    onnx.save(model, str(path))
    return path


def make_upscaler_onnx(
    path: Path,
    scale: int = 4,
    gains=(0.5, 1.0, 0.25),
    input_name: str = "lr_pixels",
    output_name: str = "sr_pixels",
) -> Path:
    """A Real-ESRGAN-shaped stand-in: 1 x 3 x H x W float in, each channel enlarged `scale` times by
    nearest neighbour (every pixel repeated) and multiplied by its own gain, out. The gains differ
    per channel, so a model fed BGR gives a different picture."""
    from onnx import TensorProto, helper, numpy_helper

    x = helper.make_tensor_value_info(input_name, TensorProto.FLOAT, [1, 3, "h", "w"])
    y = helper.make_tensor_value_info(output_name, TensorProto.FLOAT, [1, 3, "hs", "ws"])
    inits = [
        numpy_helper.from_array(np.zeros(0, np.float32), "roi"),
        numpy_helper.from_array(np.array([1, 1, scale, scale], np.float32), "scales"),
        numpy_helper.from_array(np.asarray(gains, np.float32).reshape(1, 3, 1, 1), "gains"),
    ]
    nodes = [
        helper.make_node(
            "Resize",
            [input_name, "roi", "scales"],
            ["enlarged"],
            mode="nearest",
            coordinate_transformation_mode="asymmetric",
            nearest_mode="floor",
        ),
        helper.make_node("Mul", ["enlarged", "gains"], [output_name]),
    ]
    graph = helper.make_graph(nodes, "upscaler_standin", [x], [y], inits)
    return _save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)]), path)


def expected_upscale(rgb: np.ndarray, scale: int = 4, gains=(0.5, 1.0, 0.25)) -> np.ndarray:
    big = np.repeat(np.repeat(np.asarray(rgb, np.float32), scale, axis=0), scale, axis=1)
    return np.clip(big * np.asarray(gains, np.float32), 0, 1).astype(np.float32)


MATTE_WEIGHTS = (0.5, 0.3, 0.2)


def make_matter_onnx(
    path: Path,
    size: int,
    weights=MATTE_WEIGHTS,
    input_name: str = "pixel_values",
    output_name: str = "alpha",
) -> Path:
    """A BiRefNet-shaped stand-in: 1 x 3 x S x S in (fixed S), 1 x 1 x S x S out, each output pixel
    the weighted sum of the three (normalised) channels at that pixel (a 1 x 1 convolution)."""
    from onnx import TensorProto, helper, numpy_helper

    x = helper.make_tensor_value_info(input_name, TensorProto.FLOAT, [1, 3, size, size])
    y = helper.make_tensor_value_info(output_name, TensorProto.FLOAT, [1, 1, size, size])
    w = numpy_helper.from_array(np.asarray(weights, np.float32).reshape(1, 3, 1, 1), "w")
    node = helper.make_node("Conv", [input_name, "w"], [output_name], kernel_shape=[1, 1])
    graph = helper.make_graph([node], "matter_standin", [x], [y], [w])
    return _save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)]), path)


# ---------- synthetic pictures ----------


def clean_picture(h: int = 360, w: int = 280) -> np.ndarray:
    """A photo-like grey picture: a soft ramp, a brighter oval head with a soft edge, and a faint
    fine texture. float32 0..1."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    g = 0.3 + 0.4 * xx / w
    d = np.hypot(xx - w * 0.5, (yy - h * 0.42) * 0.8)
    g = np.where(d < w * 0.25, 0.75, g).astype(np.float32)
    g = cv2.GaussianBlur(g, (0, 0), 2.0)
    rng = np.random.default_rng(56)
    texture = cv2.GaussianBlur(rng.normal(0, 0.03, (h, w)).astype(np.float32), (0, 0), 1.5)
    return np.clip(g + texture, 0, 1).astype(np.float32)


# (start, end, thickness px, change in tone): three bright and three dark scratches, each at
# most 3 px wide (restore.cleanup.scratch_max_width_px) and much longer than 15 px
# (restore.cleanup.scratch_min_length_px)
SCRATCHES = (
    ((20, 40), (180, 60), 1, +0.35),
    ((30, 300), (250, 250), 2, +0.30),
    ((200, 20), (230, 200), 3, +0.40),
    ((40, 120), (40, 250), 1, -0.30),
    ((100, 330), (260, 340), 2, -0.35),
    ((150, 80), (260, 160), 3, -0.30),
)


def scratched(clean: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The clean picture with SCRATCHES drawn on it; returns (picture, where the scratches are)."""
    h, w = clean.shape
    out = clean.astype(np.float32).copy()
    where = np.zeros((h, w), bool)
    for p0, p1, thickness, change in SCRATCHES:
        m = np.zeros((h, w), np.uint8)
        cv2.line(m, p0, p1, 1, thickness, lineType=cv2.LINE_8)
        out = np.where(m > 0, out + change, out)
        where |= m > 0
    return np.clip(out, 0, 1).astype(np.float32), where


def large_original() -> tuple[np.ndarray, SimpleNamespace]:
    """A 4,000 x 5,000 (wide x high) original with a real face: Holmes enlarged to 5,000 px high
    and widened to 4,000 px by repeating its edges. Returns (rgb uint8, face in its pixels)."""
    small = original_rgb("ernest-holmes")
    h, w = small.shape[:2]
    new_w, new_h = round(w * 5000 / h), 5000
    big = cv2.resize(small, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    left = (4000 - new_w) // 2
    big = cv2.copyMakeBorder(big, 0, 0, left, 4000 - new_w - left, cv2.BORDER_REPLICATE)
    f = face("ernest-holmes")
    sx, sy = new_w / w, new_h / h
    box = [f.box[0] * sx + left, f.box[1] * sy, f.box[2] * sx + left, f.box[3] * sy]
    kps = np.asarray(f.landmarks) * [sx, sy] + [left, 0]
    return big, SimpleNamespace(
        box=box, landmarks=kps, score=f.score, from_pre_box=False, too_small=False
    )
