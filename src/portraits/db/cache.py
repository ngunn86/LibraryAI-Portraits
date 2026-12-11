"""The step cache: costly steps' results, keyed so a resumed run never pays twice (RUN-03)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Sequence
from typing import Any

from portraits.db.store import utc_iso

_SHA256 = re.compile(r"[0-9a-f]{64}")


def _image_sha(image: bytes | bytearray | memoryview | str) -> str:
    if isinstance(image, (bytes, bytearray, memoryview)):
        return hashlib.sha256(image).hexdigest()
    if isinstance(image, str) and _SHA256.fullmatch(image.lower()):
        return image.lower()
    raise ValueError("each image must be its bytes or its SHA-256 (64 hex characters)")


def cache_key(
    images: Sequence[bytes | str],
    step: str,
    model: str | None,
    prompt_version: str | int | None,
    note: str | None,
    attempt: int,
    *,
    route: str | None = None,
) -> str:
    """The key of a step's result: the images (in order), step, route, model, prompt version,
    note and attempt. Never the recipe version or any other setting."""
    parts = {
        "images": [_image_sha(i) for i in images],
        "step": step,
        "route": route,
        "model": model,
        "prompt_version": prompt_version,
        "note": note or None,  # an empty note is no note
        "attempt": int(attempt),
    }
    text = json.dumps(parts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def get_cached(conn: sqlite3.Connection, key: str) -> Any | None:
    """The stored value, or None on a miss."""
    row = conn.execute("SELECT value FROM step_cache WHERE key = ?", (key,)).fetchone()
    return None if row is None else json.loads(row[0])


def put_cached(conn: sqlite3.Connection, key: str, value: Any) -> None:
    """Store a JSON-serialisable value under `key` (a later put replaces it).

    None is refused: it would read back as a miss.
    """
    if value is None:
        raise ValueError("the step cache can't store None (it reads back as a miss)")
    conn.execute(
        "INSERT OR REPLACE INTO step_cache (key, value, created) VALUES (?, ?, ?)",
        (key, json.dumps(value, sort_keys=True), utc_iso()),
    )
    conn.commit()
