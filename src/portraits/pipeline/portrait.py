"""Publishing a portrait locally: its files in the archive store, its record and history (F-24)."""

from __future__ import annotations

import functools
import hashlib
import importlib.resources
import io
import json
import sqlite3
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image

from portraits.config import RECIPE_VERSION, SETTINGS, recipe_hash
from portraits.db.store import utc_iso
from portraits.delivery.contract import check_against_contract
from portraits.files import portrait_path, record_path
from portraits.imaging.io import FORMATS as DECODER_FORMATS
from portraits.imaging.io import encode_png, viewing_copy
from portraits.sources.commons import title_from_file_name
from portraits.sources.credits import adaptation_credit
from portraits.sources.licences import LicenceVerdict, adaptation_licence

VERSIONS = {"white-1000": 1000, "white-500": 500, "bw-1000": 1000, "bw-500": 500}
ROLES = ("original", "original-view", "white-1000", "white-500", "bw-1000", "bw-500",
         "enhanced", "mask")
AS_GIVEN = ("original", "original-view")
NOTES_MAX = 2000  # the contract's limit on the check's notes
ROUTES = ("local_chain", "edit_fallback", "cloud_edit", "none")
SOURCE_FIELDS = (
    "source", "source_id", "item_url", "file_url", "title", "creator", "date", "licence",
    "licence_kind", "licence_url", "licence_tier", "credit", "matched_by", "matched_to",
    "match_evidence", "medium",
)
# the decoded format of an original -> (the contract's format word, the file's extension)
ORIGINAL_FORMATS = {
    "JPEG": ("jpeg", "jpg"), "PNG": ("png", "png"), "TIFF": ("tiff", "tif"),
    "GIF": ("gif", "gif"), "WEBP": ("webp", "webp"),
    "MPO": ("jpeg", "jpg"),  # a camera JPEG with extra frames: Pillow names it MPO
}
EXIF_ORIENTATION = 0x0112
TURNED = (5, 6, 7, 8)  # EXIF orientations that turn the picture a quarter: width and height swap


@dataclass(frozen=True, kw_only=True)
class Draft:
    """A passed draft, as F-23's `make_draft` hands it over; the original's record is read from
    its candidate row, never passed in.

    Expected arrays:
    - `images`: the four versions, each RGBA uint8 (1000 or 500 px square), as F-41 makes them;
    - `mask`: H x W at the original's size, float 0..1 (the matte) or uint8 0..255;
    - `enhanced`: H x W x 3, float 0..1 (the local chain's `EnhancedCopy.rgb`) or uint8, or None
      when no copy could be made.
    """

    teacher_id: str
    candidate_id: str
    original: bytes
    images: Mapping[str, np.ndarray]
    mask: np.ndarray
    enhanced: np.ndarray | None
    enhanced_used: bool
    enhance_route: str
    enhance_reason: str | None
    models: dict[str, str]
    cost_usd: float
    check_notes: str
    attempt: int
    approx_date: dict
    best_known: dict
    replaces: str | None = None
    replaces_waiting: str | None = None
    request_id: str | None = None


@dataclass(frozen=True)
class PortraitRecord:
    """What `publish_portrait` gives back: the portrait now `waiting`, and its record."""

    portrait_id: str
    teacher_id: str
    status: str
    record: dict


class RecordRefused(Exception):
    """A record lacking a licence or credit, or failing the contract (OUT-04): not published."""

    def __init__(self, field: str, portrait_id: str, problem: str) -> None:
        super().__init__(f"portrait {portrait_id} not published: {field}: {problem}")
        self.field = field
        self.portrait_id = portrait_id
        self.problem = problem


# --- ids --------------------------------------------------------------------------------------


def next_portrait_id(db: sqlite3.Connection, teacher_id: str) -> str:
    """`<teacher_id>-<n>`, n one more than the highest of any of the teacher's portraits rows."""
    head = teacher_id + "-"
    numbers = [0]
    for (pid,) in db.execute(
        "SELECT portrait_id FROM portraits WHERE teacher_id = ?", (teacher_id,)
    ):
        rest = pid[len(head):] if pid.startswith(head) else ""
        if rest.isdigit():
            numbers.append(int(rest))
    return f"{head}{max(numbers) + 1}"


