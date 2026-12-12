"""The board (TRI-05): `board.json` and its PNGs on the dark page colour, beside `result.json`."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from portraits.files import trial_path
from portraits.imaging.io import decode_image
from portraits.pipeline.trial_set import load_examples

BOARD = "board.json"
RESULT = "result.json"


def page_rgb(ctx: Any) -> tuple[int, int, int]:
    r, g, b = (int(v) for v in ctx.settings.value("check_page_rgb"))
    return r, g, b


def on_page_png(rgba: np.ndarray, page: tuple[int, int, int]) -> bytes:
    """An RGBA (or RGB) picture laid over the page colour, as an opaque 8-bit RGB PNG."""
    a = np.asarray(rgba)
    if a.ndim == 2:
        a = np.dstack([a, a, a])
    if a.shape[2] == 4:
        alpha = a[..., 3:4].astype(np.float64) / 255.0
        rgb = a[..., :3].astype(np.float64) * alpha + np.asarray(page, np.float64) * (1 - alpha)
        a = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(a[..., :3], dtype=np.uint8), "RGB").save(buf, "PNG")
    return buf.getvalue()


def write_json(ctx: Any, trial_run_id: str, name: str, doc: Any) -> Path:
    rel = trial_path(trial_run_id, name)
    text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    ctx.store.put(rel, text.encode("utf-8"))
    return Path(ctx.store.path(rel))


def read_json(ctx: Any, trial_run_id: str, name: str) -> Any:
    return json.loads(ctx.store.get(trial_path(trial_run_id, name)).decode("utf-8"))


def _target_image(ctx: Any, trial_run_id: str, teacher_id: str, page) -> str | None:
    """The example's hand-made portrait on the page colour, written once; its file name."""
    targets = {e.teacher_id: e.target for e in load_examples()}
    if teacher_id not in targets:
        return None
    name = f"target-{teacher_id}.png"
    rel = trial_path(trial_run_id, name)
    if not ctx.store.exists(rel):
        pic = decode_image(targets[teacher_id].read_bytes())
        rgba = pic.rgb if pic.alpha is None else np.dstack([pic.rgb, pic.alpha])
        ctx.store.put(rel, on_page_png(rgba, page))
    return name


def _side(draft: dict | None, blend: float) -> dict:
    if draft is None:
        return {"blend": blend, "image": None, "score": None, "passed": None}
    return {"blend": blend, "image": draft.get("image"), "score": draft.get("score"),
            "passed": draft.get("passed")}


def _trial_board(ctx: Any, result: dict, page) -> dict:
    winner = result.get("winner")
    win = None if winner is None else (winner["route"], winner["blend"])
    contenders = [{**c, "winner": (c["route"], c["blend"]) == win} for c in result["contenders"]]
    routes = list(dict.fromkeys(c["route"] for c in result["contenders"]))
    blended = {c["route"]: c["blend"] for c in result["contenders"] if c["blend"] > 0}
    rows = []
    for item in result["items"]:
        cells = []
        for route in routes:
            b = blended.get(route, 0.0)
            drafts = {d["blend"]: d for d in item["drafts"] if d["route"] == route}
            cells.append({"route": route, "blended": _side(drafts.get(b), b),
                          "no_blend": _side(drafts.get(0.0), 0.0)})
        target = None
        if item["is_example"]:
            target = _target_image(ctx, result["trial_run_id"], item["teacher_id"], page)
        rows.append({k: item[k] for k in ("label", "case", "teacher_id", "is_example",
                                          "expected")} | {"target": target, "cells": cells})
    return {"winner": None if win is None else {"route": win[0], "blend": win[1]},
            "contenders": contenders, "rows": rows}


def _side_by_side_board(result: dict) -> dict:
    """The enhance's two drafts per original, and each check's disagreements (AC-07)."""
    enhance = result["steps"]["enhance"]
    rows = [
        {"label": i["input"], "cells": [
            {"route": "local_chain", **{k: i["local"].get(k) for k in ("image", "score",
                                                                        "passed")}},
            {"route": "cloud_edit", **{k: i["cloud"].get(k) for k in ("image", "score",
                                                                       "passed")}},
        ]}
        for i in enhance["items"]
    ]
    disagreements = {
        step: [i for i in s["items"] if i.get("agree") is False]
        for step, s in result["steps"].items() if step != "enhance"
    }
    verdicts = {step: s["verdict"] for step, s in result["steps"].items()}
    return {"compared": result["compared"], "verdicts": verdicts, "rows": rows,
            "disagreements": disagreements}


def write_board(ctx: Any, trial_run_id: str) -> Path:
    """`board.json` from the run's `result.json`; every image it names is a PNG beside it."""
    result = read_json(ctx, trial_run_id, RESULT)
    page = page_rgb(ctx)
    body = (_side_by_side_board(result) if result["kind"] == "side_by_side"
            else _trial_board(ctx, result, page))
    board = {"trial_run_id": trial_run_id, "kind": result["kind"], "page_rgb": list(page),
             "stopped_by": result.get("stopped_by"), **body}
    return write_json(ctx, trial_run_id, BOARD, board)
