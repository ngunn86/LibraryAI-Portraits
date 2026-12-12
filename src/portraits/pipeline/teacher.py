"""One teacher end to end (PIP-21): pre-check, choose, download, draft, publish, set aside."""

from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import numpy as np
from PIL import Image

from portraits.files import ArchiveStore, make_folders
from portraits.imaging.crop import crop_transform, working_region
from portraits.imaging.face import NoFaceError, find_face
from portraits.imaging.io import ImageTooLargeError, Picture, decode_image, grey
from portraits.imaging.recipe import PortraitInput, render_portrait
from portraits.models.client import ModelAnswerInvalid, ModelUnavailable
from portraits.models.draft_check import DraftCheckOptions, DraftVerdict, draft_check
from portraits.models.ledger import CapReached, TimeBudgetReached
from portraits.models.precheck import PrecheckVerdict, precheck
from portraits.net.client import (
    HostNotAllowedError,
    HttpStatusError,
    NoRecordingError,
    TooManyRedirectsError,
)
from portraits.pipeline.choose import pick_next
from portraits.pipeline.failures import record_failure
from portraits.pipeline.portrait import Draft, RecordRefused, portrait_record, publish_portrait
from portraits.restore.route import ROUTES, CopyOptions, CopyOutcome, make_copy
from portraits.sources.candidates import (
    Copy,
    OriginalChanged,
    download_original,
    gather_photographs,
)

__all__ = [
    "MAX_DRAFTED_PER_RUN",
    "MAX_PORTRAITS_PER_TEACHER",
    "MAX_PRECHECKED_PER_RUN",
    "DraftFailed",
    "DraftOptions",
    "DraftOutcome",
    "TeacherRunResult",
    "UnusablePhoto",
    "approx_date",
    "draft_original",
    "make_draft",
    "process_teacher",
]

# PIP-14 and PIP-11: constants, not settings (ruled 2026-12-12)
MAX_PORTRAITS_PER_TEACHER = 3
MAX_DRAFTED_PER_RUN = 6  # per teacher: originals downloaded for a draft
MAX_PRECHECKED_PER_RUN = 12  # per teacher

# what stops a teacher's work cleanly for this run (PIP-24, RUN-04, RUN-15)
_STOPS: dict[type, str] = {
    ModelUnavailable: "model_unavailable",
    CapReached: "cap_reached",
    TimeBudgetReached: "time_budget_reached",
    ModelAnswerInvalid: "model_answer_invalid",
}
# a full original that couldn't be had this run: left for a later run, never set aside
_DOWNLOAD_ERRORS = (
    HttpStatusError,
    OriginalChanged,
    HostNotAllowedError,
    TooManyRedirectsError,
    NoRecordingError,
    httpx.HTTPError,
)
_LIVE = ("waiting", "approved")  # the portraits that take a slot (PIP-14)
_SCRATCH = "originals"  # under the work folder: downloads live here until published


class UnusablePhoto(ValueError):
    """The original can't be read or cropped (an unreadable or oversized file, no face, a crop
    with no geometry): a new copy can't change it, so the photograph is set aside."""


class DraftFailed(Exception):
    """A draft that failed: `kind` is `face_too_small`, `no_copy`, `cutout` or `check`;
    `verdict` is the draft check's (for `check`); `copy` is F-19's outcome when one was made."""

    def __init__(
        self,
        kind: str,
        reason: str,
        *,
        verdict: DraftVerdict | None = None,
        copy: CopyOutcome | None = None,
    ) -> None:
        super().__init__(f"{kind}: {reason}")
        self.kind = kind
        self.reason = reason
        self.verdict = verdict
        self.copy = copy


@dataclass(frozen=True, kw_only=True)
class DraftOptions:
    """`attempt` is 0-based (F-19's); `note` a library `try_again` note; `force_route` and
    `blend` are the trial's; `previous_route` the failed draft's route on a remake; the rest are
    used by `draft_original` only."""

    attempt: int = 0
    note: str | None = None
    force_route: str | None = None
    blend: bool = True
    previous_route: str | None = None
    replaces: str | None = None
    replaces_waiting: str | None = None
    request_id: str | None = None
    run_id: int | None = None  # draft_original's run, for its model calls and time ledger


@dataclass
class TeacherRunResult:
    teacher_id: str
    published: list[str] = field(default_factory=list)
    set_aside: list[str] = field(default_factory=list)
    stopped_by: str | None = None
    stop_detail: str | None = None
    prechecked: int = 0
    drafted: int = 0


