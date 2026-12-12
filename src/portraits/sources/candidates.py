"""A teacher's candidates: gather, previews, group into photographs, order, download (F-11)."""

from __future__ import annotations

import hashlib
import io
from collections import Counter
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
from PIL import Image

from portraits.db.store import utc_iso
from portraits.files import portrait_path
from portraits.imaging.same_photo import group_by_photograph
from portraits.models.same_photo_check import unclear_resolver
from portraits.net.client import HttpStatusError
from portraits.sources.registry import FoundCandidate, load_sources
from portraits.sources.rights_log import (
    NEVER_BLANK,
    RightsEntry,
    candidate_id_for,
    record_original,
)

__all__ = [
    "Copy",
    "OriginalChanged",
    "Photograph",
    "StoredOriginal",
    "download_original",
    "gather_photographs",
]

# SRC-03's rules, strongest first; R3's rules (name_dates, lcnaf_id, ...) share the last rank.
_RULE_RANK = {"wikidata_p18": 0, "commons_p180": 1}
_BEST_KNOWN_RULE = "wikidata_p18"
_TIERS = {"tier1": 1, "tier2": 2}  # a candidate's licence tier, from its verdict


class OriginalChanged(Exception):
    """A later download of an original no longer matches the SHA-256 recorded for it."""


@dataclass
class Copy:
    """One copy of a photograph: a candidate with its preview."""

    candidate_id: str
    teacher_id: str
    source: str
    source_id: str
    matched_by: str | None
    licence_tier: int
    width: int | None
    height: int | None
    file_url: str | None
    preview_url: str | None
    preview_sha256: str
    image: np.ndarray
    best_known: bool = False


@dataclass
class Photograph:
    """One photograph and its copies, best first (SRC-07)."""

    photograph_id: str
    copies: list[Copy]
    best_known: bool


@dataclass(frozen=True)
class StoredOriginal:
    rel_path: str
    sha256: str
    bytes: int


def _rule_rank(matched_by: str | None) -> int:
    return _RULE_RANK.get(matched_by or "", len(_RULE_RANK))


def _pixels(width: int | None, height: int | None) -> int:
    return (width or 0) * (height or 0)


def _merge(found: list[FoundCandidate]) -> list[FoundCandidate]:
    """Exact duplicates (same source and id, or same file link) as one, keeping the strongest
    rule, whatever order they came in."""
    kept: list[FoundCandidate] = []
    for cand in found:
        for i, other in enumerate(kept):
            same_id = (cand.source, cand.source_id) == (other.source, other.source_id)
            same_file = cand.file_url is not None and cand.file_url == other.file_url
            if same_id or same_file:
                if _rule_rank(cand.matched_by) < _rule_rank(other.matched_by):
                    kept[i] = cand
                break
        else:
            kept.append(cand)
    return kept


def _entry(teacher_id: str, cand: FoundCandidate, seen_at: Any, **extra: Any) -> RightsEntry:
    return RightsEntry(
        teacher_id=teacher_id,
        source=cand.source,
        source_id=cand.source_id,
        verdict=cand.verdict or "refused",
        seen_at=seen_at,
        item_url=cand.item_url,
        file_url=cand.file_url,
        title=cand.title,
        creator=cand.creator,
        date=cand.date,
        licence=cand.licence,
        licence_kind=cand.licence_kind,
        licence_url=cand.licence_url,
        licence_tier=cand.licence_tier,
        credit=cand.credit,
        matched_by=cand.matched_by,
        matched_to=cand.matched_to,
        match_evidence=cand.match_evidence,
        rights_evidence=None if cand.rights_evidence is None else str(cand.rights_evidence),
        verdict_reason=cand.verdict_reason,
        raw_record=cand.raw_record or None,
        preview_url=cand.preview_url,
        width=cand.width,
        height=cand.height,
        format=cand.format,
        bytes=cand.bytes,
        **extra,
    )


