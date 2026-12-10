"""F-41's test helpers: the examples' inputs, the prototype read in place, and the measures.

Nothing here is product code. `prototype/recipe.py` is loaded by file path under a private name
(no `sys.path` change, no `__pycache__` written); `prototype/parity/inputs/`, `prototype/fixtures/`
and `prototype/out/` are only read, never copied or changed. F-30's copy generator,
`tests/fixtures/f30/make_copies.py`, is loaded the same way, read-only. Loaded by F-41's
acceptance tests by file path.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
PROTOTYPE = REPO / "prototype" / "recipe.py"
PARITY = REPO / "prototype" / "parity"
FIXTURES = REPO / "prototype" / "fixtures"
OUT = REPO / "prototype" / "out"
F30_COPIES = REPO / "tests" / "fixtures" / "f30" / "make_copies.py"
EXAMPLES = ("charles-fillmore", "emilie-cady", "ernest-holmes")
N = 1000
SMALL = 500
VERSIONS = ("white-1000", "white-500", "bw-1000", "bw-500")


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
def prototype():
    """The prototype's recipe module (recipe 0.5.0), loaded once from its file."""
    return _load("_f41_prototype_recipe", PROTOTYPE)


@functools.cache
def copies():
    """F-30's synthetic copy generator (`tests/fixtures/f30/make_copies.py`), read-only."""
    return _load("_f41_f30_make_copies", F30_COPIES)


def settings(**changes) -> dict:
    """Recipe 0.5.0's settings as a plain dict of the prototype's names (as F-14's and F-15's
    tests pass to the imaging functions)."""
    s = dict(prototype().SETTINGS)
    s.update(changes)
    return s


# ---------- the examples, as the tests give them to render_portrait ----------


@functools.cache
def _example(tid: str):
    with Image.open(PARITY / "inputs" / f"{tid}.rgb.png") as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.uint8).copy()
    with Image.open(FIXTURES / f"{tid}.cutout.png") as im:
        mask = np.asarray(im).astype(np.float32) / 255
    if mask.ndim == 3:
        mask = mask[..., -1]
    fx = json.loads((FIXTURES / f"{tid}.json").read_text())
    box = [float(v) for v in fx["face"]["box"]]
    kps = np.asarray(fx["face"]["kps"], np.float64)
    framing = np.asarray(fx["target_warp_500"], np.float32) * 2  # the owner's framing at 1,000 px
    return rgb, mask, box, kps, framing


def example(tid: str) -> dict:
    """Fresh copies of one example's inputs: `original` (H x W x 3 uint8 RGB), `mask` (H x W
    float32 0..1, the fixture cut-out), `face` (a SimpleNamespace with `box` and `landmarks`, in
    the original's pixels) and `framing` (2 x 3 float32, the owner's framing at 1,000 px)."""
    rgb, mask, box, kps, framing = _example(tid)
    return dict(
        original=rgb.copy(),
        mask=mask.copy(),
        face=SimpleNamespace(box=list(box), landmarks=kps.copy()),
        framing=framing.copy(),
        face_dict=dict(box=list(box), kps=kps.copy()),
    )


def prototype_crop(tid: str) -> np.ndarray:
    e = example(tid)
    return prototype().crop_transform(e["face_dict"], settings())


# ---------- the prototype's own results, read in place or computed by its code ----------


@functools.cache
def _prototype_master(tid: str, owner_framing: bool = False):
    p = prototype()
    e = example(tid)
    rgb = e["original"].astype(np.float32) / 255
    warp = e["framing"] if owner_framing else None
    master, info = p.make_master(rgb, e["mask"], e["face_dict"], settings(), warp=warp, layers=True)
    return master, info["layers"]


def prototype_master(tid: str) -> tuple[np.ndarray, dict]:
    """The prototype's white master (RGBA uint8, automatic crop) and its layers, fresh copies."""
    master, layers = _prototype_master(tid)
    return master.copy(), {k: np.asarray(v).copy() for k, v in layers.items()}


@functools.cache
def _prototype_blended(tid: str) -> np.ndarray:
    """The prototype's master with F-30's keyed copy of the example blended in (its own
    alignment, as `prototype/test_enhance_mechanics.py` makes it)."""
    p = prototype()
    e = example(tid)
    c = copies().example_copies(tid, settings())
    rgb = e["original"].astype(np.float32) / 255
    master, info = p.make_master(rgb, e["mask"], e["face_dict"], settings(), enhanced=c["keyed"])
    assert info["enhance_blend"]["used"], info["enhance_blend"]
    return master


def prototype_blended(tid: str) -> np.ndarray:
    return _prototype_blended(tid).copy()


def reference(tid: str, which: str) -> np.ndarray:
    """A stored reference as RGBA uint8: `which` is `auto-crop` or `owner-framing`
    (`prototype/out/<tid>.<which>.png`)."""
    with Image.open(OUT / f"{tid}.{which}.png") as im:
        return np.asarray(im.convert("RGBA")).copy()


# ---------- measures ----------


def alpha01(rgba: np.ndarray) -> np.ndarray:
    return np.asarray(rgba)[..., 3].astype(np.float64) / 255


def filled(alpha: np.ndarray) -> np.ndarray:
    """The figure a version shows: everything not reached from the border through transparency
    (the prototype's `run_examples.filled`)."""
    b = (np.asarray(alpha) > 0.3).astype(np.uint8)
    b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    _, lab = cv2.connectedComponents((b == 0).astype(np.uint8), connectivity=4)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    return ~(np.isin(lab, list(border)) & (b == 0))


def overlap(a: np.ndarray, b: np.ndarray) -> float:
    a, b = np.asarray(a, bool), np.asarray(b, bool)
    return float((a & b).sum() / max((a | b).sum(), 1))


def premultiplied_area_small(rgba: np.ndarray, n: int) -> np.ndarray:
    """STY-09's method, written out here: area averaging with premultiplied alpha, fully
    transparent pixels carrying no colour."""
    a = rgba[..., 3:4].astype(np.float32) / 255
    pm = np.concatenate([rgba[..., :3].astype(np.float32) * a, a], axis=2)
    pm = cv2.resize(pm, (n, n), interpolation=cv2.INTER_AREA)
    a2 = pm[..., 3:4]
    out = np.zeros((n, n, 4), np.uint8)
    out[..., :3] = np.round(np.clip(pm[..., :3] / np.maximum(a2, 1e-6), 0, 255)).astype(np.uint8)
    out[..., 3] = np.round(a2[..., 0] * 255).astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    return out


def master_shows(master: np.ndarray) -> np.ndarray:
    """Where the master shows, one pixel in from its edges (the prototype's check_bw)."""
    return cv2.erode((master[..., 3] > 0).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