@dataclass(frozen=True)
class DraftOutcome:
    portrait_id: str | None
    reason: str | None


@dataclass(eq=False)
class _Choice:
    """A photograph that passed its pre-check, as `choose` reads it, with what drafting needs."""

    photograph_id: str
    best_known: bool
    licence_tier: int
    damage: str
    pixels: int
    approx_date: dict
    copy: Copy
    verdict: PrecheckVerdict


# --- the approximate date (PIP-18) ---------------------------------------------------------

_CIRCA = re.compile(r"\b(c\.?|ca\.?|circa|about|approx\.?|approximately)\s*(?=\d{4})", re.I)
_DECADE = re.compile(r"\b(\d{3}0)s\b")
_YEARS = re.compile(r"(?<!\d)(\d{4})(?!\d)")


def approx_date(source_date: str | None, estimated_age: int | None, born: int | None) -> dict:
    """The contract's `{"value", "precision", "from"}`: the source's date first, else the
    pre-check's age estimate plus the birth year, else unknown."""
    text = (source_date or "").strip()
    if text:
        decade = _DECADE.search(text)
        years = _YEARS.findall(text)
        if decade and (not years or years[0] == decade.group(1)):
            return {"value": int(decade.group(1)), "precision": "decade", "from": "source"}
        if years:
            circa = bool(_CIRCA.search(text)) or len(set(years)) > 1 or "?" in text
            return {"value": int(years[0]), "precision": "circa" if circa else "year",
                    "from": "source"}
    if estimated_age is not None and born is not None:
        return {"value": int(born) + int(estimated_age), "precision": "circa",
                "from": "estimate"}
    return {"value": None, "precision": "unknown", "from": "estimate"}


# --- small helpers -------------------------------------------------------------------------


def _teacher(db: Any, teacher_id: str) -> SimpleNamespace:
    row = db.execute("SELECT * FROM teachers WHERE teacher_id = ?", (teacher_id,)).fetchone()
    if row is None:
        raise KeyError(f"no teacher {teacher_id!r}")
    data = dict(row)
    for key in ("aliases", "key_works"):
        data[key] = json.loads(data.get(key) or "[]")
    data.setdefault("notes", None)
    return SimpleNamespace(**data)


def _png(image: np.ndarray) -> bytes:
    a = np.ascontiguousarray(image)
    buf = io.BytesIO()
    Image.fromarray(a, "L" if a.ndim == 2 else "RGB").save(buf, "PNG")
    return buf.getvalue()


def _decode(ctx: Any, data: bytes) -> Picture:
    try:
        return decode_image(bytes(data), ctx.settings.value("max_decode_megapixels"))
    except (ImageTooLargeError, OSError) as e:
        raise UnusablePhoto(f"the original can't be read: {e}") from None


def _download(ctx: Any, copy: Copy) -> bytes:
    """The copy's full original, fetched into a fresh scratch folder under the work folder (only
    publishing writes the archive), read, and the folder removed."""
    base = Path(ctx.paths.work_dir) / _SCRATCH
    make_folders(base)
    folder = Path(tempfile.mkdtemp(prefix="download-", dir=base))
    try:
        scratch = dataclasses.replace(ctx, store=ArchiveStore(folder))
        stored = download_original(scratch, copy, f"{copy.teacher_id}-0")
        return scratch.store.get(stored.rel_path)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _face_box_px(verdict_dict: dict, picture: Picture) -> list[float] | None:
    frac = verdict_dict.get("face_box_fraction")
    if not frac:
        return None
    w, h = picture.width, picture.height
    return [frac[0] * w, frac[1] * h, frac[2] * w, frac[3] * h]


def _stop_name(exc: BaseException) -> str:
    return next(name for kind, name in _STOPS.items() if isinstance(exc, kind))


# --- one draft -----------------------------------------------------------------------------