def _decode(data: bytes, max_px: int) -> np.ndarray:
    """A preview's bytes as a uint8 grey or RGB array, at most `max_px` on the long side."""
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("L") if im.mode in ("1", "L", "I;16", "I") else im.convert("RGB")
        a = np.asarray(im, dtype=np.uint8)
    h, w = a.shape[:2]
    if max(h, w) > max_px:
        s = max_px / max(h, w)
        size = (max(1, round(w * s)), max(1, round(h * s)))
        a = cv2.resize(np.ascontiguousarray(a), size, interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(a)


def _fetch_preview(ctx: Any, cand: FoundCandidate) -> bytes | None:
    """The preview's bytes from the source's sized-image link, or None when it can't be had."""
    if not cand.preview_url:
        ctx.log.warning("no preview link for %s:%s", cand.source, cand.source_id)
        return None
    try:
        resp = ctx.http.get(cand.preview_url)
    except Exception as exc:  # one failed preview leaves only that candidate out this run
        ctx.log.warning("preview of %s:%s failed: %s", cand.source, cand.source_id, exc)
        return None
    if not resp.ok:
        ctx.log.warning("preview of %s:%s answered %s", cand.source, cand.source_id, resp.status)
        return None
    return resp.body


def _photograph_ids(ctx: Any, teacher_id: str, groups: list[list[Copy]]) -> list[str]:
    """Each group's id: the one its copies already carry (a set-aside one first, so a set-aside
    photograph stays set aside), else the teacher's next `<teacher_id>-ph<N>`."""
    db = ctx.db
    rows = db.execute(
        "SELECT c.candidate_id, c.photograph_id, p.set_aside_reason FROM candidates c"
        " JOIN photographs p ON p.photograph_id = c.photograph_id WHERE c.teacher_id = ?",
        (teacher_id,),
    ).fetchall()
    known = {r[0]: (r[1], r[2] is not None) for r in rows}
    taken: set[str] = set()
    ids: list[str | None] = []
    for copies in groups:
        votes = Counter(known[c.candidate_id] for c in copies if c.candidate_id in known)
        ranked = sorted(votes.items(), key=lambda kv: (not kv[0][1], -kv[1], kv[0][0]))
        chosen = next((pid for (pid, _), _ in ranked if pid not in taken), None)
        if len(votes) > 1:
            ctx.log.warning(
                "grouping merged photographs %s of %s; kept %s",
                ", ".join(sorted(pid for pid, _ in votes)),
                teacher_id,
                chosen,
            )
        if chosen is not None:
            taken.add(chosen)
        ids.append(chosen)

    prefix = f"{teacher_id}-ph"
    existing = db.execute(
        "SELECT photograph_id FROM photographs WHERE teacher_id = ?", (teacher_id,)
    ).fetchall()
    numbers = [
        int(r[0][len(prefix) :])
        for r in existing
        if r[0].startswith(prefix) and r[0][len(prefix) :].isdigit()
    ]
    n = max(numbers, default=0)
    out: list[str] = []
    for pid in ids:
        if pid is None:
            n += 1
            pid = f"{prefix}{n}"
        out.append(pid)
    return out


def gather_photographs(ctx: Any, teacher: Any) -> list[Photograph]:
    """The teacher's photographs, each with its copies in SRC-07's order (PIP-21, steps 1-3).

    Only previews are fetched, kept in memory; set-aside photographs are left out. Never reads
    the teacher's notes (IN-05)."""
    teacher_id = teacher.teacher_id
    now = ctx.clock.now()

    # 1. gather from every registered source; log refusals and held files, and nothing more
    #    (a candidate missing SRC-08's never-blank fields is logged as refused, too)
    found: list[FoundCandidate] = []
    for source in load_sources():
        for cand in source.find(ctx.http, teacher):
            complete = all(str(getattr(cand, k) or "").strip() for k in NEVER_BLANK)
            if cand.is_candidate and complete:
                found.append(cand)
            else:
                record_original(ctx.db, _entry(teacher_id, cand, now))
    merged = _merge(found)
    merged.sort(
        key=lambda c: (
            _rule_rank(c.matched_by),
            -_pixels(c.width, c.height),
            candidate_id_for(c.source, c.source_id),
        )
    )

    # 2. previews for the first `max_candidates_per_teacher`, by rule then size
    cap = int(ctx.settings.value("max_candidates_per_teacher"))
    max_px = int(ctx.settings.value("preview_px"))
    copies: list[Copy] = []
    for i, cand in enumerate(merged):
        data = _fetch_preview(ctx, cand) if i < cap else None
        image = None
        if data is not None:
            try:
                image = _decode(data, max_px)
            except Exception as exc:
                ctx.log.warning("preview of %s:%s unreadable: %s", cand.source, cand.source_id, exc)
        digest = None if image is None else hashlib.sha256(data).hexdigest()
        record_original(ctx.db, _entry(teacher_id, cand, now, preview_sha256=digest))
        if image is None:
            continue
        copies.append(
            Copy(
                candidate_id=candidate_id_for(cand.source, cand.source_id),
                teacher_id=teacher_id,
                source=cand.source,
                source_id=cand.source_id,
                matched_by=cand.matched_by,
                licence_tier=_TIERS[cand.verdict],
                width=cand.width,
                height=cand.height,
                file_url=cand.file_url,
                preview_url=cand.preview_url,
                preview_sha256=digest,
                image=image,
            )
        )

    # 3. group copies into photographs and order each photograph's copies.
    #    Only this run's previews are compared: a new candidate isn't compared with a set-aside
    #    photograph whose copies aren't among them (ruled: deferred to F-48, later runs).
    groups = group_by_photograph(copies, unclear_resolver(ctx))
    ordered = [
        sorted(
            g.members,
            key=lambda c: (c.licence_tier, -_pixels(c.width, c.height), c.candidate_id),
        )
        for g in groups
    ]
    ids = _photograph_ids(ctx, teacher_id, ordered)
    created = utc_iso(now)
    photos: list[Photograph] = []
    with ctx.db:
        for pid, members in zip(ids, ordered, strict=True):
            ctx.db.execute(
                "INSERT OR IGNORE INTO photographs (photograph_id, teacher_id, created)"
                " VALUES (?, ?, ?)",
                (pid, teacher_id, created),
            )
            ctx.db.executemany(
                "UPDATE candidates SET photograph_id = ? WHERE candidate_id = ?",
                [(pid, c.candidate_id) for c in members],
            )
            set_aside = ctx.db.execute(
                "SELECT set_aside_reason FROM photographs WHERE photograph_id = ?", (pid,)
            ).fetchone()[0]
            if set_aside is not None:
                continue
            best_known = any(c.matched_by == _BEST_KNOWN_RULE for c in members)
            for c in members:
                c.best_known = best_known
            photos.append(Photograph(pid, members, best_known))
    return photos


def _extension(data: bytes) -> str:
    """The file's kind, from its own first bytes."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "tif"
    raise ValueError("the original is not a JPEG, PNG or TIFF file")


def download_original(ctx: Any, copy: Copy, portrait_id: str) -> StoredOriginal:
    """Download the copy's full original and store it as `original.<ext>` in the portrait's
    folder. A SHA-256 already recorded for it must match, else `OriginalChanged` and nothing
    is stored."""
    if not copy.file_url:
        raise ValueError(f"{copy.candidate_id} has no file link")
    resp = ctx.http.get(copy.file_url, cache=False)  # a second fetch must really fetch
    if not resp.ok:
        raise HttpStatusError(copy.file_url, resp.status)
    data = resp.body
    digest = hashlib.sha256(data).hexdigest()
    row = ctx.db.execute(
        "SELECT sha256 FROM candidates WHERE candidate_id = ?", (copy.candidate_id,)
    ).fetchone()
    recorded = None if row is None else row[0]
    if recorded is not None and recorded.lower() != digest:
        raise OriginalChanged(
            f"{copy.candidate_id}: the original's SHA-256 is {digest}, not the recorded {recorded}"
        )
    rel_path = portrait_path(copy.teacher_id, portrait_id, f"original.{_extension(data)}")
    ctx.store.put(rel_path, data)
    with ctx.db:
        ctx.db.execute(
            "UPDATE candidates SET sha256 = ?, bytes = ? WHERE candidate_id = ?",
            (digest, len(data), copy.candidate_id),
        )
    return StoredOriginal(rel_path=rel_path, sha256=digest, bytes=len(data))
