"""Later runs (PIP-17, PIP-18, OUT-07): better copies, turned-down photographs, full slots."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Callable
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import cv2
import numpy as np
from PIL import Image

from portraits.imaging.same_photo import group_by_photograph
from portraits.models.precheck import precheck
from portraits.models.same_photo_check import unclear_resolver
from portraits.pipeline.choose import choose_photographs, quality_key
from portraits.sources.candidates import Copy, Photograph

__all__ = [
    "BETTER_FACE",
    "COMEBACK_REASONS",
    "NEVER_BACK",
    "Offer",
    "better_copy_offers",
    "carried_corrections",
    "full_slots_offer",
    "has_open_offer",
    "join_set_aside_matches",
    "slots_taken",
]

# PIP-17's "clearly better" (proposed): a face at least 1.5x larger in pixels, no lower licence
# tier; or about the same size (at least SAME_FACE of it), rated at least one damage step less.
BETTER_FACE = 1.5
SAME_FACE = 0.9
COMEBACK_REASONS = ("quality", "other")  # a turn-down that a clearly better copy may undo, once
NEVER_BACK = ("not_this_teacher", "do_not_use")

_LIVE = ("waiting", "approved")
_TIERS = {"tier1": 1, "tier2": 2}  # as F-11 reads a candidate's verdict
_DAMAGE = {"none": 0, "light": 1, "heavy": 2}
_BEST_KNOWN_RULE = "wikidata_p18"


# `process_teacher`'s pre-check of one copy: its `as_dict()`, or None when the run's are used up
PrecheckCopy = Callable[[Copy], "dict | None"]


@dataclass(frozen=True)
class Offer:
    """A copy to draft on a later run. `replaces` (an approved portrait the draft is offered in
    place of) and `replaces_waiting` (a waiting one it replaces at once) are never both set; with
    neither, it's a turned-down photograph coming back once, and takes an open slot.
    `precheck` is the copy's pre-check (`PrecheckVerdict.as_dict()`); `approx_date` and
    `best_known` are the library's corrections to carry forward (PIP-18), or None."""

    teacher_id: str
    photograph_id: str
    copy: Copy
    replaces: str | None = None
    replaces_waiting: str | None = None
    kind: str = "better_copy"  # better_copy, comeback or full_slots
    precheck: dict | None = None
    approx_date: dict | None = None
    best_known: dict | None = None


# --- what the records say --------------------------------------------------------------------


def _rows(db: Any, sql: str, params: tuple = ()) -> list[dict]:
    cur = db.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def _portraits(db: Any, teacher_id: str) -> list[dict]:
    return _rows(db, "SELECT * FROM portraits WHERE teacher_id = ? ORDER BY created, portrait_id",
                 (teacher_id,))


def _is_open_offer(row: dict) -> bool:
    return row["status"] == "waiting" and row["replaces"] is not None


def has_open_offer(db: Any, teacher_id: str) -> bool:
    """A waiting portrait offered in place of an approved one (PIP-14: at most one at a time)."""
    return any(_is_open_offer(r) for r in _portraits(db, teacher_id))


def slots_taken(db: Any, teacher_id: str) -> int:
    """PIP-14's count: waiting and approved portraits, an open offer taking no slot of its own."""
    return sum(1 for r in _portraits(db, teacher_id)
               if r["status"] in _LIVE and not _is_open_offer(r))


def _loads(text: str | None) -> Any:
    return None if not text else json.loads(text)


def carried_corrections(db: Any, photograph_id: str) -> tuple[dict | None, dict | None]:
    """The library's latest correction of the photograph's approximate date and best-known
    flag (`"from": "library"`), from any of its portraits; None where it made none."""
    date = known = None
    for row in _rows(db, "SELECT approx_date, best_known FROM portraits WHERE photograph_id = ?"
                         " ORDER BY updated DESC, portrait_id DESC", (photograph_id,)):
        d, k = _loads(row["approx_date"]), _loads(row["best_known"])
        if date is None and isinstance(d, dict) and d.get("from") == "library":
            date = d
        if known is None and isinstance(k, dict) and k.get("from") == "library":
            known = k
    return date, known