def _draft(ctx: Any, original: Any, opts: DraftOptions, picture: Picture) -> Draft:
    s = ctx.settings
    rgb = picture.rgb
    try:
        face = find_face(rgb, original.face_box, settings=s)
    except NoFaceError as e:
        raise UnusablePhoto(str(e)) from None
    if face.too_small:
        width = face.box[2] - face.box[0]
        raise DraftFailed(
            "face_too_small",
            f"the face is {width:.0f} px wide in the original, under min_face_px "
            f"({s.recipe['min_face_px']})",
        )
    try:  # the crop's geometry, checked before any copy is made
        working_region(grey(rgb), crop_transform(face, s), int(s.value("max_working_px")),
                       size_px=int(s.recipe["size_px"]))
    except ValueError as e:
        raise UnusablePhoto(f"no crop can be made: {e}") from None

    source = SimpleNamespace(
        rgb=rgb, face=face, sha256=hashlib.sha256(original.data).hexdigest(),
        teacher_id=original.teacher_id, run_id=original.run_id,
    )
    copy = make_copy(ctx, source, CopyOptions(
        attempt=opts.attempt, note=opts.note, damage=original.damage or "none",
        force_route=opts.force_route, previous_route=opts.previous_route,
    ))
    remake = opts.attempt >= 1 and opts.force_route is None
    if copy.mask is None or (remake and not copy.used):
        raise DraftFailed("no_copy", copy.reason or "no fresh copy could be made", copy=copy)
    if copy.limits is not None and not copy.limits.ok:
        raise DraftFailed("cutout", f"the cut-out breaks PIP-19's limits: "
                          f"{', '.join(copy.limits.failed)}", copy=copy)

    enhanced = copy.enhanced if (opts.blend and copy.used) else None
    rendered = render_portrait(
        PortraitInput(original=rgb, face=face, mask=copy.mask, enhanced=enhanced), s
    )
    if not rendered.limits.ok:
        raise DraftFailed("cutout", f"the cut-out breaks PIP-19's limits: "
                          f"{', '.join(rendered.limits.failed)}", copy=copy)

    generative = copy.route in ("edit_fallback", "cloud_edit")
    verdict = draft_check(ctx, rendered.images["white-1000"], original.data, DraftCheckOptions(
        note=opts.note, copy_model=copy.models.get("edit") if generative else None,
        attempt=opts.attempt, teacher_id=original.teacher_id, run_id=original.run_id,
    ))
    if not verdict.passed:
        raise DraftFailed("check", f"the draft check failed: {', '.join(verdict.failed)}",
                          verdict=verdict, copy=copy)

    kept = None
    if copy.enhanced is not None:
        kept = copy.enhanced.rgb
    elif copy.enhanced_png is not None:
        try:  # an unused copy is kept for the record; one that can't be read is left out
            kept = _decode(ctx, copy.enhanced_png).rgb
        except UnusablePhoto:
            kept = None
    return Draft(
        teacher_id=original.teacher_id,
        candidate_id=original.candidate_id,
        original=bytes(original.data),
        images=rendered.images,
        mask=copy.mask,
        enhanced=kept,
        enhanced_used=bool(rendered.blended),
        enhance_route=copy.route if kept is not None else "none",
        enhance_reason=copy.reason if kept is not None else (copy.reason or "no enhanced copy"),
        models={**copy.models, "check": verdict.model},
        cost_usd=float(copy.cost_usd),
        check_notes=verdict.notes,
        attempt=opts.attempt + 1,
        approx_date=original.approx_date,
        best_known={"value": bool(original.best_known), "from": "tool"},
        replaces=opts.replaces,
        replaces_waiting=opts.replaces_waiting,
        request_id=opts.request_id,
    )


def make_draft(ctx: Any, original: Any, opts: DraftOptions) -> Draft:
    """One draft from one downloaded original: face, copy, render, cut-out limits, draft check.
    Raises `DraftFailed` or `UnusablePhoto`; publishes nothing and writes no portrait row."""
    return _draft(ctx, original, opts, _decode(ctx, original.data))


def _sets_aside_at_once(failed: DraftFailed) -> bool:
    """A failure a new copy can't change (PIP-10): the face's size, the crop, or the cut-out
    when no enhanced copy was used."""
    if failed.kind in ("face_too_small", "no_copy"):
        return True
    if failed.kind == "check":
        return "crop" in (failed.verdict.failed if failed.verdict else [])
    if failed.kind == "cutout":
        return failed.copy is None or not failed.copy.used
    return False


# --- one teacher ---------------------------------------------------------------------------