def _reserve(ctx: Any, draft: Draft, photograph_id: str | None) -> str:
    """Commit a `making` row, so the id is taken before any file is written (ruled for F-24)."""
    with ctx.db:
        pid = next_portrait_id(ctx.db, draft.teacher_id)
        now = utc_iso(ctx.clock.now())
        ctx.db.execute(
            "INSERT INTO portraits (portrait_id, teacher_id, photograph_id, candidate_id, "
            "status, attempt, created, updated) VALUES (?, ?, ?, ?, 'making', ?, ?, ?)",
            (pid, draft.teacher_id, photograph_id, draft.candidate_id, draft.attempt, now, now),
        )
    return pid


# --- the files --------------------------------------------------------------------------------


def _check_draft(draft: Draft) -> tuple[str, str]:
    """Plain mistakes in a draft (the caller's bugs, not a bad record) raise ValueError.
    Returns the original's format word and extension."""
    pil_format, width, height = _upright(draft.original)
    if pil_format not in ORIGINAL_FORMATS:
        raise ValueError(f"the original's format isn't one the contract allows: {pil_format}")
    fmt, ext = ORIGINAL_FORMATS[pil_format]
    if set(draft.images) != set(VERSIONS):
        raise ValueError(f"a draft needs the images {sorted(VERSIONS)}, got {sorted(draft.images)}")
    for name, side in VERSIONS.items():
        if np.shape(draft.images[name]) != (side, side, 4):
            raise ValueError(f"{name} must be {side} x {side} RGBA: {np.shape(draft.images[name])}")
    if np.shape(draft.mask) != (height, width):
        raise ValueError(f"the mask must be the original's size {(height, width)}: "
                         f"{np.shape(draft.mask)}")
    if draft.enhance_route not in ROUTES:
        raise ValueError(f"unknown enhance route: {draft.enhance_route!r}")
    if (draft.enhanced is None) != (draft.enhance_route == "none"):
        raise ValueError("enhance_route is 'none' exactly when no enhanced copy was made")
    if draft.enhanced is None and not draft.enhance_reason:
        raise ValueError("a draft without an enhanced copy needs the reason")
    if draft.enhanced_used and draft.enhanced is None:
        raise ValueError("enhanced_used is set without an enhanced copy")
    if draft.enhanced is not None and np.ndim(draft.enhanced) != 3:
        raise ValueError(f"the enhanced copy must be H x W x 3: {np.shape(draft.enhanced)}")
    if draft.attempt < 1:
        raise ValueError(f"attempts count from 1: {draft.attempt}")
    return fmt, ext


def _to_uint8(array: np.ndarray) -> np.ndarray:
    """uint8 as it is; a float array (0..1, as the local chain's copy and the matte are) scaled
    by 255, rounded and clipped."""
    a = np.asarray(array)
    if a.dtype == np.uint8:
        return a
    if not np.issubdtype(a.dtype, np.floating):
        raise ValueError(f"an image must be uint8 or float 0..1, got {a.dtype}")
    return np.round(np.clip(a.astype(np.float64), 0, 1) * 255).astype(np.uint8)


def _png(array: np.ndarray, mode: str) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(_to_uint8(array)), mode).save(buf, "PNG")
    return buf.getvalue()


def _encode(draft: Draft, ext: str) -> dict[str, tuple[str, bytes]]:
    """Each role's file name and bytes, all made in memory before anything is written."""
    out = {
        "original": (f"original.{ext}", draft.original),
        "original-view": ("original-view.png", viewing_copy(draft.original)),
    }
    for name in VERSIONS:
        out[name] = (f"{name}.png", encode_png(draft.images[name]))
    if draft.enhanced is not None:
        out["enhanced"] = ("enhanced.png", _png(draft.enhanced, "RGB"))
    out["mask"] = ("mask.png", _png(draft.mask, "L"))
    return out


