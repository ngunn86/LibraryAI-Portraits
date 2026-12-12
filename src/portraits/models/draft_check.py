"""The draft check (PIP-09): the local vision model judges a draft against its original, and the
"compare with target" mode scores a draft against a hand-made portrait (TRI-08)."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any

import numpy as np

from portraits.imaging.io import Picture, decode_image, model_image
from portraits.models.client import ModelRequest

__all__ = [
    "COMPARE_SCHEMA",
    "CRITERIA",
    "DRAFTCHECK_SCHEMA",
    "CompareScores",
    "Criterion",
    "DraftCheckOptions",
    "DraftVerdict",
    "compare_with_target",
    "draft_check",
]

STEP = "draft_check"  # the compare mode runs under this step too (ruled, 2026-12-10)
CRITERIA = ("outline", "cutout", "texture", "likeness", "crop")
NOTE_CRITERION = "try_again"
DRAFTCHECK_PROMPT = "draftcheck.md"
COMPARE_PROMPT = "compare.md"
DRAFTCHECK_VERSION = "1"  # draftcheck.md's "v1"
COMPARE_VERSION = "2"  # compare.md's "v2": pass means 4 or 5 (Neon R2-15)
PROMPT_VERSION = DRAFTCHECK_VERSION  # the draft check's, under its older name

_PROMPTS = Path(__file__).resolve().parent / "prompts"
PASS_SCORE = 4  # both prompts: "pass means 4 or 5"; a lower score fails whatever `pass` says
# Byte-for-byte copies of design/portraits/targets/, shipped as package data (Neon 4.4)
_TARGETS_PACKAGE = "portraits.models"
_TARGETS_DIR = "targets"

_CRITERION_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "score": {"type": "integer", "minimum": 1, "maximum": 5},
        "pass": {"type": "boolean"},
        "note": {"type": "string"},
    },
    "required": ["score", "pass", "note"],
    "additionalProperties": False,
}

DRAFTCHECK_SCHEMA: dict = {
    "type": "object",
    "properties": {
        **{name: _CRITERION_SCHEMA for name in CRITERIA},
        "pass": {"type": "boolean"},
        "notes": {"type": "string"},
    },
    "required": [*CRITERIA, "pass", "notes"],
    "additionalProperties": False,
}

COMPARE_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "pass": {"type": "boolean"},
        "score": {"type": "integer", "minimum": 1, "maximum": 5},
        "differences": {"type": "array", "items": {"type": "string"}},
        "notes": {"type": "string"},
    },
    "required": ["pass", "score", "differences", "notes"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class DraftCheckOptions:
    note: str | None = None  # the library's try_again note
    copy_model: str | None = None  # the image model that made the enhanced copy, if any
    attempt: int = 0
    teacher_id: str | None = None
    run_id: int | None = None


@dataclass(frozen=True)
class Criterion:
    score: int
    passed: bool
    note: str


@dataclass(frozen=True)
class DraftVerdict:
    passed: bool
    criteria: dict[str, Criterion]
    failed: list[str]
    notes: str
    model: str
    record: dict


@dataclass(frozen=True)
class CompareScores:
    passed: bool
    score: int
    differences: list[str]
    notes: str
    model: str


# --- prompts and images ---------------------------------------------------------------------


def _prompt_body(name: str) -> str:
    """The prompt's text below its `---` line; the header above it is for us, not the model."""
    text = (_PROMPTS / name).read_text(encoding="utf-8")
    return text.split("\n---\n", 1)[1].strip()


def _note_text(note: str) -> str:
    return (
        f'\n\nThe library asked for this portrait to be made again, with this note: "{note}". '
        f'Judge a sixth criterion, "{NOTE_CRITERION}": does image 2 address the note? Add it to '
        f'your JSON in the same shape as the others: "{NOTE_CRITERION}": '
        '{"score": 1-5, "pass": true|false, "note": "short"}.'
    )


def _page_rgb(ctx: Any) -> np.ndarray:
    return np.asarray(ctx.settings.value("check_page_rgb"), np.float64)


def _on_page(rgba: np.ndarray, page: np.ndarray) -> np.ndarray:
    """An RGBA picture laid over the page colour (alpha compositing), opaque uint8 RGB."""
    a = rgba[..., 3:4].astype(np.float64) / 255.0
    out = rgba[..., :3].astype(np.float64) * a + page * (1.0 - a)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def _max_px(ctx: Any) -> int:
    return int(ctx.settings.value("max_model_image_px"))


def _page_png(ctx: Any, rgba: np.ndarray) -> bytes:
    rgb = _on_page(np.asarray(rgba, np.uint8), _page_rgb(ctx))
    return model_image(Picture(rgb=rgb), _max_px(ctx))


def _target_rgba(data: bytes) -> np.ndarray:
    pic = decode_image(data)
    alpha = pic.alpha if pic.alpha is not None else np.full(pic.rgb.shape[:2], 255, np.uint8)
    return np.dstack([pic.rgb, alpha])


def _examples(ctx: Any) -> list[bytes]:
    folder = files(_TARGETS_PACKAGE) / _TARGETS_DIR
    found = folder.iterdir() if folder.is_dir() else []
    pngs = sorted((t for t in found if t.name.endswith(".png")), key=lambda t: t.name)
    if len(pngs) != 3:
        raise FileNotFoundError(
            f"expected the owner's three examples in {_TARGETS_PACKAGE}/{_TARGETS_DIR}"
        )
    return [_page_png(ctx, _target_rgba(t.read_bytes())) for t in pngs]


