"""Helpers for batch B4a's regression tests (Gemini Neon 4.3 and 4.5).

- `f17()`: F-17's merged helpers (`tests/fixtures/f17/f17_helpers.py`), read-only.
- `f06()`: F-06's merged helpers (`tests/fixtures/f06/f06_helpers.py`), read-only.
- `REFUSED_KEYWORDS` and `refused_in(schema)`: the JSON Schema keywords Anthropic's strict
  structured outputs refuse with HTTP 400 (numeric bounds, string-length bounds, `maxItems`, and
  `minItems` above 1; Anthropic's docs, checked in the triage, 2026-12-10), and every place one
  of them appears in a schema.
- `strict_anthropic(answer)`: a hand-made stand-in for OpenRouter in front of an Anthropic model
  with a strict schema (the shape Neon 4.5 describes, beside F-17's lenient
  `openrouter_answer.json`): a request whose `response_format` schema carries a refused keyword
  gets HTTP 400, as F-06's `post_json` raises it (`HttpStatusError`); any other request gets
  `answer(url, body, headers)`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1]

REFUSED_KEYWORDS = (
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minLength",
    "maxLength",
    "maxItems",
)


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def f17():
    return _load("f17_helpers", FIXTURES / "f17" / "f17_helpers.py")


def f06():
    return _load("f06_helpers", FIXTURES / "f06" / "f06_helpers.py")


def refused_in(schema, where: str = "$") -> list[str]:
    """Every `path.keyword` in `schema` that Anthropic's strict schemas refuse."""
    found: list[str] = []
    if isinstance(schema, dict):
        for key, value in schema.items():
            if key in REFUSED_KEYWORDS:
                found.append(f"{where}.{key}")
            elif key == "minItems" and isinstance(value, int) and value > 1:
                found.append(f"{where}.minItems={value}")
            if key == "properties" and isinstance(value, dict):
                # property names are names, not keywords: look only inside their schemas
                for name, sub in value.items():
                    found += refused_in(sub, f"{where}.properties.{name}")
            else:
                found += refused_in(value, f"{where}.{key}")
    elif isinstance(schema, list):
        for i, item in enumerate(schema):
            found += refused_in(item, f"{where}[{i}]")
    return found


def wire_schema(body: dict) -> dict:
    return body["response_format"]["json_schema"]["schema"]


def strict_anthropic(answer):
    """A `respond(url, body, headers)` for F-17's `RecordingHttp` that refuses, with HTTP 400, a
    strict schema carrying a keyword Anthropic doesn't support."""
    from portraits.net.client import HttpStatusError

    def respond(url, body, headers):
        fmt = body.get("response_format")
        if fmt is not None and refused_in(wire_schema(body)):
            raise HttpStatusError(url, 400)
        return answer(url, body, headers)

    return respond