def _upright(data: bytes, *, orientation: bool = True) -> tuple[str, int, int]:
    """A file's Pillow format and its upright width and height, from its header, read the way
    `decode_image` reads it (Neon 5.4): its format list, its size limit and the EXIF
    orientation. The size is checked before the EXIF is read (a PNG's may need decoding).
    `orientation=False` (the tool's own PNGs, which carry none) reads the header only. The
    bytes themselves are never changed."""
    limit = float(SETTINGS.value("max_decode_megapixels"))
    turn = None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=DECODER_FORMATS) as im:
                pil_format, (width, height) = im.format, im.size
                if width <= 0 or height <= 0:
                    raise ValueError(f"the picture has no pixels ({width} x {height})")
                if width * height > limit * 1e6:
                    raise ValueError(f"the picture is {width} x {height}, over the limit of "
                                     f"{limit:g} megapixels")
                if orientation:
                    turn = im.getexif().get(EXIF_ORIENTATION)
    except Image.DecompressionBombError as e:
        raise ValueError(f"the picture is too large to decode ({e})") from None
    if turn in TURNED:
        width, height = height, width
    return str(pil_format), width, height


# --- the record -------------------------------------------------------------------------------


class _Refusal(Exception):
    def __init__(self, field: str, problem: str) -> None:
        super().__init__(f"{field}: {problem}")
        self.field = field
        self.problem = problem