def _turn_down_reason(db: Any, portrait_id: str) -> str | None:
    row = db.execute(
        "SELECT reason FROM library_decisions WHERE portrait_id = ? AND kind = 'turn_down'"
        " ORDER BY received_at DESC, decision_id DESC LIMIT 1", (portrait_id,)
    ).fetchone()
    return None if row is None else row[0]


def _candidate(db: Any, candidate_id: str | None) -> dict | None:
    if candidate_id is None:
        return None
    rows = _rows(db, "SELECT * FROM candidates WHERE candidate_id = ?", (candidate_id,))
    return rows[0] if rows else None


# --- previews and pre-checks -------------------------------------------------------------------


def _decode_preview(data: bytes, max_px: int) -> np.ndarray:
    """A preview as F-11 keeps it: grey or RGB uint8, at most `max_px` on the long side."""
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("L") if im.mode in ("1", "L", "I;16", "I") else im.convert("RGB")
        a = np.asarray(im, dtype=np.uint8)
    h, w = a.shape[:2]
    if max(h, w) > max_px:
        s = max_px / max(h, w)
        a = cv2.resize(np.ascontiguousarray(a), (max(1, round(w * s)), max(1, round(h * s))),
                       interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(a)


def _copy_from_row(ctx: Any, row: dict, best_known: bool) -> Copy | None:
    """A rights-log row as F-11's `Copy`, its preview fetched again; None when it can't be had
    (a copy of a set-aside photograph isn't among what F-11 hands back)."""
    if not row.get("preview_url"):
        return None
    try:
        resp = ctx.http.get(row["preview_url"])
        if not resp.ok:
            return None
        image = _decode_preview(resp.body, int(ctx.settings.value("preview_px")))
    except Exception as exc:  # one preview that can't be had leaves only that copy out
        ctx.log.warning("preview of %s not fetched again: %s", row["candidate_id"], exc)
        return None
    return Copy(
        candidate_id=row["candidate_id"], teacher_id=row["teacher_id"], source=row["source"],
        source_id=row["source_id"], matched_by=row["matched_by"],
        licence_tier=_TIERS[row["verdict"]], width=row["width"], height=row["height"],
        file_url=row["file_url"], preview_url=row["preview_url"],
        preview_sha256=row["preview_sha256"] or hashlib.sha256(resp.body).hexdigest(),
        image=image, best_known=best_known,
    )


def _png(image: np.ndarray) -> bytes:
    a = np.ascontiguousarray(image)
    buf = io.BytesIO()
    Image.fromarray(a, "L" if a.ndim == 2 else "RGB").save(buf, "PNG")
    return buf.getvalue()


def _precheck(ctx: Any, copy: Copy, run_id: int | None,
              precheck_copy: PrecheckCopy | None = None) -> dict | None:
    """The copy's pre-check: the one kept on its rights-log row, else a new one, kept there.
    A new one goes through `precheck_copy` when given (`process_teacher`'s, which counts it
    toward PIP-11's 12 a run and answers None once they're used)."""
    row = ctx.db.execute("SELECT precheck FROM candidates WHERE candidate_id = ?",
                         (copy.candidate_id,)).fetchone()
    if row is not None and row[0]:
        return json.loads(row[0])
    if precheck_copy is not None:
        return precheck_copy(copy)
    verdict = precheck(ctx, SimpleNamespace(
        preview=_png(copy.image), teacher_id=copy.teacher_id, run_id=run_id,
        width=copy.width, height=copy.height,
    ))
    with ctx.db:
        ctx.db.execute("UPDATE candidates SET precheck = ?, medium = ? WHERE candidate_id = ?",
                       (json.dumps(verdict.as_dict()), verdict.medium, copy.candidate_id))
    return verdict.as_dict()


def _face_px(pre: dict | None, width: int | None) -> float | None:
    """The face's width in the full original's pixels."""
    frac = (pre or {}).get("face_box_fraction")
    if not frac or not width:
        return None
    return (float(frac[2]) - float(frac[0])) * int(width)


def _original_width(db: Any, portrait_id: str, cand: dict) -> int | None:
    row = db.execute("SELECT width FROM files WHERE portrait_id = ? AND kind = 'original'",
                     (portrait_id,)).fetchone()
    return (row[0] if row is not None and row[0] else None) or cand.get("width")


# --- better copies (PIP-17, OUT-07) ------------------------------------------------------------


def _other_copies(ctx: Any, photograph_id: str, used: set[str],
                  gathered: dict[str, Copy]) -> list[Copy]:
    """The photograph's copies in the rights log that no portrait used and no draft failed on:
    this run's previews where F-11 handed them back, else fetched again."""
    rows = _rows(ctx.db, "SELECT * FROM candidates WHERE photograph_id = ?"
                         " AND verdict IN ('tier1', 'tier2') ORDER BY candidate_id",
                 (photograph_id,))
    best_known = any(r["matched_by"] == _BEST_KNOWN_RULE for r in rows)
    out: list[Copy] = []
    for row in rows:
        if row["candidate_id"] in used or row["outcome"] in ("used", "set_aside"):
            continue
        if not row["width"]:
            continue  # without the original's size, "clearly better" can't be told
        copy = gathered.get(row["candidate_id"]) or _copy_from_row(ctx, row, best_known)
        if copy is not None:
            out.append(copy)
    return out


def _clearly_better(ctx: Any, base: dict, copies: list[Copy], run_id: int | None,
                    precheck_copy: PrecheckCopy | None) -> tuple[Copy, dict] | None:
    """The best of `copies` that is clearly better than the portrait `base`'s own copy."""
    cand = _candidate(ctx.db, base["candidate_id"])
    if cand is None:
        return None
    base_pre = _loads(cand.get("precheck"))
    base_face = _face_px(base_pre, _original_width(ctx.db, base["portrait_id"], cand))
    if not base_face:
        return None
    base_tier = _TIERS.get(cand.get("verdict") or "", cand.get("licence_tier") or 1)
    base_damage = _DAMAGE.get((base_pre or {}).get("damage"), 1)
    best: tuple[float, Copy, dict] | None = None
    for copy in copies:
        if copy.licence_tier > base_tier:
            continue
        pre = _precheck(ctx, copy, run_id, precheck_copy)
        if pre is None:
            break  # the run's pre-checks are used up
        face = _face_px(pre, copy.width)
        if not pre.get("passed") or not face:
            continue
        bigger = face >= BETTER_FACE * base_face
        cleaner = (face >= SAME_FACE * base_face
                   and _DAMAGE.get(pre.get("damage"), 1) < base_damage)
        if (bigger or cleaner) and (best is None or face > best[0]):
            best = (face, copy, pre)
    return None if best is None else (best[1], best[2])


def better_copy_offers(ctx: Any, teacher: Any, photographs: list[Photograph], *,
                       run_id: int | None = None,
                       precheck_copy: PrecheckCopy | None = None) -> list[Offer]:
    """What a later run offers from clearly better copies (PIP-17): of an approved portrait's
    photograph (offered with `replaces`, unless the teacher has an open offer), of a waiting
    one's (`replaces_waiting`, OUT-07), and of a photograph turned down once for `quality` or
    `other` (a comeback, taking an open slot). Only decides: it may pre-check copies (kept on
    their rights-log rows) but writes no portrait, file or change, and downloads nothing.

    Turn-downs hold on a photograph that still has a live portrait too: once one of its
    offers was turned down, it's offered again only as a turned-down photograph comes back
    (one turn-down in all, for `quality` or `other`, and a copy clearly better than the
    turned-down one); `not_this_teacher` and `do_not_use` end its offers for good."""
    db, tid = ctx.db, teacher.teacher_id
    rows = _portraits(db, tid)
    open_offer = any(_is_open_offer(r) for r in rows)
    gathered = {c.candidate_id: c for p in photographs for c in p.copies}
    by_photo: dict[str, list[dict]] = {}
    for r in rows:
        if r["photograph_id"] is not None:
            by_photo.setdefault(r["photograph_id"], []).append(r)

    offers: list[Offer] = []
    for photograph_id, prs in by_photo.items():
        live = [r for r in prs if r["status"] in _LIVE]
        turned = [r for r in prs if r["status"] == "turned_down"]
        reasons = [_turn_down_reason(db, r["portrait_id"]) for r in turned]
        replaces = replaces_waiting = None
        if live:
            if len(live) != 1 or _is_open_offer(live[0]):
                continue  # an offer is open on this photograph: the library decides first
            if any(why in NEVER_BACK for why in reasons):
                continue  # not_this_teacher or do_not_use: never offered again
            base = compare = live[0]
            if any(r["replaces"] is not None for r in turned):
                if len(turned) != 1 or reasons[0] not in COMEBACK_REASONS:
                    continue  # an offer turned down: back once at most, never twice
                compare = turned[0]  # clearly better than the copy turned down
            if base["status"] == "approved":
                if open_offer:
                    continue
                replaces, kind = base["portrait_id"], "better_copy"
            else:
                replaces_waiting, kind = base["portrait_id"], "better_copy"
        else:
            if len(turned) != 1 or any(r["status"] == "making" for r in prs):
                continue  # never turned down, or already back once
            base = compare = turned[0]
            kind = "comeback"
            if reasons[0] not in COMEBACK_REASONS:
                continue  # not_this_teacher, do_not_use (or no reason on record): never back
        used = {r["candidate_id"] for r in prs if r["candidate_id"]}
        found = _clearly_better(ctx, compare, _other_copies(ctx, photograph_id, used, gathered),
                                run_id, precheck_copy)
        if found is None:
            continue
        copy, pre = found
        date, known = carried_corrections(db, photograph_id)
        offers.append(Offer(
            teacher_id=tid, photograph_id=photograph_id, copy=copy, replaces=replaces,
            replaces_waiting=replaces_waiting, kind=kind, precheck=pre, approx_date=date,
            best_known=known,
        ))
        if replaces is not None:
            open_offer = True  # one open offer per teacher
    return offers


# --- all slots full (PIP-17, D-61) -------------------------------------------------------------


def full_slots_offer(ctx: Any, teacher: Any, photographs: list[Photograph], *,
                     run_id: int | None = None,
                     precheck_copy: PrecheckCopy | None = None) -> Offer | None:
    """With all slots full and no offer open: the first new photograph (best quality first)
    that PIP-16, re-run over the three and it, would choose, when the one it leaves out is
    approved and not the main portrait; offered with `replaces` set to that one. Else None.
    Only decides, as `better_copy_offers`."""
    from portraits.pipeline.teacher import MAX_PORTRAITS_PER_TEACHER, approx_date

    db, tid = ctx.db, teacher.teacher_id
    rows = _portraits(db, tid)
    if any(_is_open_offer(r) for r in rows):
        return None
    holders = [r for r in rows if r["status"] in _LIVE]
    if len(holders) < MAX_PORTRAITS_PER_TEACHER:
        return None
    taken = {r["photograph_id"] for r in holders}

    held = []
    for r in holders:
        cand = _candidate(db, r["candidate_id"]) or {}
        pre = _loads(cand.get("precheck")) or {}
        held.append(SimpleNamespace(
            portrait=r, best_known=bool((_loads(r["best_known"]) or {}).get("value")),
            licence_tier=_TIERS.get(cand.get("verdict") or "", cand.get("licence_tier") or 1),
            damage=pre.get("damage") or "light",
            pixels=(cand.get("width") or 0) * (cand.get("height") or 0),
            approx_date=_loads(r["approx_date"]) or {},
        ))

    newcomers = []
    for photo in photographs:
        if photo.photograph_id in taken:
            continue
        for copy in photo.copies:  # the best copy; the next only after heavy damage (SRC-07)
            pre = _precheck(ctx, copy, run_id, precheck_copy)
            if pre is None:
                break  # the run's pre-checks are used up
            if pre.get("passed"):
                date_row = _candidate(db, copy.candidate_id) or {}
                newcomers.append(SimpleNamespace(
                    photo=photo, copy=copy, pre=pre, best_known=bool(photo.best_known),
                    licence_tier=copy.licence_tier, damage=pre.get("damage") or "light",
                    pixels=(copy.width or 0) * (copy.height or 0),
                    approx_date=approx_date(date_row.get("date"), pre.get("estimated_age"),
                                            getattr(teacher, "born", None)),
                ))
                break
            if pre.get("damage") != "heavy":
                break

    for item in sorted(newcomers, key=quality_key):
        chosen = choose_photographs([*held, item], MAX_PORTRAITS_PER_TEACHER, teacher)
        if not any(c is item for c in chosen):
            continue
        left = next(h for h in held if not any(c is h for c in chosen))
        if left.portrait["status"] != "approved" or left.portrait["main"]:
            continue  # nothing displaces a waiting portrait or the main one
        return Offer(teacher_id=tid, photograph_id=item.photo.photograph_id, copy=item.copy,
                     replaces=left.portrait["portrait_id"], kind="full_slots", precheck=item.pre)
    return None


# --- set-aside photographs not seen this run (F-11's deferral) ---------------------------------


def join_set_aside_matches(ctx: Any, teacher: Any, photographs: list[Photograph], *,
                           since: str, run_id: int | None = None) -> list[Photograph]:
    """F-11 compares only this run's previews. A photograph new this run (created at `since` or
    later) that is the same as a set-aside photograph none of whose copies was seen this run
    joins it: its copies move to the set-aside one, and it's left out of what's returned (so a
    turned-down photograph comes back only as PIP-17 allows)."""
    db, tid = ctx.db, teacher.teacher_id
    new_ids = {r[0] for r in db.execute(
        "SELECT photograph_id FROM photographs WHERE teacher_id = ? AND created >= ?",
        (tid, since))}
    new = [p for p in photographs if p.photograph_id in new_ids and p.copies]
    if not new:
        return photographs
    unseen = [r[0] for r in db.execute(
        "SELECT p.photograph_id FROM photographs p WHERE p.teacher_id = ?"
        " AND p.set_aside_reason IS NOT NULL AND NOT EXISTS (SELECT 1 FROM candidates c"
        " WHERE c.photograph_id = p.photograph_id AND c.last_checked >= ?)", (tid, since))]
    olds = []
    for pid in unseen:
        rows = _rows(db, "SELECT * FROM candidates WHERE photograph_id = ? AND preview_url"
                         " IS NOT NULL AND verdict IN ('tier1', 'tier2')", (pid,))
        rows.sort(key=lambda r: (_TIERS[r["verdict"]],
                                 -(r["width"] or 0) * (r["height"] or 0), r["candidate_id"]))
        for row in rows:
            copy = _copy_from_row(ctx, row, False)
            if copy is not None:
                olds.append((pid, copy))
                break
    if not olds:
        return photographs

    resolver = unclear_resolver(ctx, run_id=run_id, teacher_id=tid)
    kept: list[Photograph] = []
    for photo in photographs:
        match = None
        if any(photo is p for p in new):
            for pid, old in olds:
                if len(group_by_photograph([old, photo.copies[0]], resolver)) == 1:
                    match = pid
                    break
        if match is None:
            kept.append(photo)
            continue
        with db:
            db.executemany("UPDATE candidates SET photograph_id = ? WHERE candidate_id = ?",
                           [(match, c.candidate_id) for c in photo.copies])
            db.execute("DELETE FROM photographs WHERE photograph_id = ? AND NOT EXISTS"
                       " (SELECT 1 FROM portraits WHERE photograph_id = ?)",
                       (photo.photograph_id, photo.photograph_id))
        ctx.log.info("photograph %s of %s is the set-aside %s, seen again", photo.photograph_id,
                     tid, match)
    return kept
