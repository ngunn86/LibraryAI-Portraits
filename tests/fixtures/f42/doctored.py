"""F-42's fixtures: the three originals and the prototype's doctored copies.

`variants()` is `prototype/same_photo.py`'s generator, copied here unchanged in
substance (recipe 0.5.0), so the tests never import from `prototype/`. The originals are read in
place from `prototype/parity/inputs/<tid>.rgb.png` (each original exactly as Pillow decoded
it, 8-bit RGB).

`doctored_copies()` replays the prototype's run: one `numpy.random.default_rng(1)`, used for the
"same" copies of the three teachers in order, then for the "different" pairs in order, so the
"noisy rescan" copies are the prototype's own and the counts line up
with `prototype/out/same-photo.json`.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
PARITY = ROOT / "prototype" / "parity"
SAME_PHOTO_JSON = ROOT / "prototype" / "out" / "same-photo.json"
RESULTS_JSON = PARITY / "results.json"
EXAMPLES = ["charles-fillmore", "emilie-cady", "ernest-holmes"]


def load_rgb_u8(tid: str) -> np.ndarray:
    """The original as 8-bit RGB, shape (H, W, 3), dtype uint8."""
    return np.asarray(Image.open(PARITY / "inputs" / f"{tid}.rgb.png").convert("RGB")).copy()


def gray8(rgb_u8: np.ndarray) -> np.ndarray:
    """The prototype's `gray8`: L = 0.299 R + 0.587 G + 0.114 B on rgb / 255, clipped, x 255,
    truncated."""
    rgb = rgb_u8.astype(np.float32) / 255
    g = (rgb @ np.array([0.299, 0.587, 0.114], np.float32)).astype(np.float32)
    return (np.clip(g, 0, 1) * 255).astype(np.uint8)


def variants(g: np.ndarray, rng: np.random.Generator) -> dict[str, np.ndarray]:
    """`prototype/same_photo.py`'s ten doctored copies of a grey uint8 picture."""
    h, w = g.shape
    out = {}
    out["crop 80%"] = g[int(h * .08):int(h * .88), int(w * .1):int(w * .9)]
    out["half size"] = cv2.resize(g, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    out["double size"] = cv2.resize(g, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC)
    m = cv2.getRotationMatrix2D((w / 2, h / 2), 4, 1.0)
    out["rotated 4\u00b0"] = cv2.warpAffine(g, m, (w, h), borderMode=cv2.BORDER_REPLICATE)
    ok, enc = cv2.imencode(".jpg", g, [cv2.IMWRITE_JPEG_QUALITY, 25])
    out["jpeg q25"] = cv2.imdecode(enc, 0)
    out["blurred"] = cv2.GaussianBlur(g, (0, 0), 1.5)
    out["darker, flatter"] = np.clip(
        (g.astype(np.float32) / 255) ** 1.6 * 200 + 20, 0, 255).astype(np.uint8)
    yy, xx = np.mgrid[0:h, 0:w]
    screen = (np.sin((xx + yy) * 0.9) * np.sin((xx - yy) * 0.9) * 0.5 + 0.5)
    out["reprinted (dot screen)"] = np.clip(g * (0.75 + 0.5 * screen) - 30, 0, 255).astype(np.uint8)
    out["mirrored"] = g[:, ::-1]
    noisy = g.astype(np.float32) + rng.normal(0, 12, g.shape)
    out["noisy rescan"] = np.clip(noisy, 0, 255).astype(np.uint8)
    return out


def doctored_copies():
    """Return (originals, same, diff), keyed as in `prototype/out/same-photo.json`.

    originals: {tid: grey uint8}; same: {"<tid> / <variant>": (tid, copy)};
    diff: {"<a> vs <b>" or "<a> vs <b> (<variant>)": (a, picture of b)}.
    """
    rng = np.random.default_rng(1)
    originals = {t: gray8(load_rgb_u8(t)) for t in EXAMPLES}
    same = {}
    for t, g in originals.items():
        for name, v in variants(g, rng).items():
            same[f"{t} / {name}"] = (t, v)
    diff = {}
    ts = list(originals)
    for i in range(len(ts)):
        for j in range(i + 1, len(ts)):
            diff[f"{ts[i]} vs {ts[j]}"] = (ts[i], originals[ts[j]])
            for name, v in variants(originals[ts[j]], rng).items():
                diff[f"{ts[i]} vs {ts[j]} ({name})"] = (ts[i], v)
    return originals, same, diff


def reference_counts() -> dict:
    """`prototype/out/same-photo.json`, read in place."""
    return json.loads(SAME_PHOTO_JSON.read_text(encoding="utf-8"))


def reference_dhash() -> dict:
    """`results.json`'s `dhash` block, read in place."""
    return json.loads(RESULTS_JSON.read_text(encoding="utf-8"))["dhash"]