def _candidate(db: sqlite3.Connection, candidate_id: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM candidates WHERE candidate_id = ?", (candidate_id,)).fetchone()
    if row is None:
        raise ValueError(f"no rights-log row for candidate {candidate_id!r}")
    return row


def _source(cand: sqlite3.Row) -> dict:
    source = {k: cand[k] for k in SOURCE_FIELDS}
    source["title"] = _title(cand)
    return source


def _title(cand: sqlite3.Row) -> str | None:
    """The source's title, never empty (Neon 5.13): a missing one falls back to the file name
    (Commons, cleaned) or the source's id."""
    title = cand["title"]
    if isinstance(title, str) and title.strip():
        return title
    source_id = cand["source_id"]
    if not (isinstance(source_id, str) and source_id.strip()):
        return title  # nothing to fall back on: the contract check refuses the record
    if cand["source"] == "commons":
        return title_from_file_name(source_id) or source_id.strip()
    return source_id.strip()


def _file_entries(cand: sqlite3.Row, encoded: dict[str, tuple[str, bytes]], fmt: str) -> list:
    """Each file's facts, licence and credit by SRC-11's table; refuses a missing licence or
    credit, or an original nothing may be adapted from."""
    source = _source(cand)
    for field in ("licence", "licence_kind", "credit"):
        if not (isinstance(source[field], str) and source[field].strip()):
            raise _Refusal(f"source.{field}", "missing from the original's record")
    verdict = LicenceVerdict(cand["verdict"] or "", source["licence_tier"], source["licence"],
                             source["licence_kind"], cand["verdict_reason"], ())
    try:
        adapted = adaptation_licence(verdict)
    except ValueError as e:
        raise _Refusal("source.licence", str(e)) from None

    entries = []
    for role in ROLES:
        if role not in encoded:
            continue
        name, data = encoded[role]
        width, height = _upright(data, orientation=role == "original")[1:]
        if role in AS_GIVEN:
            licence = (source["licence"], source["licence_kind"], source["licence_url"])
        else:
            licence = (adapted.licence, adapted.licence_kind, adapted.licence_url)
        entries.append({
            "name": name,
            "role": role,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "format": fmt if role == "original" else "png",
            "width": width,
            "height": height,
            "licence": licence[0],
            "licence_kind": licence[1],
            "licence_url": licence[2],
            "credit": adaptation_credit(source, role),
        })
    return entries


@functools.cache
def _contract_word() -> str:
    """The package contract's name, read from its schema (a manifest's `contract`)."""
    schema = importlib.resources.files("portraits.contracts").joinpath(
        "portraits-package.schema.json").read_text(encoding="utf-8")
    return json.loads(schema)["properties"]["contract"]["const"]


def _check_contract(record: dict) -> None:
    """The record placed in a manifest, as F-58 will place it, must pass the contract (OUT-04).
    The teacher block is a stand-in: it isn't part of the record."""
    manifest = {
        "contract": _contract_word(),
        "package": f"{record['portrait_id']}-v1",
        "made": record["portrait"]["created"],
        "supersedes": None,
        "request_id": record["request_id"],
        "teacher": {
            "teacher_id": record["teacher_id"], "name": record["teacher_id"], "born": None,
            "died": None, "wikidata_qid": None, "lcnaf_id": None, "ids_from": "none",
            "dates_from": "none",
        },
        "portrait": record["portrait"],
        "source": record["source"],
        "files": record["files"],
    }
    problems = check_against_contract("manifest", manifest)
    if problems:
        where, _, problem = problems[0].partition(": ")
        raise _Refusal(where.replace("/", "."), problem or problems[0])


def _loads(text: str | None) -> Any:
    return None if text is None else json.loads(text)


def portrait_record(db: sqlite3.Connection, portrait_id: str) -> dict:
    """The portrait's record (OUT-02) from the database: JSON-safe, the contract's `portrait`,
    `source` and `files` as F-58 puts them in a manifest, with its status and `main`."""
    row = db.execute("SELECT * FROM portraits WHERE portrait_id = ?", (portrait_id,)).fetchone()
    if row is None:
        raise KeyError(f"no portrait {portrait_id!r}")
    cand = _candidate(db, row["candidate_id"])
    rows = {r["kind"]: r for r in db.execute(
        "SELECT * FROM files WHERE portrait_id = ?", (portrait_id,))}
    files = [
        {
            "name": rows[role]["key"].rsplit("/", 1)[-1],
            "role": role,
            **{k: rows[role][k] for k in ("sha256", "bytes", "format", "width", "height",
                                          "licence", "licence_kind", "licence_url", "credit")},
        }
        for role in ROLES if role in rows
    ]
    return {
        "teacher_id": row["teacher_id"],
        "portrait_id": portrait_id,
        "status": row["status"],
        "main": bool(row["main"]),
        "replaced_by": row["replaced_by"],
        "request_id": row["request_id"],
        "portrait": {
            "portrait_id": portrait_id,
            "photograph_id": row["photograph_id"],
            "replaces": row["replaces"],
            "replaces_waiting": row["replaces_waiting"],
            "approx_date": _loads(row["approx_date"]),
            "best_known": _loads(row["best_known"]),
            "created": row["created"],
            "recipe_version": row["recipe_version"],
            "recipe_hash": row["recipe_hash"],
            "attempt": row["attempt"],
            "enhanced_used": bool(row["enhanced_used"]),
            "made_with": _loads(row["made_with"]),
            "check": _loads(row["checks"]),
        },
        "source": _source(cand),
        "files": files,
    }


def write_record_json(ctx: Any, portrait_id: str) -> None:
    """(Re)write `record.json` beside the portrait's files, from the database."""
    record = portrait_record(ctx.db, portrait_id)
    text = json.dumps(record, indent=2, ensure_ascii=False) + "\n"
    ctx.store.put(record_path(record["teacher_id"], portrait_id), text.encode("utf-8"))


# --- publishing -------------------------------------------------------------------------------


def _refuse(ctx: Any, draft: Draft, pid: str, refusal: _Refusal) -> RecordRefused:
    """Mark the portrait `failed`, its history naming the field, and set its candidate aside."""
    now = utc_iso(ctx.clock.now())
    reason = f"record refused: {refusal.field}: {refusal.problem}"
    with ctx.db:
        ctx.db.execute("UPDATE portraits SET status = 'failed', updated = ? WHERE portrait_id = ?",
                       (now, pid))
        ctx.db.execute(
            "INSERT INTO portrait_events (portrait_id, event, detail, actor, at) "
            "VALUES (?, ?, ?, 'tool', ?)", (pid, "failed", reason, now))
        ctx.db.execute(
            "UPDATE candidates SET outcome = 'set_aside', outcome_reason = ? "
            "WHERE candidate_id = ?", (reason, draft.candidate_id))
    ctx.log.warning("portrait %s not published: %s", pid, reason)
    return RecordRefused(refusal.field, pid, refusal.problem)


def publish_portrait(ctx: Any, draft: Draft) -> PortraitRecord:
    """Publish a passed draft (OUT-03): reserve its id, write its files under temporary names
    renamed into place, then its record, history and one `changes` entry in one transaction,
    then `record.json`. A bad record raises `RecordRefused` and writes no file (OUT-04)."""
    fmt, ext = _check_draft(draft)
    cand = _candidate(ctx.db, draft.candidate_id)
    if cand["teacher_id"] != draft.teacher_id:
        raise ValueError(f"candidate {draft.candidate_id!r} is not of {draft.teacher_id!r}")
    encoded = _encode(draft, ext)
    pid = _reserve(ctx, draft, cand["photograph_id"])
    created = utc_iso(ctx.clock.now())

    portrait = {
        "portrait_id": pid,
        "photograph_id": cand["photograph_id"],
        "replaces": draft.replaces,
        "replaces_waiting": draft.replaces_waiting,
        "approx_date": draft.approx_date,
        "best_known": draft.best_known,
        "created": created,
        "recipe_version": RECIPE_VERSION,
        "recipe_hash": recipe_hash(ctx.settings.recipe),
        "attempt": draft.attempt,
        "enhanced_used": bool(draft.enhanced_used),
        "made_with": {"enhance_route": draft.enhance_route, "models": dict(draft.models),
                      "cost_usd": draft.cost_usd},
        "check": {"result": "passed", "notes": draft.check_notes[:NOTES_MAX]},
    }
    try:
        files = _file_entries(cand, encoded, fmt)
        record = {
            "teacher_id": draft.teacher_id, "portrait_id": pid, "status": "waiting",
            "main": False, "replaced_by": None, "request_id": draft.request_id,
            "portrait": portrait, "source": _source(cand), "files": files,
        }
        _check_contract(record)
    except _Refusal as refusal:
        raise _refuse(ctx, draft, pid, refusal) from None

    for f in files:  # the store writes each under a temporary name, then renames it into place
        ctx.store.put(portrait_path(draft.teacher_id, pid, f["name"]), encoded[f["role"]][1])

    detail = "; ".join(
        part for part in (f"attempt {draft.attempt}", f"enhance route {draft.enhance_route}",
                          draft.enhance_reason) if part
    )
    with ctx.db:
        ctx.db.execute(
            "UPDATE portraits SET status = 'waiting', replaces = ?, replaces_waiting = ?, "
            "request_id = ?, approx_date = ?, best_known = ?, recipe_version = ?, "
            "recipe_hash = ?, attempt = ?, enhanced_used = ?, made_with = ?, checks = ?, "
            "created = ?, updated = ? WHERE portrait_id = ?",
            (draft.replaces, draft.replaces_waiting, draft.request_id,
             json.dumps(portrait["approx_date"]), json.dumps(portrait["best_known"]),
             RECIPE_VERSION, portrait["recipe_hash"], draft.attempt, int(draft.enhanced_used),
             json.dumps(portrait["made_with"]), json.dumps(portrait["check"]), created, created,
             pid),
        )
        ctx.db.executemany(
            "INSERT INTO files (portrait_id, kind, key, bytes, width, height, format, sha256, "
            "licence, licence_kind, licence_url, credit, created) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(pid, f["role"], portrait_path(draft.teacher_id, pid, f["name"]), f["bytes"],
              f["width"], f["height"], f["format"], f["sha256"], f["licence"],
              f["licence_kind"], f["licence_url"], f["credit"], created) for f in files],
        )
        ctx.db.execute(
            "INSERT INTO portrait_events (portrait_id, event, detail, actor, at) "
            "VALUES (?, ?, ?, 'tool', ?)", (pid, "published", detail, created))
        ctx.db.execute(
            "INSERT INTO changes (kind, teacher_id, portrait_id, at) VALUES (?, ?, ?, ?)",
            ("published", draft.teacher_id, pid, created))
        ctx.db.execute(
            "UPDATE candidates SET outcome = 'used', outcome_reason = ? WHERE candidate_id = ?",
            (f"portrait {pid}", draft.candidate_id))
    write_record_json(ctx, pid)
    return PortraitRecord(pid, draft.teacher_id, "waiting", portrait_record(ctx.db, pid))
