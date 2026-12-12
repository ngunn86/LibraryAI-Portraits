"""The library's requests, worked by the run (IN-06): try again, another original, a pasted link.

`delivery/outbox.py` stores and checks each request and queues a priority `request` job;
`handle_request` does its work and ends it `done` (a new portrait, whose package carries the
request's id) or `refused` with one of the contract's codes. Each ending is one transaction: the
`requests` row and its `answered` entry in `changes`, which F-58 writes as the item's answer.
"""

from __future__ import annotations

import dataclasses
import hashlib
import io
import json
from dataclasses import dataclass, fields
from types import SimpleNamespace
from typing import Any

import cv2
import numpy as np
from PIL import Image

from portraits.db.store import utc_iso, write_transaction
from portraits.delivery.outbox import LIVE, REQUEST_KIND, REQUEST_PRIORITY, SETTLED, parse_link
from portraits.models.client import ModelAnswerInvalid, ModelUnavailable
from portraits.models.ledger import CapReached, TimeBudgetReached
from portraits.models.note_kind import NoteKindName, classify_note
from portraits.pipeline.failures import record_failure
from portraits.pipeline.portrait import write_record_json
from portraits.pipeline.teacher import (
    MAX_DRAFTED_PER_RUN,
    DraftOptions,
    DraftOutcome,
    draft_original,
)
from portraits.sources.candidates import Copy, gather_photographs
from portraits.sources.registry import FoundCandidate, load_sources
from portraits.sources.rights_log import NEVER_BLANK, RightsEntry, record_original

__all__ = ["RequestOutcome", "handle_request", "requeue_waiting_requests"]

_TIERS = {"tier1": 1, "tier2": 2}
_REPLACING = ("try_again", "try_link")  # the kinds whose new portrait can replace the named one
# Stops that leave the request for the next run (IN-06: "waits for the next run; it isn't
# refused"): the run requeues its job, or the next run's poll step queues it again.
_WAIT = (TimeBudgetReached, ModelUnavailable, ModelAnswerInvalid)


@dataclass
class RequestOutcome:
    """How a request ended. `stopped_by` is always None: the run reads it to know the job
    finished (a request stopped part-way raises instead)."""

    request_id: str
    status: str
    result_portrait_id: str | None = None
    refused_reason: str | None = None
    detail: str | None = None
    stopped_by: str | None = None


