"""One teacher end to end (PIP-21): pre-check, choose, download, draft, publish, set aside; on
later runs, the offers of F-48 (PIP-17): better copies, comebacks and full slots."""

from __future__ import annotations

import copy as copy_module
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

from portraits.db.store import utc_iso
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
from portraits.pipeline.offers import (
    Offer,
    better_copy_offers,
    full_slots_offer,
    join_set_aside_matches,
    slots_taken,
)
from portraits.pipeline.portrait import (
    Draft,
    RecordRefused,
    portrait_record,
    publish_portrait,
    write_record_json,
)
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
    "draft_next_photograph",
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
    used by `draft_original` only: `first_draft` publishes a portrait that replaces another as a
    first draft, not a remake (a `try_link`); `approx_date` and `best_known` are the library's
    corrections to carry (PIP-18), set on the draft before it's published (Neon 5.11)."""

    attempt: int = 0
    note: str | None = None
    force_route: str | None = None
    blend: bool = True
    previous_route: str | None = None
    replaces: str | None = None
    replaces_waiting: str | None = None
    request_id: str | None = None
    run_id: int | None = None  # draft_original's run, for its model calls and time ledger
    first_draft: bool = False
    approx_date: dict | None = None
    best_known: dict | None = None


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
    """A photograph that passed its pre-check, as `choose` reads it, with what drafting needs.
    `pre` is the pre-check (`PrecheckVerdict.as_dict()`). An offer (F-48) sets `replaces` or
    `replaces_waiting`, the library's corrected `best_known_record`, and `keep_photograph`: a
    failed draft then marks only its copy, never the photograph, which keeps its portraits."""

    photograph_id: str
    best_known: bool
    licence_tier: int
    damage: str
    pixels: int
    approx_date: dict
    copy: Copy
    pre: dict
    replaces: str | None = None
    replaces_waiting: str | None = None
    best_known_record: dict | None = None
    keep_photograph: bool = False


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