class _TeacherRun:
    def __init__(self, ctx: Any, teacher: Any, run_id: int | None) -> None:
        self.ctx, self.teacher, self.run_id = ctx, teacher, run_id
        self.result = TeacherRunResult(teacher.teacher_id)

    def set_aside(self, photograph_id: str, candidate_id: str | None, reason: str) -> None:
        record_failure(self.ctx, photograph_id, candidate_id, reason, run_id=self.run_id)
        self.result.set_aside.append(photograph_id)

    # -- the pre-check ------------------------------------------------------------------------

    def precheck(self, copy: Copy) -> PrecheckVerdict:
        verdict = precheck(self.ctx, SimpleNamespace(
            preview=_png(copy.image), teacher_id=copy.teacher_id, run_id=self.run_id,
            width=copy.width, height=copy.height,
        ))
        self.result.prechecked += 1
        with self.ctx.db:
            self.ctx.db.execute(
                "UPDATE candidates SET precheck = ?, medium = ? WHERE candidate_id = ?",
                (json.dumps(verdict.as_dict()), verdict.medium, copy.candidate_id),
            )
        return verdict

    def passed(self, photos: list) -> list[_Choice]:
        """Pre-check each photograph's best copy, the next copy after heavy damage (PIP-21,
        SRC-07), at most MAX_PRECHECKED_PER_RUN in all; set aside the ones that fail."""
        def order(photo: Any) -> tuple:
            best = photo.copies[0]
            return (not photo.best_known, best.licence_tier,
                    -((best.width or 0) * (best.height or 0)))

        out: list[_Choice] = []
        for photo in sorted(photos, key=order):
            reasons: list[str] = []
            for copy in photo.copies:
                if self.result.prechecked >= MAX_PRECHECKED_PER_RUN:
                    return out
                verdict = self.precheck(copy)
                if verdict.passed:
                    out.append(self.choice(photo, copy, verdict))
                    break
                reasons = verdict.reasons
                if verdict.damage != "heavy":
                    break
            if not any(c.photograph_id == photo.photograph_id for c in out):
                why = "; ".join(reasons) or "the pre-check failed"
                self.set_aside(photo.photograph_id, copy.candidate_id, f"pre-check: {why}")
        return out

    def choice(self, photo: Any, copy: Copy, verdict: PrecheckVerdict) -> _Choice:
        row = self.ctx.db.execute(
            "SELECT date FROM candidates WHERE candidate_id = ?", (copy.candidate_id,)
        ).fetchone()
        return _Choice(
            photograph_id=photo.photograph_id,
            best_known=bool(photo.best_known),
            licence_tier=copy.licence_tier,
            damage=verdict.damage,
            pixels=(copy.width or 0) * (copy.height or 0),
            approx_date=approx_date(row[0] if row else None, verdict.estimated_age,
                                    self.teacher.born),
            copy=copy,
            verdict=verdict,
        )

    # -- drafting -----------------------------------------------------------------------------

    def draft(self, choice: _Choice) -> str | None:
        """Draft the chosen photograph, remake once if that can help, publish a pass; set it
        aside otherwise. The portrait id, or None."""
        copy = choice.copy
        try:
            data = _download(self.ctx, copy)
        except _DOWNLOAD_ERRORS as e:
            self.ctx.log.warning("original of %s not downloaded this run: %s",
                                 copy.candidate_id, e)
            return None
        except ValueError as e:  # download_original's own refusal (no link, an unknown format)
            self.ctx.log.warning("original of %s not stored: %s", copy.candidate_id, e)
            return None
        self.result.drafted += 1
        pid, cid = choice.photograph_id, copy.candidate_id
        try:
            picture = _decode(self.ctx, data)
            original = SimpleNamespace(
                data=data, teacher_id=copy.teacher_id, candidate_id=cid,
                face_box=_face_box_px(choice.verdict.as_dict(), picture),
                damage=choice.damage, run_id=self.run_id, approx_date=choice.approx_date,
                best_known=choice.best_known,
            )
            try:
                draft = _draft(self.ctx, original, DraftOptions(), picture)
            except DraftFailed as first:
                if _sets_aside_at_once(first):
                    self.set_aside(pid, cid, f"draft failed ({first.kind}): {first.reason}")
                    return None
                previous = first.copy.route if first.copy and first.copy.route in ROUTES else None
                try:
                    draft = _draft(self.ctx, original,
                                   DraftOptions(attempt=1, previous_route=previous), picture)
                except DraftFailed as second:
                    self.set_aside(pid, cid, f"two failed drafts: {first.reason}; "
                                   f"remake ({second.kind}): {second.reason}")
                    return None
        except UnusablePhoto as e:
            self.set_aside(pid, cid, f"unusable photograph: {e}")
            return None
        try:
            published = publish_portrait(self.ctx, draft)
        except RecordRefused as e:
            self.set_aside(pid, cid, str(e))
            return None
        self.result.published.append(published.portrait_id)
        return published.portrait_id

    # -- the whole -----------------------------------------------------------------------------

    def go(self) -> None:
        db, tid = self.ctx.db, self.teacher.teacher_id
        live = db.execute(
            "SELECT photograph_id, approx_date FROM portraits WHERE teacher_id = ?"
            f" AND status IN ({', '.join('?' * len(_LIVE))})", (tid, *_LIVE),
        ).fetchall()
        open_slots = MAX_PORTRAITS_PER_TEACHER - len(live)
        if open_slots <= 0:
            return
        taken = {r[0] for r in live}
        chosen = [SimpleNamespace(approx_date=json.loads(r[1] or "null") or {}) for r in live]

        photos = [p for p in gather_photographs(self.ctx, self.teacher)
                  if p.photograph_id not in taken]
        remaining = self.passed(photos)
        spread = int(self.ctx.settings.value("min_spread_years"))
        while open_slots > 0 and remaining and self.result.drafted < MAX_DRAFTED_PER_RUN:
            choice = pick_next(remaining, chosen, spread)
            remaining = [c for c in remaining if c is not choice]
            if self.draft(choice) is not None:
                chosen.append(choice)
                open_slots -= 1


