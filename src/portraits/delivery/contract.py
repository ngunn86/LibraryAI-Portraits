"""The delivery contracts in code: checks documents and package folders (OUT-10, AC-02).

The rules mirror `brain/contracts/check_contracts.py`, which stays the authority: the same
schemas (copied byte for byte into `portraits/contracts/`), the same `date-time` and `uri`
checks, and the same cross-field rules, so both give the same verdicts.
"""

from __future__ import annotations

import hashlib
import importlib.resources
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker

KINDS = ("manifest", "answer", "outbox", "error")
ADAPTATIONS = {"white-1000", "white-500", "bw-1000", "bw-500", "enhanced", "mask"}


def _load(name: str) -> dict:
    return json.loads(importlib.resources.files("portraits.contracts").joinpath(name).read_text())


_FORMATS = FormatChecker()


@_FORMATS.checks("date-time", raises=ValueError)
def _date_time(value: object) -> bool:
    # RFC 3339 with a zone, checked without extra packages
    if not isinstance(value, str):
        return True
    if "T" not in value or not (value.endswith("Z") or value[-6:-5] in ("+", "-")):
        raise ValueError("needs a date, a time and a zone")
    datetime.fromisoformat(value.replace("Z", "+00:00"))
    return True


@_FORMATS.checks("uri", raises=ValueError)
def _uri(value: object) -> bool:
    if not isinstance(value, str):
        return True
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.netloc or " " in value:
        raise ValueError("needs an http(s) address")
    return True


def _validator(schema: dict, pointer: str | None = None) -> Draft202012Validator:
    """One compiled validator; with a pointer, the schema narrowed to one of its $defs."""
    if pointer:
        schema = dict(schema, **{"$ref": pointer})
        for key in ("type", "required", "additionalProperties", "properties", "title",
                    "description"):
            schema.pop(key, None)
    return Draft202012Validator(schema, format_checker=_FORMATS)


# Compiled once, when the module is imported.
_PACKAGE_SCHEMA = _load("portraits-package.schema.json")
_OUTBOX_SCHEMA = _load("portraits-outbox.schema.json")
_VALIDATORS = {
    "manifest": _validator(_PACKAGE_SCHEMA),
    "answer": _validator(_PACKAGE_SCHEMA, "#/$defs/answer"),
    "outbox": _validator(_OUTBOX_SCHEMA),
    "error": _validator(_OUTBOX_SCHEMA, "#/$defs/error"),
}


# ---- cross-field rules (a JSON Schema can't say these) -------------------------------------------


def _same_teacher(teacher_id: str, portrait_id: str | None) -> bool:
    if portrait_id is None:
        return True
    rest = portrait_id[len(teacher_id) + 1:]
    return portrait_id.startswith(teacher_id + "-") and rest.isdigit()


def _package_version(portrait_id: str, package: str) -> int | None:
    """N from <portrait_id>-v<N>, or None when the package isn't one of this portrait's."""
    head = portrait_id + "-v"
    rest = package[len(head):] if package.startswith(head) else ""
    return int(rest) if rest.isdigit() and not rest.startswith("0") else None


def _cross_manifest(m: dict) -> list[str]:
    out = []
    p, t, files = m["portrait"], m["teacher"]["teacher_id"], m["files"]
    roles = [f["role"] for f in files]
    names = [f["name"] for f in files]
    if len(set(roles)) != len(roles):
        out.append("files: a role appears twice")
    if len(set(names)) != len(names):
        out.append("files: a file name appears twice")
    if not _same_teacher(t, p["portrait_id"]):
        out.append("portrait/portrait_id: not <teacher_id>-<n>")
    for field in ("replaces", "replaces_waiting"):
        if p[field] is not None and (
            not _same_teacher(t, p[field]) or p[field] == p["portrait_id"]
        ):
            out.append(f"portrait/{field}: must name another portrait of the same teacher")
    version = _package_version(p["portrait_id"], m["package"])
    if version is None:
        out.append("package: not <portrait_id>-v<N>")
    elif version == 1 and m["supersedes"] is not None:
        out.append("supersedes: a first package (v1) supersedes nothing")
    elif version > 1 and m["supersedes"] != f"{p['portrait_id']}-v{version - 1}":
        out.append(
            "supersedes: a re-issue (v2 on) supersedes the same portrait's previous version, "
            "<portrait_id>-v<N-1>"
        )
    credit = m["source"]["credit"]
    for f in files:
        if f["role"] in ("original", "original-view") and (
            f["credit"] != credit or f["licence"] != m["source"]["licence"]
        ):
            out.append(
                f"{f['name']}: the original's files carry the source's own licence and credit "
                "(SRC-11)"
            )
        if f["role"] in ADAPTATIONS and not f["credit"].endswith("adapted from: " + credit):
            out.append(
                f"{f['name']}: an adaptation's credit ends 'adapted from: <the original's "
                "credit>' (SRC-11)"
            )
    if ("enhanced" in roles) != (p["made_with"]["enhance_route"] != "none"):
        out.append("files: enhanced.png is present exactly when enhance_route is not none")
    if p["enhanced_used"] and "enhanced" not in roles:
        out.append("portrait/enhanced_used: set without enhanced.png")
    return out


