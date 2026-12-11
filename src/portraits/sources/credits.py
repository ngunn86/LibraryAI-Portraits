"""Credit lines for an original and for every file adapted from it (SRC-11, D-48)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

DEFAULT_HOLDERS = {
    "loc": "Library of Congress, Prints & Photographs Division",
    "commons": "Wikimedia Commons",
    "wellcome": "Wellcome Collection",
}

_ADAPTED_BY = {
    "white-1000": "Portrait by New Thought Nexus",
    "white-500": "Portrait by New Thought Nexus",
    "bw-1000": "Portrait by New Thought Nexus",
    "bw-500": "Portrait by New Thought Nexus",
    "enhanced": "AI-assisted restoration by New Thought Nexus",
    "mask": "Cut-out mask by New Thought Nexus",
}
_AS_GIVEN = ("original", "original-view")


def _text(record: Mapping[str, Any], key: str) -> str:
    value = record.get(key)
    return value.strip() if isinstance(value, str) else ""


def _sentence(text: str) -> str:
    return text if text.endswith((".", "!", "?")) else text + "."


def original_credit(record: Mapping[str, Any]) -> str:
    """"<title>, <date>. <creator>. <holder>. <licence>.", with the links CC BY and BY-SA need."""
    name = _text(record, "title") or _text(record, "teacher_name")
    if not name:
        raise ValueError("a credit line needs the original's title or the teacher's name")
    licence = _text(record, "licence")
    if not licence:
        raise ValueError("a credit line needs the original's licence")
    date = _text(record, "date")
    holder = _text(record, "holder") or DEFAULT_HOLDERS.get(_text(record, "source"), "")

    parts = [
        _sentence(f"{name}, {date}" if date else name),
        _sentence(_text(record, "creator") or "Photographer unknown"),
    ]
    if holder:
        parts.append(_sentence(holder))
    parts.append(_sentence(licence))

    if record.get("licence_kind") in ("cc_by", "cc_by_sa"):
        item_url, licence_url = _text(record, "item_url"), _text(record, "licence_url")
        if not (item_url and licence_url):
            # Neon 2.4: an attribution without its links isn't one; the caller leaves the credit
            # None, and the rights log refuses the original.
            raise ValueError("a CC BY / CC BY-SA credit needs both item_url and licence_url")
        parts += [f"Source: {item_url}", f"Licence: {licence_url}"]
    return " ".join(parts)


def adaptation_credit(record: Mapping[str, Any], file_kind: str) -> str:
    """The credit of one file of a portrait, by its role in the package contract."""
    credit = _text(record, "credit") or original_credit(record)
    if file_kind in _AS_GIVEN:
        return credit
    if file_kind in _ADAPTED_BY:
        return f"{_ADAPTED_BY[file_kind]}, adapted from: {credit}"
    raise ValueError(f"unknown file kind: {file_kind!r}")
