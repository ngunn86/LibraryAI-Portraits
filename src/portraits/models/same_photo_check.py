"""Same-photograph tie-break: the local vision model judges pairs F-42 finds unclear (PIP-20)."""

from __future__ import annotations

import io
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from portraits.db.cache import cache_key, get_cached, put_cached
from portraits.models.client import ModelRequest

__all__ = [
    "SAME_PHOTO_SCHEMA",
    "SamePhotoVerdict",
    "same_photo_check",
    "unclear_resolver",
]

STEP = "same_photo"
PROMPT_NAME = "same_photo.md"
PROMPT_VERSION = "1"  # the prompt's own "same_photo v1"
MAX_PX = 800  # PIP-22: the two previews are reduced to 800 px on the long side
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / PROMPT_NAME
_CACHE_ROUTE = "pair"  # keeps the pair cache's keys apart from the model client's own

_STRINGS = {"type": "array", "items": {"type": "string"}}
SAME_PHOTO_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["same", "different", "unsure"]},
        "evidence": _STRINGS,
        "differences_that_survive_copying": _STRINGS,
    },
    "required": ["verdict", "evidence", "differences_that_survive_copying"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class SamePhotoVerdict:
    verdict: str  # "same", "different" or "unsure", the model's answer
    same: bool  # True for "same" and "unsure" (D-50)
    evidence: list[str]
    differences: list[str]
    pair: tuple[str, str]  # the two preview SHA-256s, sorted


def _prompt_text() -> str:
    """The prompt below its `---` line: the header above it is notes, not sent."""
    text = PROMPT_PATH.read_text(encoding="utf-8")
    return text.split("\n---\n", 1)[1].strip()


def _preview_png(image: Any) -> bytes:
    """A preview as an 8-bit PNG, reduced by area averaging to at most 800 px, never enlarged."""
    a = np.asarray(image)
    if a.dtype != np.uint8 or not (a.ndim == 2 or (a.ndim == 3 and a.shape[2] == 3)):
        raise ValueError(f"a preview must be a uint8 grey or RGB array, got {a.dtype} {a.shape}")
    h, w = a.shape[:2]
    if max(w, h) > MAX_PX:
        s = MAX_PX / max(w, h)
        size = (MAX_PX, max(1, round(h * s))) if w >= h else (max(1, round(w * s)), MAX_PX)
        a = cv2.resize(np.ascontiguousarray(a), size, interpolation=cv2.INTER_AREA)
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(a), "L" if a.ndim == 2 else "RGB").save(buf, "PNG")
    return buf.getvalue()


def _pair_key(pair: tuple[str, str]) -> str:
    # The sorted SHA-256s make the key the same in either order (ruled 2026-12-09).
    return cache_key(list(pair), STEP, None, PROMPT_VERSION, None, 0, route=_CACHE_ROUTE)


def _verdict(stored: dict) -> SamePhotoVerdict:
    return SamePhotoVerdict(
        verdict=stored["verdict"],
        same=stored["verdict"] != "different",
        evidence=list(stored["evidence"]),
        differences=list(stored["differences"]),
        pair=tuple(stored["pair"]),
    )


def same_photo_check(ctx: Any, a: Any, b: Any) -> SamePhotoVerdict:
    """Ask the model whether `a` and `b` (items with `image` and `preview_sha256`) are the same
    photograph. A pair already answered, in either order, makes no call."""
    pair = tuple(sorted([str(a.preview_sha256).lower(), str(b.preview_sha256).lower()]))
    key = _pair_key(pair)
    hit = get_cached(ctx.db, key)
    if hit is not None:
        return _verdict(hit)

    request = ModelRequest(
        step=STEP,
        prompt_name=PROMPT_NAME,
        prompt_version=PROMPT_VERSION,
        text=_prompt_text(),
        schema=SAME_PHOTO_SCHEMA,
        images=(_preview_png(a.image), _preview_png(b.image)),
    )
    answer = ctx.models.call_json(request).parsed  # errors pass through; nothing is cached
    stored = {
        "pair": list(pair),
        "verdict": answer["verdict"],
        "evidence": list(answer["evidence"]),
        "differences": list(answer.get("differences_that_survive_copying") or []),
    }
    put_cached(ctx.db, key, stored)
    return _verdict(stored)


@dataclass
class _Resolver:
    """`resolve(a, b) -> bool` for F-42's `group_by_photograph`; keeps every verdict it gave."""

    ctx: Any
    verdicts: list[SamePhotoVerdict] = field(default_factory=list)

    def __call__(self, a: Any, b: Any) -> bool:
        verdict = same_photo_check(self.ctx, a, b)
        self.verdicts.append(verdict)
        return verdict.same


def unclear_resolver(ctx: Any) -> Callable[[Any, Any], bool]:
    """The resolver F-42's `group_by_photograph` takes; its `verdicts` list each pair's evidence."""
    return _Resolver(ctx)