class _Refused(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


# --- the records ---------------------------------------------------------------------------


def _request(db: Any, request_id: str) -> Any:
    row = db.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
    if row is None:
        raise KeyError(f"no request {request_id!r}")
    return row


def _portrait(db: Any, portrait_id: str | None) -> Any:
    if portrait_id is None:
        return None
    return db.execute("SELECT * FROM portraits WHERE portrait_id = ?", (portrait_id,)).fetchone()


def _outcome(row: Any, detail: str | None = None) -> RequestOutcome:
    return RequestOutcome(row["request_id"], row["status"], row["result_portrait_id"],
                          row["refused_reason"], detail)


def _set_status(ctx: Any, request_id: str, status: str) -> None:
    with write_transaction(ctx.db):
        ctx.db.execute("UPDATE requests SET status = ?, updated = ? WHERE request_id = ?"
                       " AND status NOT IN ('done', 'refused', 'conflict')",
                       (status, utc_iso(ctx.clock.now()), request_id))


def _end(ctx: Any, row: Any, status: str, *, result: str | None = None,
         reason: str | None = None, detail: str | None = None,
         also: Any = None) -> RequestOutcome:
    """End the request and write its `answered` entry, in one transaction (with `also(now)`'s
    writes, for a remake's swap); a request already ended is left as it was."""
    rid = row["request_id"]
    now = utc_iso(ctx.clock.now())
    rewrite: list[str] = []
    with write_transaction(ctx.db):
        current = _request(ctx.db, rid)
        if current["status"] in SETTLED:
            return _outcome(current)
        payload = json.loads(current["payload"] or "{}")
        if detail:
            payload["detail"] = detail[:1000]
        ctx.db.execute(
            "UPDATE requests SET status = ?, result_portrait_id = ?, refused_reason = ?,"
            " payload = ?, updated = ? WHERE request_id = ?",
            (status, result, reason, json.dumps(payload, sort_keys=True, default=str), now, rid))
        ctx.db.execute(
            "INSERT INTO changes (kind, teacher_id, portrait_id, item_id, at)"
            " VALUES ('answered', ?, ?, ?, ?)", (row["teacher_id"], row["portrait_id"], rid, now))
        if also is not None:
            rewrite = also(now)
    for pid in rewrite:
        write_record_json(ctx, pid)
    ctx.log.info("request %s ended %s%s", rid, status, f" ({reason})" if reason else "")
    return RequestOutcome(rid, status, result, reason, detail)


def _refuse(ctx: Any, row: Any, code: str, detail: str) -> RequestOutcome:
    return _end(ctx, row, "refused", reason=code, detail=detail)


def _done(ctx: Any, row: Any, new_id: str) -> RequestOutcome:
    """`done` with the new portrait. A remake (`try_again`) or a pasted link (`try_link`) of a
    waiting portrait replaces it now (OUT-07). A link's portrait is published as a first
    draft, so its `replaces` or `replaces_waiting` is set here (ruling 2026-12-12); a remake's
    carries the library's corrections of the old one (PIP-18)."""
    new = _portrait(ctx.db, new_id)
    old = _portrait(ctx.db, row["portrait_id"]) if row["kind"] in _REPLACING else None
    link = _replace_opts(ctx, row) if row["kind"] == "try_link" else {}

    def swap(now: str) -> list[str]:
        if old is None:
            return []
        changed: list[str] = []
        carried = {}
        if link and not (new["replaces"] or new["replaces_waiting"]):
            carried = {"replaces": link.get("replaces"),
                       "replaces_waiting": link.get("replaces_waiting")}
        for column in ("approx_date", "best_known"):
            value = json.loads(old[column] or "null")
            if (row["kind"] == "try_again" and isinstance(value, dict)
                    and value.get("from") == "library"):
                carried[column] = old[column]
        if carried:
            sets = ", ".join(f"{k} = ?" for k in carried)
            ctx.db.execute(f"UPDATE portraits SET {sets}, updated = ? WHERE portrait_id = ?",
                           (*carried.values(), now, new_id))
            changed.append(new_id)
        waiting_one = carried.get("replaces_waiting", new["replaces_waiting"])
        if waiting_one == old["portrait_id"] and old["status"] == "waiting":
            ctx.db.execute("UPDATE portraits SET status = 'replaced', replaced_by = ?,"
                           " updated = ? WHERE portrait_id = ?",
                           (new_id, now, old["portrait_id"]))
            ctx.db.execute(
                "INSERT INTO portrait_events (portrait_id, event, detail, actor, at)"
                " VALUES (?, 'replaced', ?, 'tool', ?)",
                (old["portrait_id"], f"{row['request_id']}; replaced by {new_id}", now))
            changed.append(old["portrait_id"])
        return changed

    return _end(ctx, row, "done", result=new_id, also=swap)


def requeue_waiting_requests(ctx: Any) -> list[str]:
    """A `request` job for each `queued` request that has none waiting or running (a job a
    model stop failed, RUN-03); the ids queued."""
    rows = ctx.db.execute(
        "SELECT r.request_id FROM requests r WHERE r.status = 'queued' AND NOT EXISTS"
        " (SELECT 1 FROM jobs j WHERE j.kind = ? AND j.status IN ('queued', 'running')"
        "  AND json_extract(j.params, '$.request_id') = r.request_id)"
        " ORDER BY r.received_at, r.request_id", (REQUEST_KIND,)).fetchall()
    ids = [r[0] for r in rows]
    if ids:
        now = utc_iso(ctx.clock.now())
        with write_transaction(ctx.db):
            ctx.db.executemany(
                "INSERT INTO jobs (kind, params, priority, status, created)"
                " VALUES (?, ?, ?, 'queued', ?)",
                [(REQUEST_KIND, json.dumps({"request_id": i}, sort_keys=True), REQUEST_PRIORITY,
                  now) for i in ids])
    return ids


# --- drafting ------------------------------------------------------------------------------


def _code(reason: str | None) -> str:
    """The refusal code for F-23's `DraftOutcome.reason`."""
    text = reason or ""
    if text.startswith("pre-check:"):
        return "precheck_failed"
    if text.startswith("the original couldn't be downloaded"):
        return "no_candidates"
    return "draft_failed"


def _draft(ctx: Any, teacher_id: str, copy: Copy, opts: DraftOptions) -> DraftOutcome:
    """F-23's `draft_original`, remade once when the first draft fails its check or the
    cut-out's limits (PIP-10); a remake of a portrait already counts as the second draft."""
    outcome = draft_original(ctx, teacher_id, copy, opts)
    remakeable = (outcome.reason or "").startswith(("check:", "cutout:"))
    if outcome.portrait_id or not remakeable or opts.replaces or opts.replaces_waiting:
        return outcome
    return draft_original(ctx, teacher_id, copy, dataclasses.replace(opts, attempt=1))


def _decode_preview(ctx: Any, data: bytes) -> np.ndarray:
    """The preview as F-11 holds it: grey or RGB, at most `preview_px` on the long side."""
    max_px = int(ctx.settings.value("preview_px"))
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("L") if im.mode in ("1", "L", "I;16", "I") else im.convert("RGB")
        a = np.asarray(im, dtype=np.uint8)
    h, w = a.shape[:2]
    if max(h, w) > max_px:
        s = max_px / max(h, w)
        size = (max(1, round(w * s)), max(1, round(h * s)))
        a = cv2.resize(np.ascontiguousarray(a), size, interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(a)


def _preview(ctx: Any, url: str | None) -> tuple[np.ndarray, str] | None:
    """The preview and its SHA-256, or None when it can't be had."""
    if not url:
        return None
    try:
        resp = ctx.http.get(url)
        if not resp.ok:
            return None
        return _decode_preview(ctx, resp.body), hashlib.sha256(resp.body).hexdigest()
    except Exception as e:  # noqa: BLE001 - a preview that can't be had: nothing to draft
        ctx.log.warning("preview %s not read: %s", url, type(e).__name__)
        return None


def _copy(ctx: Any, candidate_id: str, *, best_known: bool = False) -> Copy:
    """F-11's `Copy` of a candidate already in the rights log. Its preview is fetched only
    when no pre-check is stored for it (draft_original pre-checks only then)."""
    row = ctx.db.execute("SELECT * FROM candidates WHERE candidate_id = ?",
                         (candidate_id,)).fetchone()
    if row is None:
        raise _Refused("no_candidates", f"no candidate {candidate_id}")
    image = np.zeros((1, 1), np.uint8)
    if row["precheck"] is None:
        got = _preview(ctx, row["preview_url"])
        if got is None:
            raise _Refused("no_candidates", f"the preview of {candidate_id} can't be read")
        image = got[0]
    return Copy(
        candidate_id=candidate_id, teacher_id=row["teacher_id"], source=row["source"],
        source_id=row["source_id"], matched_by=row["matched_by"],
        licence_tier=row["licence_tier"] or _TIERS.get(row["verdict"], 2),
        width=row["width"], height=row["height"], file_url=row["file_url"],
        preview_url=row["preview_url"], preview_sha256=row["preview_sha256"] or "",
        image=image, best_known=best_known,
    )


def _replace_opts(ctx: Any, row: Any) -> dict:
    """`replaces_waiting` for a waiting portrait, `replaces` for an approved one."""
    p = _portrait(ctx.db, row["portrait_id"])
    if p is None or p["status"] not in LIVE:
        return {}
    return {"replaces_waiting" if p["status"] == "waiting" else "replaces": p["portrait_id"]}


def _ended(ctx: Any, row: Any, outcome: DraftOutcome) -> RequestOutcome:
    if outcome.portrait_id:
        return _done(ctx, row, outcome.portrait_id)
    raise _Refused(_code(outcome.reason), outcome.reason or "no draft passed")


# --- the three kinds -------------------------------------------------------------------------


def _try_again(ctx: Any, row: Any, run_id: int | None) -> RequestOutcome:
    old = _portrait(ctx.db, row["portrait_id"])
    if old is None or old["status"] not in LIVE:
        status = "gone" if old is None else old["status"]
        return _end(ctx, row, "conflict", detail=f"the portrait is {status} now")
    note = (row["note"] or "").strip() or None
    kind = classify_note(ctx, note, run_id=run_id, teacher_id=row["teacher_id"]).kind
    if kind == NoteKindName.CROP:
        raise _Refused("crop_note", "a note about the crop can't change one portrait under one"
                       " recipe (STY-05); ask for another_original")
    if kind == NoteKindName.OUTLINE:
        raise _Refused("outline_note", "a note about the outline can't change one portrait"
                       " under one recipe (STY-05); ask for another_original")
    best = json.loads(old["best_known"] or "null") or {}
    copy = _copy(ctx, old["candidate_id"], best_known=bool(best.get("value")))
    opts = DraftOptions(note=note, request_id=row["request_id"], run_id=run_id,
                        **_replace_opts(ctx, row))
    return _ended(ctx, row, draft_original(ctx, row["teacher_id"], copy, opts))


def _teacher(db: Any, teacher_id: str) -> SimpleNamespace:
    row = db.execute("SELECT * FROM teachers WHERE teacher_id = ?", (teacher_id,)).fetchone()
    if row is None:
        raise _Refused("no_candidates", f"no teacher {teacher_id}")
    data = dict(row)
    for key in ("aliases", "key_works"):
        data[key] = json.loads(data.get(key) or "[]")
    data.setdefault("notes", None)
    return SimpleNamespace(**data)


def _another_original(ctx: Any, row: Any, run_id: int | None) -> RequestOutcome:
    """The portrait was turned down when the item was applied; fill its slot from the next
    photograph: the best one not set aside and not already used, each tried in turn."""
    tid, rid = row["teacher_id"], row["request_id"]
    taken = {r[0] for r in ctx.db.execute(
        "SELECT photograph_id FROM portraits WHERE teacher_id = ? AND status IN (?, ?)",
        (tid, *LIVE))}
    photos = [p for p in gather_photographs(ctx, _teacher(ctx.db, tid))
              if p.photograph_id not in taken]
    if not photos:
        raise _Refused("no_candidates", "no other photograph of the teacher is left to try")
    photos.sort(key=lambda p: (not p.best_known, p.copies[0].licence_tier,
                               -((p.copies[0].width or 0) * (p.copies[0].height or 0))))
    codes: list[str] = []
    for photo in photos[:MAX_DRAFTED_PER_RUN]:
        copy = photo.copies[0]
        outcome = _draft(ctx, tid, copy, DraftOptions(request_id=rid, run_id=run_id))
        if outcome.portrait_id:
            return _done(ctx, row, outcome.portrait_id)
        code = _code(outcome.reason)
        codes.append(code)
        if code != "no_candidates":  # PIP-11: a photograph that failed isn't tried again
            record_failure(ctx, photo.photograph_id, copy.candidate_id,
                           f"{rid}: {outcome.reason}", run_id=run_id)
    if codes and all(c == "precheck_failed" for c in codes):
        raise _Refused("precheck_failed", "every photograph tried failed its pre-check")
    if "draft_failed" in codes:
        raise _Refused("draft_failed", "no draft of the photographs tried passed")
    if "precheck_failed" in codes:
        raise _Refused("no_candidates", "the photographs tried failed their pre-check or"
                       " couldn't be downloaded")
    raise _Refused("no_candidates", "no photograph could be downloaded")


def _entry(teacher_id: str, cand: FoundCandidate, ctx: Any, **extra: Any) -> RightsEntry:
    """The candidate's rights-log entry (SRC-12), its facts named as the log's."""
    shared = {f.name for f in fields(RightsEntry)} & {f.name for f in fields(FoundCandidate)}
    facts = {k: getattr(cand, k) for k in shared - {"rights_evidence", "raw_record", "verdict"}}
    return RightsEntry(
        **facts, teacher_id=teacher_id, verdict=cand.verdict or "refused",
        seen_at=ctx.clock.now(),
        rights_evidence=None if cand.rights_evidence is None else str(cand.rights_evidence),
        raw_record=cand.raw_record or None, **extra,
    )


def _photograph(ctx: Any, teacher_id: str, candidate_id: str) -> str:
    """The candidate's photograph: the one it already has, else the teacher's next
    `<teacher_id>-ph<N>`."""
    db = ctx.db
    with write_transaction(db):
        have = db.execute("SELECT photograph_id FROM candidates WHERE candidate_id = ?",
                          (candidate_id,)).fetchone()
        if have is not None and have[0]:
            return have[0]
        prefix = f"{teacher_id}-ph"
        numbers = [int(r[0][len(prefix):]) for r in db.execute(
            "SELECT photograph_id FROM photographs WHERE teacher_id = ?", (teacher_id,))
            if r[0].startswith(prefix) and r[0][len(prefix):].isdigit()]
        pid = f"{prefix}{max(numbers, default=0) + 1}"
        db.execute("INSERT INTO photographs (photograph_id, teacher_id, created) VALUES (?, ?, ?)",
                   (pid, teacher_id, utc_iso(ctx.clock.now())))
        db.execute("UPDATE candidates SET photograph_id = ? WHERE candidate_id = ?",
                   (pid, candidate_id))
    return pid


def _try_link(ctx: Any, row: Any, run_id: int | None) -> RequestOutcome:
    """The pasted link's file, fetched by its id from its own source (F-09's registry), as the
    owner's match (SRC-04)."""
    tid, link = row["teacher_id"], row["link"]
    parsed = parse_link(link)
    if parsed is None:
        raise _Refused("bad_link", "the link is in none of SRC-04's forms")
    source_name, item_id = parsed
    source = next((s for s in load_sources() if s.name == source_name), None)
    if source is None:
        raise _Refused("no_candidates", f"{source_name} isn't a registered source")
    try:
        cand = source.fetch_by_id(ctx.http, item_id)
    except (*_WAIT, CapReached):
        raise
    except Exception as e:  # noqa: BLE001 - an adapter that can't fetch the id: refused (ruled)
        ctx.log.warning("request %s: %s couldn't fetch %s: %s", row["request_id"], source_name,
                        item_id, type(e).__name__)
        cand = None
    if cand is None:
        raise _Refused("no_candidates", f"{source_name} has nothing for {item_id}")
    cand = dataclasses.replace(cand, matched_by="owner_link", matched_to=cand.matched_to or link,
                               match_evidence=cand.match_evidence or f"owner's link: {link}")
    if cand.verdict == "held":
        record_original(ctx.db, _entry(tid, cand, ctx))
        raise _Refused("licence_held", cand.verdict_reason or "the licence is held for review")
    complete = all(str(getattr(cand, k) or "").strip() for k in NEVER_BLANK)
    if not cand.is_candidate or not complete:
        record_original(ctx.db, _entry(tid, cand, ctx))
        raise _Refused("licence_refused", cand.verdict_reason or "the licence doesn't pass")
    got = _preview(ctx, cand.preview_url)
    stored = record_original(ctx.db, _entry(tid, cand, ctx,
                                            preview_sha256=got[1] if got else None))
    if got is None:
        raise _Refused("no_candidates", "the file's preview can't be read")
    image, digest = got
    photo = _photograph(ctx, tid, stored.candidate_id)
    aside = ctx.db.execute("SELECT set_aside_reason FROM photographs WHERE photograph_id = ?",
                           (photo,)).fetchone()[0]
    if aside is not None:
        raise _Refused("no_candidates", f"the photograph was set aside: {aside}")
    copy = Copy(
        candidate_id=stored.candidate_id, teacher_id=tid, source=cand.source,
        source_id=cand.source_id, matched_by=cand.matched_by,
        licence_tier=_TIERS[cand.verdict], width=cand.width, height=cand.height,
        file_url=cand.file_url, preview_url=cand.preview_url, preview_sha256=digest,
        image=image,
    )
    # a first draft of a new photograph: `replaces` is set when it's done, not here, since
    # draft_original would treat it as a remake (the old attempt count and the next route)
    outcome = _draft(ctx, tid, copy, DraftOptions(request_id=row["request_id"], run_id=run_id))
    if not outcome.portrait_id and _code(outcome.reason) != "no_candidates":
        record_failure(ctx, photo, copy.candidate_id, f"{row['request_id']}: {outcome.reason}",
                       run_id=run_id)
    return _ended(ctx, row, outcome)


_KINDS = {"try_again": _try_again, "another_original": _another_original, "try_link": _try_link}


# --- one request -----------------------------------------------------------------------------


def handle_request(ctx: Any, request_id: str) -> RequestOutcome:
    """Do one queued request's work and end it `done` or `refused`, with its answer (IN-06).
    A request already ended is left as it is; one whose portrait was published before a stop
    is ended `done` with it. A cap reached while drafting refuses it (`cap_reached`); the time
    budget, a stop, a model server that doesn't answer or a second bad answer put it back to
    `queued` for the next run (the exception goes on up, for the run). Any other error leaves
    it `working`, its job failed, for the status to show."""
    db = ctx.db
    row = _request(db, request_id)
    if row["status"] in SETTLED:
        return _outcome(row)
    made = db.execute("SELECT portrait_id FROM portraits WHERE request_id = ? AND status NOT IN"
                      " ('making', 'failed') ORDER BY created DESC, portrait_id DESC LIMIT 1",
                      (request_id,)).fetchone()
    if made is not None:
        return _done(ctx, row, made[0])
    run_id = getattr(ctx, "run_id", None)
    _set_status(ctx, request_id, "working")
    try:
        return _KINDS[row["kind"]](ctx, row, run_id)
    except _Refused as r:
        return _refuse(ctx, row, r.code, r.detail)
    except CapReached as e:
        return _refuse(ctx, row, "cap_reached", str(e))
    except _WAIT:
        _set_status(ctx, request_id, "queued")  # waits for the next run
        raise
