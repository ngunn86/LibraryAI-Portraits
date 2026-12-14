"""The trial set (TRI-02): survey originals by case and the owner's three examples."""

from __future__ import annotations

import importlib.resources
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

CASES = ("screened", "tiny", "group", "engraving", "damaged", "copies", "sittings", "photograph",
         "example")
PAIR_CASES = {"same": "copies", "different": "sittings"}
CANDIDATE_VERDICTS = ("tier1", "tier2")
DEFAULT_SIZE = 20  # TRI-02: about 20 survey originals


def packaged_examples() -> Path:
    """The package's own copy of design/portraits/ (`portraits.models`: `originals/` and
    `targets/`), so the trial works from a normal install (Neon 5.9)."""
    return Path(str(importlib.resources.files("portraits.models")))


@dataclass(frozen=True)
class Example:
    """One of the owner's three: original and hand-made portrait (test inputs only, D-13)."""

    teacher_id: str
    original: Path
    target: Path


@dataclass(frozen=True)
class TrialItem:
    label: str
    case: str
    teacher_id: str
    source: str | None
    source_id: str | None
    expected: str | None
    is_example: bool
    pair: str | None
    original: Path | None = None
    target: Path | None = None


def load_examples(folder: Path | None = None) -> list[Example]:
    """The owner's examples: `originals/<teacher_id>.*` with `targets/<teacher_id>.png`, by id."""
    folder = packaged_examples() if folder is None else Path(folder)
    out = []
    for target in sorted((folder / "targets").glob("*.png")):
        originals = sorted((folder / "originals").glob(f"{target.stem}.*"))
        if not originals:
            raise FileNotFoundError(f"no original for the example {target.stem} in {folder}")
        out.append(Example(target.stem, originals[0], target))
    if not out:
        raise FileNotFoundError(f"no examples in {folder}")
    return sorted(out, key=lambda e: e.teacher_id)


def _candidates(report: Mapping) -> dict[tuple[str, str], str]:
    """Each candidate file (source, source_id) -> the teacher whose search found it, in order."""
    out: dict[tuple[str, str], str] = {}
    for teacher in report.get("teachers") or []:
        for found in teacher.get("found") or []:
            if found.get("verdict") in CANDIDATE_VERDICTS:
                out.setdefault((found["source"], found["source_id"]), teacher["teacher_id"])
    return out


def _key(entry: Mapping) -> tuple[str, str]:
    return (str(entry.get("source")), str(entry.get("source_id")))


def _coverage_order(candidates: dict[tuple[str, str], str]) -> list[tuple[str, str]]:
    """Every teacher's first file, then every teacher's second, and so on (coverage first)."""
    by_teacher: dict[str, list[tuple[str, str]]] = {}
    for key, teacher_id in candidates.items():
        by_teacher.setdefault(teacher_id, []).append(key)
    out: list[tuple[str, str]] = []
    depth = 0
    while len(out) < len(candidates):
        out += [files[depth] for files in by_teacher.values() if depth < len(files)]
        depth += 1
    return out


def example_items(examples: Sequence[Example]) -> list[TrialItem]:
    return [
        TrialItem(label=f"example-{e.teacher_id}", case="example", teacher_id=e.teacher_id,
                  source=None, source_id=None, expected=None, is_example=True, pair=None,
                  original=e.original, target=e.target)
        for e in examples
    ]


def pick_trial_set(
    survey_report: Mapping, examples: Sequence[Example], *, size: int = DEFAULT_SIZE
) -> list[TrialItem]:
    """The curated items and pairs that are candidates, filled with plain photographs up to
    `size` survey items, then the examples. Only candidates (tier 1 or 2) are ever picked.
    Curated items are always kept, so `size` (`--count`) only limits the fill: a set with
    more curated items than `size` holds all of them."""
    candidates = _candidates(survey_report)
    curation = survey_report.get("curation") or {}
    # (key, case, expected, pair) of each survey item, in order
    picked: list[tuple[tuple[str, str], str, str | None, str | None]] = []
    used: set[tuple[str, str]] = set()

    for entry in curation.get("items") or []:
        key, case = _key(entry), entry.get("case")
        if case not in CASES or case in ("example", *PAIR_CASES.values()):
            raise ValueError(f"the curated item {key} has an unknown case: {case!r}")
        if key in candidates and key not in used:
            used.add(key)
            picked.append((key, case, entry.get("expected"), None))

    for n, entry in enumerate(curation.get("pairs") or [], start=1):
        a, b, expected = _key(entry["a"]), _key(entry["b"]), entry.get("expected")
        if expected not in PAIR_CASES:
            raise ValueError(f"the curated pair {a} + {b} expects {expected!r}, not same/different")
        if a == b or a not in candidates or b not in candidates or {a, b} & used:
            continue
        if candidates[a] != candidates[b]:
            continue
        used |= {a, b}
        picked += [(a, PAIR_CASES[expected], expected, f"pair-{n}"),
                   (b, PAIR_CASES[expected], expected, f"pair-{n}")]

    for key in _coverage_order(candidates):
        if len(picked) >= size:
            break
        if key not in used:
            used.add(key)
            picked.append((key, "photograph", None, None))

    items = [
        TrialItem(label=f"{n:02d}-{candidates[key]}", case=case, teacher_id=candidates[key],
                  source=key[0], source_id=key[1], expected=expected, is_example=False, pair=pair)
        for n, (key, case, expected, pair) in enumerate(picked, start=1)
    ]
    return items + example_items(examples)
