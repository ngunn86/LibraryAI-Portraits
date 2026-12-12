"""The pre-check (PIP-02): can this original be used? The local model's verdict, checked by code."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from portraits.imaging.descreen import detect_screen
from portraits.imaging.io import decode_image, grey, model_image
from portraits.models.client import ModelRequest

PROMPT_NAME = "precheck.md"
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / PROMPT_NAME

_FRACTION = {"type": "number", "minimum": 0, "maximum": 1}
_TEXT_OR_NULL = {"type": ["string", "null"]}

# The JSON schema of precheck.md v2's answer, every field required.
PRECHECK_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "one_person": {"type": "boolean"},
        "face_fully_visible": {"type": "boolean"},
        "face_box": {"type": "array", "items": _FRACTION, "minItems": 4, "maxItems": 4},
        "caption_text": _TEXT_OR_NULL,
        "caption_names": _TEXT_OR_NULL,
        "damage": {"type": "string", "enum": ["none", "light", "heavy"]},
        "medium": {
            "type": "string",
            "enum": ["photograph", "engraving", "drawing", "painting", "other"],
        },
        "printed_dot_pattern": {"type": "boolean"},
        "estimated_age": {"type": ["integer", "null"], "minimum": 0},
        "age_range": {
            "anyOf": [
                {
                    "type": "array",
                    "items": {"type": "integer", "minimum": 0},
                    "minItems": 2,
                    "maxItems": 2,
                },
                {"type": "null"},
            ]
        },
        "verdict": {"type": "string", "enum": ["pass", "fail"]},
        "reasons": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "one_person",
        "face_fully_visible",
        "face_box",
        "caption_text",
        "caption_names",
        "damage",
        "medium",
        "printed_dot_pattern",
        "estimated_age",
        "age_range",
        "verdict",
        "reasons",
    ],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class PrecheckVerdict:
    """The pre-check's outcome: the model's answer as parsed, with code's own findings."""

    verdict: str
    reasons: list[str]
    face_box_fraction: list[float]
    face_box_px: list[float] | None
    size_check_pending: bool
    one_person: bool
    face_fully_visible: bool
    damage: str
    medium: str
    estimated_age: int | None
    age_range: list[int] | None
    caption_text: str | None
    caption_names: str | None
    printed_screen: bool
    model_printed_dot_pattern: bool
    answer: dict = field(repr=False)

    @property
    def passed(self) -> bool:
        return self.verdict == "pass"

    def as_dict(self) -> dict[str, Any]:
        """Every field but `answer`, JSON-serialisable (the candidate's `precheck` column)."""
        return {
            "verdict": self.verdict,
            "passed": self.passed,
            "reasons": list(self.reasons),
            "face_box_fraction": list(self.face_box_fraction),
            "face_box_px": None if self.face_box_px is None else list(self.face_box_px),
            "size_check_pending": self.size_check_pending,
            "one_person": self.one_person,
            "face_fully_visible": self.face_fully_visible,
            "damage": self.damage,
            "medium": self.medium,
            "estimated_age": self.estimated_age,
            "age_range": None if self.age_range is None else list(self.age_range),
            "caption_text": self.caption_text,
            "caption_names": self.caption_names,
            "printed_screen": self.printed_screen,
            "model_printed_dot_pattern": self.model_printed_dot_pattern,
        }


def _prompt() -> tuple[str, str]:
    """(version, text sent): the version from the header line, the text below the `---` line."""
    raw = PROMPT_PATH.read_text(encoding="utf-8")
    m = re.match(r"# precheck v(\d+)", raw)
    if m is None:
        raise ValueError(f"{PROMPT_PATH.name} has no '# precheck v<n>' header")
    return m.group(1), raw.split("\n---\n", 1)[1].strip()


# Titles dropped from the front of a name before comparing (Neon 4.7.2)
_HONORIFICS = frozenset({"rev", "dr", "mr", "mrs", "ms", "prof", "brother", "sister"})
_YEAR = re.compile(r"\d{4}")