def _original_png(ctx: Any, original: bytes) -> bytes:
    """Any picture F-39 reads, sent as an 8-bit PNG within PIP-22's limits; its alpha goes
    with it, for model_image to lay over white (Neon R2-9)."""
    pic = decode_image(bytes(original), ctx.settings.value("max_decode_megapixels"))
    return model_image(pic, _max_px(ctx))


# --- the family rule ------------------------------------------------------------------------


def _family_and_model(ctx: Any, copy_model: str | None) -> tuple[str | None, str | None]:
    """(image_family, model) for the request: the alternate when the copy's image model is of
    the check model's family (PIP-09), else the step's own model (None)."""
    if copy_model is None:
        return None, None
    s = ctx.settings
    families = s.value("models.families")
    if copy_model not in families:
        raise ValueError(f"unknown copy model {copy_model} (not in models.families)")
    family = families[copy_model]
    block = s.value("models.steps")[STEP]
    check = (
        block.get("cloud_model") if block.get("route") == "cloud" else s.value("models.local.model")
    )
    if families.get(check) == family:
        return family, block["alternate"]
    return family, None


def _family_switch(ctx: Any, copy_model: str | None) -> tuple[str | None, str | None, str | None]:
    """(image_family, model, route): the alternate is a local model, so a switch to it is also
    routed locally, even when the step is routed to the cloud (Neon 4.4)."""
    family, model = _family_and_model(ctx, copy_model)
    return family, model, None if model is None else "local"


# --- the draft check ------------------------------------------------------------------------


def _criterion(answer: dict) -> Criterion:
    """A criterion passes only when it says pass AND scores 4 or more (Neon 4.7.3)."""
    score = int(answer["score"])
    return Criterion(score, answer["pass"] is True and score >= PASS_SCORE, str(answer["note"]))


def draft_check(
    ctx: Any, draft: np.ndarray, original: bytes, opts: DraftCheckOptions
) -> DraftVerdict:
    """Judge `draft` (white-1000, RGBA) on the five criteria (plus the note's) against
    `original`; the draft passes only when every criterion passes."""
    names = list(CRITERIA)
    schema = DRAFTCHECK_SCHEMA
    text = _prompt_body(DRAFTCHECK_PROMPT)
    if opts.note:
        names.append(NOTE_CRITERION)
        schema = copy.deepcopy(DRAFTCHECK_SCHEMA)
        schema["properties"][NOTE_CRITERION] = copy.deepcopy(_CRITERION_SCHEMA)
        schema["required"] = [*CRITERIA, NOTE_CRITERION, "pass", "notes"]
        text += _note_text(opts.note)
    family, model, route = _family_switch(ctx, opts.copy_model)

    images = [_original_png(ctx, original), _page_png(ctx, draft), *_examples(ctx)]
    answer = ctx.models.call_json(
        ModelRequest(
            step=STEP,
            prompt_name=DRAFTCHECK_PROMPT,
            prompt_version=DRAFTCHECK_VERSION,
            text=text,
            schema=schema,
            images=images,
            teacher_id=opts.teacher_id,
            run_id=opts.run_id,
            attempt=opts.attempt,
            note=opts.note or None,
            image_family=family,
            model=model,
            route=route,
        )
    )
    parsed = answer.parsed
    criteria = {name: _criterion(parsed[name]) for name in names}
    failed = [name for name in names if not criteria[name].passed]
    passed = not failed  # from the criteria alone; the answer's own "pass" isn't trusted (ruled)
    notes = str(parsed["notes"])
    record = {
        "pass": passed,
        "criteria": {
            name: {"score": c.score, "pass": c.passed, "note": c.note}
            for name, c in criteria.items()
        },
        "notes": notes,
        "model": answer.model,
        "prompt": DRAFTCHECK_PROMPT,
        "prompt_version": DRAFTCHECK_VERSION,
    }
    return DraftVerdict(passed, criteria, failed, notes, answer.model, record)


# --- compare with target --------------------------------------------------------------------


def compare_with_target(
    ctx: Any,
    draft: np.ndarray,
    target: np.ndarray,
    *,
    copy_model: str | None = None,
    run_id: int | None = None,
    budget: str = "regular",
) -> CompareScores:
    """Score the tool's portrait against the owner's hand-made one (TRI-08's measure). The
    family rule applies as in the draft check; a trial's or side-by-side's compare names its
    budget (F-62)."""
    family, model, route = _family_switch(ctx, copy_model)
    answer = ctx.models.call_json(
        ModelRequest(
            step=STEP,
            prompt_name=COMPARE_PROMPT,
            prompt_version=COMPARE_VERSION,
            text=_prompt_body(COMPARE_PROMPT),
            schema=COMPARE_SCHEMA,
            images=[_page_png(ctx, target), _page_png(ctx, draft)],
            run_id=run_id,
            budget=budget,
            image_family=family,
            model=model,
            route=route,
        )
    )
    p = answer.parsed
    score = int(p["score"])
    return CompareScores(
        passed=p["pass"] is True and score >= PASS_SCORE,  # as compare.md says (Neon R2-15)
        score=score,
        differences=[str(d) for d in p["differences"]],
        notes=str(p["notes"]),
        model=answer.model,
    )
