"""The kind of a library `try_again` note, judged by the local check model (IN-06, PIP-24)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from importlib.resources import files
from typing import Any

from portraits.models.client import ModelRequest

__all__ = ["NOTE_KIND_SCHEMA", "NoteKind", "NoteKindName", "classify_note"]

STEP = "note_kind"
PROMPT_NAME = "note_kind.md"
PROMPT_VERSION = "2"


class NoteKindName(StrEnum):
    RESTORATION = "restoration"
    CROP = "crop"
    OUTLINE = "outline"
    OTHER = "other"


NOTE_KIND_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": [k.value for k in NoteKindName]},
        "summary": {"type": "string"},
    },
    "required": ["kind", "summary"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class NoteKind:
    kind: NoteKindName
    summary: str


@cache
def _prompt_body() -> str:
    """The prompt's text below its `---` line (the header above it is not sent)."""
    text = (files("portraits.models") / "prompts" / PROMPT_NAME).read_text(encoding="utf-8")
    lines = text.splitlines()
    cut = lines.index("---")
    return "\n".join(lines[cut + 1 :]).strip() + "\n"


def classify_note(
    ctx: Any, note: str | None, *, run_id: int | None = None, teacher_id: str | None = None
) -> NoteKind:
    """What a `try_again` note asks for. An empty note is a plain try again: `restoration`,
    with no model call. `run_id` and `teacher_id` go into the request, for the time budget and
    caps (F-62). Model errors are not caught here."""
    note = (note or "").strip()
    if not note:
        return NoteKind(NoteKindName.RESTORATION, "try again")
    request = ModelRequest(
        step=STEP,
        prompt_name=PROMPT_NAME,
        prompt_version=PROMPT_VERSION,
        text=f"{note}\n\n{_prompt_body()}",
        schema=NOTE_KIND_SCHEMA,
        note=note,  # so the step cache keys on the note
        teacher_id=teacher_id,
        run_id=run_id,
    )
    parsed = ctx.models.call_json(request).parsed
    return NoteKind(NoteKindName(parsed["kind"]), str(parsed["summary"]))
