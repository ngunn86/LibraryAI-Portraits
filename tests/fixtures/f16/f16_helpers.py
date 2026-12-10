"""F-16's test helpers (the Phase 3 gate): the frozen recipe, the examples with their given
landmarks, the package's renders, the prototype's references and the parity measures.

Nothing here is product code. In this folder:
- `recipe-0.5.0.json`: a frozen copy of recipe 0.5.0's settings (`prototype/recipe.py`'s
  `SETTINGS`, with `BOX_LANDMARKS` as `box_landmarks`, as `src/portraits/config.py` holds them),
  plus `max_working_px` (PIP-23's limit, which `render_portrait` reads beside the recipe);
- `examples.json`: each example's face as `prototype/fixtures/<teacher>.json` gives it (box, five
  YuNet landmarks) and its `target_warp_500` (the owner's framing at 500 px; times 2 at 1,000 px,
  as `prototype/run_examples.py` makes it).

Read in place, never copied or changed: the originals as decoded
(`prototype/parity/inputs/<teacher>.rgb.png`), the cut-outs (`prototype/fixtures/*.cutout.png`),
the references (`prototype/out/<teacher>.{auto-crop,owner-framing}.png` and
`prototype/out/versions/<teacher>/*.png`) and `prototype/recipe.py`, loaded by file path under a
private name (no `sys.path` change, no `__pycache__`) only to make the owner-framing references
that `prototype/out/` doesn't hold (black-and-white and 500 px at the owner's framing), from the
prototype's own `make_master`, `bw_version` and `small` with the frozen settings.

Every render here runs with the face detector blocked (`no_detector`), so the crop comes only from
the given landmarks.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import functools
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PROTOTYPE = REPO / "prototype"
PARITY_INPUTS = PROTOTYPE / "parity" / "inputs"
OUT = PROTOTYPE / "out"
EXAMPLES = ("charles-fillmore", "emilie-cady", "ernest-holmes")
FRAMINGS = ("auto-crop", "owner-framing")
VERSIONS = ("white-1000", "white-500", "bw-1000", "bw-500")
RECIPE_0_5_0_HASH = "b502a5ffc77416873b802567a34cd8e2fde670ae5b87d0ffeb4e82c2a5cf7334"

# the card's tolerances (STY-07)
MIN_OVERLAP = 0.98
MAX_ALPHA_DIFF = 0.02
DOTS_ACROSS = 110
DOTS_TOLERANCE = 1.0


# ---------- the frozen recipe ----------


def frozen() -> dict:
    """`recipe-0.5.0.json` as a fresh dict."""
    return json.loads((HERE / "recipe-0.5.0.json").read_text())


def gate_settings(**recipe_changes):
    """F-51's `Settings` whose recipe (and `max_working_px`) are the frozen copy's, not the live
    ones; everything else is the committed settings' (`portraits.config.SETTINGS`, looked up when
    called). `recipe_changes` change the frozen recipe (for the failure example only)."""
    import portraits.config as config

    f = frozen()
    data = config.SETTINGS.as_dict()
    data["recipe"] = {**f["recipe"], **recipe_changes}
    data["max_working_px"] = f["max_working_px"]
    return config.Settings(data)


# ---------- the examples, with their given landmarks ----------


def given() -> dict:
    return json.loads((HERE / "examples.json").read_text())["examples"]


@functools.cache
def _original(tid: str) -> np.ndarray:
    with Image.open(PARITY_INPUTS / f"{tid}.rgb.png") as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8).copy()


@functools.cache
def _cutout(tid: str) -> np.ndarray:
    with Image.open(PROTOTYPE / "fixtures" / f"{tid}.cutout.png") as im:
        a = np.asarray(im).astype(np.float32) / 255
    return a[..., -1] if a.ndim == 3 else a


def example(tid: str) -> dict:
    """Fresh copies of one example's inputs: `original` (H x W x 3 uint8 RGB), `mask` (H x W
    float32 0..1), `face` (box and landmarks from `examples.json`, F-12's attribute names),
    `face_dict` (the prototype's form) and `framing` (2 x 3 float32, the owner's at 1,000 px)."""
    g = given()[tid]
    box = [float(v) for v in g["box"]]
    kps = np.asarray(g["landmarks"], np.float64)
    return dict(
        original=_original(tid).copy(),
        mask=_cutout(tid).copy(),
        face=SimpleNamespace(
            box=list(box),
            landmarks=kps.copy(),
            score=float(g["score"]),
            from_pre_box=False,
            too_small=False,
        ),
        face_dict=dict(box=list(box), kps=kps.copy()),
        framing=np.asarray(g["target_warp_500"], np.float32) * 2,
    )


# ---------- the detector, blocked ----------

DETECTOR_CALLS: list[str] = []


def _blocked(name: str):
    def refuse(*args, **kwargs):
        DETECTOR_CALLS.append(name)
        raise AssertionError(f"F-16 gives the landmarks: {name} must not be called")

    return refuse


@contextlib.contextmanager
def no_detector():
    """Every way to the face detector refuses (and is recorded in `DETECTOR_CALLS`) inside."""
    import portraits.imaging.face as face
    import portraits.imaging.yunet as yunet

    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(face, "find_face", _blocked("find_face")))
        stack.enter_context(mock.patch.object(yunet, "run_yunet", _blocked("run_yunet")))
        if hasattr(cv2, "FaceDetectorYN"):
            stack.enter_context(
                mock.patch.object(cv2, "FaceDetectorYN", SimpleNamespace(create=_blocked("YN")))
            )
        if hasattr(cv2, "FaceDetectorYN_create"):
            stack.enter_context(mock.patch.object(cv2, "FaceDetectorYN_create", _blocked("YN")))
        yield


# ---------- the package's renders ----------


def portrait_input(tid: str, framing: str, **extra):
    from portraits.imaging.recipe import PortraitInput

    e = example(tid)
    return PortraitInput(
        original=e["original"],
        face=e["face"],
        mask=e["mask"],
        framing=e["framing"] if framing == "owner-framing" else None,
        **extra,
    )


@functools.cache
def _render(tid: str, framing: str):
    from portraits.imaging.recipe import render_portrait

    with no_detector():
        return render_portrait(portrait_input(tid, framing), gate_settings())


def render(tid: str, framing: str):
    """The package's `render_portrait` on one example with the frozen settings (cached)."""
    return _render(tid, framing)


# ---------- the references ----------


def _read_rgba(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("RGBA")).copy()


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    was = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = was
    return mod


@functools.cache
def _prototype():
    return _load("_f16_prototype_recipe", PROTOTYPE / "recipe.py")


@functools.cache
def _prototype_owner_versions(tid: str) -> dict[str, np.ndarray]:
    """The prototype's four versions at the owner's framing, from its own code and the frozen
    settings (`prototype/versions.py`'s steps with `warp=`)."""
    p = _prototype()
    s = frozen()["recipe"]
    e = example(tid)
    rgb = e["original"].astype(np.float32) / 255
    white, info = p.make_master(rgb, e["mask"], e["face_dict"], s, warp=e["framing"], layers=True)
    bw = p.bw_version(info["layers"], s)
    return {
        "white-1000": white,
        "white-500": p.small(white, s),
        "bw-1000": bw,
        "bw-500": p.small(bw, s),
    }


def reference(tid: str, framing: str, version: str) -> np.ndarray:
    """The prototype's version, RGBA uint8:
    - `white-1000`: `prototype/out/<tid>.<framing>.png`;
    - the others at the automatic crop: `prototype/out/versions/<tid>/<version>.png`;
    - the others at the owner's framing: the prototype's code (see `_prototype_owner_versions`)."""
    if version == "white-1000":
        return _read_rgba(OUT / f"{tid}.{framing}.png")
    if framing == "auto-crop":
        return _read_rgba(OUT / "versions" / tid / f"{version}.png")
    return _prototype_owner_versions(tid)[version].copy()


def prototype_owner_white(tid: str) -> np.ndarray:
    return _prototype_owner_versions(tid)["white-1000"].copy()


# ---------- the measures ----------


def alpha01(rgba: np.ndarray) -> np.ndarray:
    return np.asarray(rgba)[..., 3].astype(np.float64) / 255


def dot_layer(rgba: np.ndarray, version: str) -> np.ndarray:
    """Where the dots are, 0..1: the alpha of a white version; grey times alpha of a
    black-and-white one (its alpha is the footprint; its dots are white on black)."""
    a = alpha01(rgba)
    if version.startswith("bw"):
        return np.asarray(rgba)[..., 0].astype(np.float64) / 255 * a
    return a


def filled(alpha: np.ndarray) -> np.ndarray:
    """The figure a version shows: everything not reached from the border through transparency
    (`prototype/run_examples.py`'s `filled`)."""
    b = (np.asarray(alpha) > 0.3).astype(np.uint8)
    b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    _, lab = cv2.connectedComponents((b == 0).astype(np.uint8), connectivity=4)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    return ~(np.isin(lab, list(border)) & (b == 0))


def figure_overlap(ours: np.ndarray, ref: np.ndarray) -> float:
    """IoU of the two figures (`filled` of each alpha)."""
    a, b = filled(alpha01(ours)), filled(alpha01(ref))
    return float((a & b).sum() / max((a | b).sum(), 1))


def mean_alpha_difference(ours: np.ndarray, ref: np.ndarray) -> float:
    return float(np.abs(alpha01(ours) - alpha01(ref)).mean())


def mean_dot_difference(ours: np.ndarray, ref: np.ndarray, version: str) -> float:
    return float(np.abs(dot_layer(ours, version) - dot_layer(ref, version)).mean())


def dots_across(layer: np.ndarray) -> float:
    """Dots across the side: side x the screen's frequency along its grid (cycles per pixel),
    found as the strongest peak of the FFT of the central region (25-85% down, 20-80% across,
    `prototype/measure_dots.py`'s region), Hann-windowed, padded to 2,048 and refined to a
    fraction of a bin by a parabola through the peak's neighbours."""
    n = layer.shape[1]
    h = layer.shape[0]
    r = np.asarray(layer, np.float64)[int(h * 0.25) : int(h * 0.85), int(n * 0.2) : int(n * 0.8)]
    r = r - r.mean()
    r = r * np.outer(np.hanning(r.shape[0]), np.hanning(r.shape[1]))
    p = 2048
    f = np.abs(np.fft.fftshift(np.fft.fft2(r, s=(p, p))))
    c = p // 2
    yy, xx = np.mgrid[:p, :p]
    f[np.hypot(yy - c, xx - c) < p * 0.04] = 0  # image content, not the screen
    f[:, :c] = 0  # one half-plane (the spectrum is symmetric)
    iy, ix = np.unravel_index(int(np.argmax(f)), f.shape)

    def vertex(a: float, b: float, cc: float) -> float:
        d = a - 2 * b + cc
        return 0.0 if d == 0 else 0.5 * (a - cc) / d

    fy = (iy + vertex(f[iy - 1, ix], f[iy, ix], f[iy + 1, ix]) - c) / p
    fx = (ix + vertex(f[iy, ix - 1], f[iy, ix], f[iy, ix + 1]) - c) / p
    return float(n * np.hypot(fx, fy))


def measures(ours: np.ndarray, ref: np.ndarray, version: str) -> dict:
    return dict(
        overlap=round(figure_overlap(ours, ref), 4),
        alpha_diff=round(mean_alpha_difference(ours, ref), 4),
        dot_diff=round(mean_dot_difference(ours, ref, version), 4),
        dots_across=round(dots_across(dot_layer(ours, version)), 2),
    )


def parity_problems(m: dict, version: str) -> list[str]:
    """What breaks the card's tolerances, in words (empty when within them)."""
    out = []
    if m["overlap"] < MIN_OVERLAP:
        out.append(f"figure overlap {m['overlap']} < {MIN_OVERLAP}")
    if m["alpha_diff"] > MAX_ALPHA_DIFF:
        out.append(f"mean alpha difference {m['alpha_diff']} > {MAX_ALPHA_DIFF}")
    if version.startswith("bw") and m["dot_diff"] > MAX_ALPHA_DIFF:
        out.append(f"mean dot-layer difference {m['dot_diff']} > {MAX_ALPHA_DIFF}")
    if abs(m["dots_across"] - DOTS_ACROSS) > DOTS_TOLERANCE:
        out.append(f"{m['dots_across']} dots across, not {DOTS_ACROSS} +/- {DOTS_TOLERANCE:g}")
    return out


# ---------- a fake clock for the chain (F-04's clock shape) ----------


class FakeClock:
    def __init__(self) -> None:
        self._now = dt.datetime(2026, 12, 10, 1, 0, tzinfo=dt.UTC)

    def now(self) -> dt.datetime:
        return self._now

    def monotonic(self) -> float:
        return 0.0

    def time(self) -> float:
        return self._now.timestamp()

    def sleep(self, seconds: float) -> None:
        self._now += dt.timedelta(seconds=seconds)