def process_teacher(ctx: Any, teacher_id: str, *, run_id: int | None = None) -> TeacherRunResult:
    """Take one teacher from candidates to published portraits (PIP-21). A model stop
    (unavailable, a cap, the card's time, a second bad answer) ends the work cleanly: what was
    published stays, nothing is set aside for it, and `stopped_by` says why."""
    run = _TeacherRun(ctx, _teacher(ctx.db, teacher_id), run_id)
    try:
        run.go()
    except tuple(_STOPS) as e:
        run.result.stopped_by = _stop_name(e)
        run.result.stop_detail = str(e) or type(e).__name__
        ctx.log.warning("teacher %s stopped: %s: %s", teacher_id, run.result.stopped_by, e)
    return run.result


# --- one given copy (the library's requests, F-45) ------------------------------------------


def draft_original(ctx: Any, teacher_id: str, copy: Copy, opts: DraftOptions) -> DraftOutcome:
    """One draft from one given copy, published with `replaces` or `replaces_waiting` and
    `request_id` from `opts`. With a portrait to replace, the attempt is counted up from its
    own and the copy is a fresh one from the next route (PIP-10). Nothing is set aside."""
    teacher = _teacher(ctx.db, teacher_id)
    run_id = opts.run_id
    old = opts.replaces or opts.replaces_waiting
    if old is not None:
        record = portrait_record(ctx.db, old)["portrait"]
        route = (record.get("made_with") or {}).get("enhance_route")
        opts = dataclasses.replace(
            opts, attempt=int(record["attempt"]),
            previous_route=route if route in ROUTES else None,
        )
    row = ctx.db.execute(
        "SELECT precheck, date FROM candidates WHERE candidate_id = ?", (copy.candidate_id,)
    ).fetchone()
    pre = json.loads(row[0]) if row is not None and row[0] else None
    if pre is None:
        verdict = _TeacherRun(ctx, teacher, run_id).precheck(copy)
        if not verdict.passed:
            return DraftOutcome(None, "pre-check: " + "; ".join(verdict.reasons))
        pre = verdict.as_dict()
    best_known = bool(copy.best_known) or copy.matched_by == "wikidata_p18"
    try:
        data = _download(ctx, copy)
    except (*_DOWNLOAD_ERRORS, ValueError) as e:
        return DraftOutcome(None, f"the original couldn't be downloaded: {e}")
    try:
        picture = _decode(ctx, data)
        original = SimpleNamespace(
            data=data, teacher_id=teacher_id, candidate_id=copy.candidate_id,
            face_box=_face_box_px(pre, picture), damage=pre.get("damage") or "none",
            run_id=run_id,
            approx_date=approx_date(row[1] if row else None, pre.get("estimated_age"),
                                    teacher.born),
            best_known=best_known,
        )
        draft = _draft(ctx, original, opts, picture)
    except (DraftFailed, UnusablePhoto) as e:
        return DraftOutcome(None, str(e))
    try:
        published = publish_portrait(ctx, draft)
    except RecordRefused as e:
        return DraftOutcome(None, str(e))
    return DraftOutcome(published.portrait_id, None)