def _cross_answer(a: dict) -> list[str]:
    return [
        f"{field}: not a portrait of {a['teacher_id']}"
        for field in ("portrait_id", "result_portrait_id")
        if not _same_teacher(a["teacher_id"], a[field])
    ]


def _cross_outbox(page: dict) -> list[str]:
    out = []
    items = page["items"]
    ids = [i["id"] for i in items]
    if len(set(ids)) != len(ids):
        out.append("items: an item id appears twice")
    cursors = [i["cursor"] for i in items]
    if cursors != sorted(cursors) or len(set(cursors)) != len(cursors):
        out.append("items: not oldest first by cursor")
    if items and page["next_cursor"] != cursors[-1]:
        out.append("next_cursor: not the last item's cursor")
    for i in items:
        if not _same_teacher(i["teacher_id"], i["portrait_id"]):
            out.append(f"items/{i['id']}/portrait_id: not a portrait of {i['teacher_id']}")
        if "package" in i and (
            i["portrait_id"] is None or _package_version(i["portrait_id"], i["package"]) is None
        ):
            out.append(f"items/{i['id']}/package: not one of this portrait's")
    return out


_CROSS = {
    "manifest": _cross_manifest,
    "answer": _cross_answer,
    "outbox": _cross_outbox,
    "error": lambda _doc: [],
}


def check_against_contract(kind: str, doc: Any) -> list[str]:
    """Problems with `doc` as a document of `kind`; an empty list means it's valid.

    The cross-field rules run only once the schema passes, since they rely on its shape.
    """
    if kind not in _VALIDATORS:
        raise ValueError(f"unknown contract kind {kind!r}; expected one of {', '.join(KINDS)}")
    errors = [
        f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message[:160]}"
        for e in _VALIDATORS[kind].iter_errors(doc)
    ]
    return errors or _CROSS[kind](doc)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_package_folder(path: str | Path) -> list[str]:
    """Problems with a package folder `<teacher_id>/<package>/`; an empty list means it's good."""
    # resolved, so a relative path ("." or "<package>") still has its real folder names
    folder = Path(path).resolve()
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        return [f"manifest.json: missing from {folder}"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"manifest.json: not valid JSON ({exc})"]
    problems = [f"manifest.json: {p}" for p in check_against_contract("manifest", manifest)]
    if problems:
        return problems

    if folder.name != manifest["package"]:
        problems.append(
            f"package: the folder is named {folder.name!r}, not {manifest['package']!r}"
        )
    teacher_id = manifest["teacher"]["teacher_id"]
    if folder.parent.name != teacher_id:
        problems.append(
            f"teacher: the parent folder is {folder.parent.name!r}, not the teacher's id "
            f"{teacher_id!r}"
        )
    listed = set()
    for entry in manifest["files"]:
        name = entry["name"]
        listed.add(name)
        file = folder / name
        if not file.is_file():
            problems.append(f"{name}: listed in manifest.json but missing")
            continue
        size = file.stat().st_size
        if size != entry["bytes"]:
            problems.append(f"{name}: {size} bytes, but manifest.json lists {entry['bytes']}")
        if _sha256(file) != entry["sha256"]:
            problems.append(f"{name}: SHA-256 differs from the one manifest.json lists")
    for other in sorted(folder.iterdir()):
        if other.name != "manifest.json" and other.name not in listed:
            problems.append(f"{other.name}: not listed in manifest.json")
    return problems