def _normal_name(name: str) -> str:
    """A name for comparing: accents, case and punctuation ignored, leading titles and trailing
    years (a range too) removed."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    words = re.sub(r"[^\w\s]", " ", plain).casefold().split()
    while words and words[0] in _HONORIFICS:
        words.pop(0)
    while words and _YEAR.fullmatch(words[-1]):
        words.pop()
    return " ".join(words)


def _teacher_names(db: Any, teacher_id: str) -> set[str]:
    row = db.execute("SELECT name, aliases FROM teachers WHERE teacher_id = ?", (teacher_id,))
    found = row.fetchone()
    if found is None:
        return set()
    names = [found[0], *json.loads(found[1] or "[]")]
    return {_normal_name(n) for n in names if n}


def precheck(ctx: Any, candidate: Any) -> PrecheckVerdict:
    """Ask the step's model about the candidate's preview, then make code's checks."""
    picture = decode_image(candidate.preview, ctx.settings.value("max_decode_megapixels"))
    version, text = _prompt()
    request = ModelRequest(
        step="precheck",
        prompt_name=PROMPT_NAME,
        prompt_version=version,
        text=text,
        schema=PRECHECK_SCHEMA,
        images=[model_image(picture, int(ctx.settings.value("max_model_image_px")))],
        teacher_id=candidate.teacher_id,
        run_id=getattr(candidate, "run_id", None),
    )
    answer = ctx.models.call_json(request).parsed

    model_pass = answer["verdict"] == "pass"
    found: list[str] = []  # code's own reasons
    # PIP-02's confirmations, checked by code even when the model said pass (ruled 2026-12-10)
    if not answer["one_person"]:
        found.append("not exactly one person")
    if not answer["face_fully_visible"]:
        found.append("the face is not fully visible")
    if answer["damage"] == "heavy":
        found.append("heavy damage")

    box = [float(x) for x in answer["face_box"]]
    if not (box[2] > box[0] and box[3] > box[1]):  # Neon 4.7.1, with or without the size
        found.append(f"the face box {box} is inverted or has no area")
    width, height = candidate.width, candidate.height
    pending = width is None or height is None
    box_px = None
    if not pending:
        box_px = [box[0] * width, box[1] * height, box[2] * width, box[3] * height]
        face_w = box_px[2] - box_px[0]
        min_face = ctx.settings.recipe["min_face_px"]
        if face_w < min_face:
            found.append(
                f"the face is {face_w:.0f} px wide in the original, under min_face_px ({min_face})"
            )

    names = answer["caption_names"]
    if names is not None and not names.strip():
        names = None  # an empty caption name is no name (Neon 4.7.2)
    if names is not None and _normal_name(names) not in _teacher_names(
        ctx.db, candidate.teacher_id
    ):
        found.append(f"the caption names someone else: {names}")

    if answer["medium"] not in ctx.settings.value("allowed_media"):
        found.append(f"the medium {answer['medium']} is not in allowed_media")

    # a printed screen fails nothing: code's finding is recorded, the model's beside it
    screen = bool(detect_screen(grey(picture.rgb), ctx.settings.recipe))
    verdict = "pass" if model_pass and not found else "fail"
    reasons = [] if verdict == "pass" else [str(r) for r in answer["reasons"]] + found
    age_range = answer["age_range"]
    return PrecheckVerdict(
        verdict=verdict,
        reasons=reasons,
        face_box_fraction=box,
        face_box_px=box_px,
        size_check_pending=pending,
        one_person=bool(answer["one_person"]),
        face_fully_visible=bool(answer["face_fully_visible"]),
        damage=answer["damage"],
        medium=answer["medium"],
        estimated_age=answer["estimated_age"],
        age_range=None if age_range is None else [int(a) for a in age_range],
        caption_text=answer["caption_text"],
        caption_names=names,
        printed_screen=screen,
        model_printed_dot_pattern=bool(answer["printed_dot_pattern"]),
        answer=answer,
    )