class _Meter:
    """`ctx.models`, adding up the dollars of the answers it hands back (a cache hit costs
    nothing), so a portrait's `cost_usd` counts its cloud checks (Neon 5.18)."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.dollars = 0.0

    def _count(self, answer: Any) -> Any:
        if not getattr(answer, "cache_hit", False):
            self.dollars += float(getattr(answer, "cost_usd", 0.0) or 0.0)
        return answer

    def call_json(self, request: Any) -> Any:
        return self._count(self.inner.call_json(request))

    def call_image(self, request: Any) -> Any:
        return self._count(self.inner.call_image(request))

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


def _metered(ctx: Any) -> tuple[Any, _Meter]:
    """A shallow twin of the context whose models are metered."""
    meter = _Meter(ctx.models)
    twin = copy_module.copy(ctx)
    twin.models = meter
    return twin, meter


def _precheck_failed(pre: dict) -> bool:
    passed = pre.get("passed")
    return pre.get("verdict") == "fail" if passed is None else not passed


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
    check_ctx, meter = _metered(ctx)
    check_opts = DraftCheckOptions(
        note=opts.note, copy_model=copy.models.get("edit") if generative else None,
        attempt=opts.attempt, teacher_id=original.teacher_id, run_id=original.run_id,
    )
    verdict = draft_check(check_ctx, rendered.images["white-1000"], original.data, check_opts)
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
        # the copy's pre-check, its enhanced copy and its draft check (Neon 5.18)
        cost_usd=float(getattr(original, "precheck_cost", 0.0) or 0.0) + float(copy.cost_usd)
        + meter.dollars,
        check_notes=verdict.notes,
        attempt=opts.attempt + 1,
        approx_date=original.approx_date,
        best_known=getattr(original, "best_known_record", None)
        or {"value": bool(original.best_known), "from": "tool"},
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
    def __init__(self, ctx: Any, teacher: Any, run_id: int | None,
                 request_id: str | None = None) -> None:
        self.ctx, self.teacher, self.run_id = ctx, teacher, run_id
        self.request_id = request_id  # an `another_original`'s, carried by its drafts
        self.result = TeacherRunResult(teacher.teacher_id)
        self.precheck_costs: dict[str, float] = {}  # by candidate, this run's pre-checks
        self.failures: list[str] = []  # why each photograph tried didn't give a portrait

    def set_aside(self, photograph_id: str, candidate_id: str | None, reason: str) -> None:
        if self.request_id is not None:
            reason = f"{self.request_id}: {reason}"
        record_failure(self.ctx, photograph_id, candidate_id, reason, run_id=self.run_id)
        self.result.set_aside.append(photograph_id)

    def fail(self, choice: _Choice, reason: str) -> None:
        """A failed draft: the photograph set aside, or for a better copy only the copy."""
        self.failures.append(reason)
        if not choice.keep_photograph:
            self.set_aside(choice.photograph_id, choice.copy.candidate_id, reason)
            return
        with self.ctx.db:
            self.ctx.db.execute(
                "UPDATE candidates SET outcome = 'set_aside', outcome_reason = ?"
                " WHERE candidate_id = ?", (reason, choice.copy.candidate_id))

    # -- the pre-check ------------------------------------------------------------------------

    def precheck(self, copy: Copy) -> PrecheckVerdict:
        metered, meter = _metered(self.ctx)
        verdict = precheck(metered, SimpleNamespace(
            preview=_png(copy.image), teacher_id=copy.teacher_id, run_id=self.run_id,
            width=copy.width, height=copy.height,
        ))
        self.result.prechecked += 1
        self.precheck_costs[copy.candidate_id] = meter.dollars
        with self.ctx.db:
            self.ctx.db.execute(
                "UPDATE candidates SET precheck = ?, medium = ? WHERE candidate_id = ?",
                (json.dumps(verdict.as_dict()), verdict.medium, copy.candidate_id),
            )
        return verdict

    def offer_precheck(self, copy: Copy) -> dict | None:
        """An offer's pre-check (F-48), counted toward MAX_PRECHECKED_PER_RUN; None past it."""
        if self.result.prechecked >= MAX_PRECHECKED_PER_RUN:
            return None
        return self.precheck(copy).as_dict()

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
                self.failures.append(f"pre-check: {why}")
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
            pre=verdict.as_dict(),
        )

    def offer_choice(self, offer: Offer) -> _Choice:
        """An offer as a choice: its date the library's correction, else the copy's own."""
        pre = offer.precheck or {}
        row = self.ctx.db.execute(
            "SELECT date FROM candidates WHERE candidate_id = ?", (offer.copy.candidate_id,)
        ).fetchone()
        date = offer.approx_date or approx_date(row[0] if row else None,
                                                pre.get("estimated_age"), self.teacher.born)
        copy = offer.copy
        return _Choice(
            photograph_id=offer.photograph_id,
            best_known=bool(copy.best_known) or copy.matched_by == "wikidata_p18",
            licence_tier=copy.licence_tier,
            damage=pre.get("damage") or "light",
            pixels=(copy.width or 0) * (copy.height or 0),
            approx_date=date,
            copy=copy,
            pre=pre,
            replaces=offer.replaces,
            replaces_waiting=offer.replaces_waiting,
            best_known_record=offer.best_known,
            keep_photograph=offer.kind != "full_slots",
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
            self.failures.append(f"the original couldn't be downloaded: {e}")
            return None
        except ValueError as e:  # download_original's own refusal (no link, an unknown format)
            self.ctx.log.warning("original of %s not stored: %s", copy.candidate_id, e)
            self.failures.append(f"the original couldn't be downloaded: {e}")
            return None
        self.result.drafted += 1
        cid = copy.candidate_id
        try:
            picture = _decode(self.ctx, data)
            original = SimpleNamespace(
                data=data, teacher_id=copy.teacher_id, candidate_id=cid,
                face_box=_face_box_px(choice.pre, picture),
                damage=choice.damage, run_id=self.run_id, approx_date=choice.approx_date,
                best_known=choice.best_known, best_known_record=choice.best_known_record,
                precheck_cost=self.precheck_costs.get(cid, 0.0),
            )
            marks = {"replaces": choice.replaces, "replaces_waiting": choice.replaces_waiting,
                     "request_id": self.request_id}
            try:
                draft = _draft(self.ctx, original, DraftOptions(**marks), picture)
            except DraftFailed as first:
                if _sets_aside_at_once(first):
                    self.fail(choice, f"draft failed ({first.kind}): {first.reason}")
                    return None
                previous = first.copy.route if first.copy and first.copy.route in ROUTES else None
                try:
                    draft = _draft(self.ctx, original, DraftOptions(
                        attempt=1, previous_route=previous, **marks), picture)
                except DraftFailed as second:
                    self.fail(choice, f"two failed drafts: {first.reason}; "
                              f"remake ({second.kind}): {second.reason}")
                    return None
        except UnusablePhoto as e:
            self.fail(choice, f"unusable photograph: {e}")
            return None
        try:
            published = publish_portrait(self.ctx, draft)
        except RecordRefused as e:
            self.fail(choice, str(e))
            return None
        self.result.published.append(published.portrait_id)
        if choice.replaces_waiting is not None:
            _mark_replaced(self.ctx, choice.replaces_waiting, published.portrait_id)
        return published.portrait_id

    # -- the whole -----------------------------------------------------------------------------

    def go(self) -> None:
        ctx, db, tid = self.ctx, self.ctx.db, self.teacher.teacher_id
        _finish_replacements(ctx, tid)
        since = utc_iso(ctx.clock.now())
        gathered = gather_photographs(ctx, self.teacher, run_id=self.run_id)
        gathered = join_set_aside_matches(ctx, self.teacher, gathered, since=since,
                                          run_id=self.run_id)

        # F-48: better copies of live portraits first (they take no new slot), then comebacks
        offers = better_copy_offers(ctx, self.teacher, gathered, run_id=self.run_id,
                                    precheck_copy=self.offer_precheck)
        for offer in offers:
            if offer.replaces is None and offer.replaces_waiting is None:
                continue
            if self.result.drafted >= MAX_DRAFTED_PER_RUN:
                return
            self.draft(self.offer_choice(offer))
        comebacks = [self.offer_choice(o) for o in offers
                     if o.replaces is None and o.replaces_waiting is None]

        open_slots = MAX_PORTRAITS_PER_TEACHER - slots_taken(db, tid)
        if open_slots <= 0:
            if self.result.drafted < MAX_DRAFTED_PER_RUN:  # a full teacher, queued (PIP-17)
                offer = full_slots_offer(ctx, self.teacher, gathered, run_id=self.run_id,
                                         precheck_copy=self.offer_precheck)
                if offer is not None:
                    self.draft(self.offer_choice(offer))
            return
        taken, chosen = _live(db, tid)
        photos = [p for p in gathered if p.photograph_id not in taken]
        remaining = self.passed(photos) + comebacks
        spread = int(self.ctx.settings.value("min_spread_years"))
        while open_slots > 0 and remaining and self.result.drafted < MAX_DRAFTED_PER_RUN:
            choice = pick_next(remaining, chosen, spread)
            remaining = [c for c in remaining if c is not choice]
            if self.draft(choice) is not None:
                chosen.append(choice)
                open_slots -= 1


    def fill_one(self, photos: list) -> str | None:
        """One open slot from `photos` (an `another_original`, Neon 5.17): pre-checked as a run
        does them, chosen by PIP-16's date spread with the live portraits counting, each drafted
        in turn until one is published."""
        taken, chosen = _live(self.ctx.db, self.teacher.teacher_id)
        remaining = self.passed([p for p in photos if p.photograph_id not in taken])
        spread = int(self.ctx.settings.value("min_spread_years"))
        while remaining and self.result.drafted < MAX_DRAFTED_PER_RUN:
            choice = pick_next(remaining, chosen, spread)
            remaining = [c for c in remaining if c is not choice]
            portrait_id = self.draft(choice)
            if portrait_id is not None:
                return portrait_id
        return None


def _live(db: Any, teacher_id: str) -> tuple[set[str], list[SimpleNamespace]]:
    """The live portraits' photographs, and their dates as `pick_next` reads them."""
    live = db.execute(
        "SELECT photograph_id, approx_date FROM portraits WHERE teacher_id = ?"
        f" AND status IN ({', '.join('?' * len(_LIVE))})", (teacher_id, *_LIVE),
    ).fetchall()
    return ({r[0] for r in live},
            [SimpleNamespace(approx_date=json.loads(r[1] or "null") or {}) for r in live])


def _mark_replaced(ctx: Any, old: str, new: str) -> None:
    """OUT-07: the waiting portrait `old` becomes `replaced` by `new`, keeping its files; its
    history and `record.json` say so."""
    now = utc_iso(ctx.clock.now())
    with ctx.db:
        done = ctx.db.execute(
            "UPDATE portraits SET status = 'replaced', replaced_by = ?, updated = ?"
            " WHERE portrait_id = ? AND status = 'waiting'", (new, now, old)).rowcount
        if done:
            ctx.db.execute(
                "INSERT INTO portrait_events (portrait_id, event, detail, actor, at)"
                " VALUES (?, 'replaced', ?, 'tool', ?)",
                (old, f"replaced by {new}, a newer draft of the same photograph", now))
    if done:
        write_record_json(ctx, old)


def _finish_replacements(ctx: Any, teacher_id: str) -> None:
    """A stop between publishing a replacement and marking the waiting one it replaces is
    finished on the next run."""
    for new, old in ctx.db.execute(
        "SELECT portrait_id, replaces_waiting FROM portraits WHERE teacher_id = ?"
        " AND replaces_waiting IS NOT NULL AND status IN ('waiting', 'approved')",
        (teacher_id,),
    ).fetchall():
        _mark_replaced(ctx, old, new)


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
    """One draft from one given copy, published with `replaces` or `replaces_waiting`,
    `request_id` and the library's corrections from `opts`. With a portrait to replace (and not
    `first_draft`), the attempt is counted up from its own and the copy is a fresh one from the
    next route (PIP-10). A stored failed pre-check is honoured (Neon 5.11). Nothing is set
    aside."""
    teacher = _teacher(ctx.db, teacher_id)
    run_id = opts.run_id
    old = opts.replaces or opts.replaces_waiting
    if old is not None and not opts.first_draft:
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
    precheck_cost = 0.0
    if pre is None:
        run = _TeacherRun(ctx, teacher, run_id)
        verdict = run.precheck(copy)
        if not verdict.passed:
            return DraftOutcome(None, "pre-check: " + "; ".join(verdict.reasons))
        pre = verdict.as_dict()
        precheck_cost = run.precheck_costs.get(copy.candidate_id, 0.0)
    elif _precheck_failed(pre):
        return DraftOutcome(None, "pre-check: " + "; ".join(pre.get("reasons") or ["failed"]))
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
            approx_date=opts.approx_date or approx_date(
                row[1] if row else None, pre.get("estimated_age"), teacher.born),
            best_known=best_known, best_known_record=opts.best_known,
            precheck_cost=precheck_cost,
        )
        draft = _draft(ctx, original, opts, picture)
    except (DraftFailed, UnusablePhoto) as e:
        return DraftOutcome(None, str(e))
    try:
        published = publish_portrait(ctx, draft)
    except RecordRefused as e:
        return DraftOutcome(None, str(e))
    return DraftOutcome(published.portrait_id, None)


def draft_next_photograph(ctx: Any, teacher_id: str, photos: list, *, run_id: int | None = None,
                          request_id: str | None = None) -> tuple[str | None, list[str]]:
    """Fill one open slot from `photos` (an `another_original`, Neon 5.17), as a run does:
    the next copy pre-checked after heavy damage, PIP-16's date spread, a remake when it can
    help, a photograph that fails set aside. The new portrait's id (carrying `request_id`), or
    None; and why each photograph tried didn't give one (a pre-check's reasons start
    "pre-check:", a download's "the original couldn't be downloaded")."""
    run = _TeacherRun(ctx, _teacher(ctx.db, teacher_id), run_id, request_id=request_id)
    return run.fill_one(photos), run.failures
