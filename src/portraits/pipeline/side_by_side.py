"""The side-by-side (AC-07): each model step run locally and in the cloud on the same inputs,
compared by code, with a verdict per step; spends only the `side_by_side` budget."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

from portraits.config import Settings
from portraits.db.store import utc_iso
from portraits.files import trial_path
from portraits.models.client import ModelAnswerInvalid, make_model_client
from portraits.models.draft_check import DraftCheckOptions, draft_check
from portraits.models.note_kind import classify_note
from portraits.models.same_photo_check import same_photo_check
from portraits.pipeline.board import RESULT, on_page_png, page_rgb, write_board, write_json
from portraits.pipeline.run import run_lock
from portraits.pipeline.trial import (
    STOPS,
    UNREADABLE,
    Budgeted,
    DraftTry,
    Fetched,
    Fetcher,
    TrialOptions,
    TrialSession,
    end_run,
    failed_draft_image,
    latest_survey_report,
    ledger_mark,
    ledger_since,
    on_card_session,
    original_for,
    precheck_item,
    preview_array,
    score_of,
    sha256_hex,
    start_run,
    stop_name,
    try_draft,
    with_models,
)
from portraits.pipeline.trial_set import TrialItem, load_examples, pick_trial_set

__all__ = ["SAMPLE_NOTES", "STEPS", "SideBySideResult", "run_side_by_side"]

STEPS = ("precheck", "same_photo", "draft_check", "note_kind", "enhance")
CHECKS = STEPS[:4]
# fixed sample notes for note kind, one per kind the model can name (one line each)
SAMPLE_NOTES = (
    "The face looks too smooth and waxy; keep the grain of the old photograph.",
    "Crop a little lower so the shoulders show, and leave more room above the head.",
    "The white outline is too thick around the hair.",
    "Please try again.",
)
DEFAULT_COUNT = 30  # AC-07: about 30 portraits per step
BUDGET = "side_by_side"
KIND = "side_by_side"
CLOUD_BETTER = 1.10  # AC-07: the cloud's mean score more than 10% higher
CLOUD_ONLY_PASSES = 3  # AC-07: or at least 3 items only the cloud passes


@dataclass(frozen=True)
class SideBySideResult:
    trial_run_id: str
    stopped_by: str | None
    steps: dict
    compared: bool = True
    kind: str = KIND
    result_json: Path | None = None
    board_json: Path | None = None


def _check_summary(items: list[dict]) -> dict:
    """AC-07's rule for a check: local when it agrees on at least 27 of 30 (0.9), or when
    nothing was compared; else cloud."""
    n = len(items)
    agreed = sum(1 for i in items if i["agree"])
    local = n == 0 or agreed * 10 >= n * 9
    return {"items": items, "compared": n, "agreed": agreed,
            "agreement": agreed / n if n else None, "verdict": "local" if local else "cloud"}


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _enhance_summary(items: list[dict]) -> dict:
    """AC-07's rule for the enhance: local unless the cloud's mean score is more than 10% above
    the local chain's, or the cloud's draft passes where the local one fails 3 times or more."""
    local_mean = _mean([float(i["local"]["score"]) for i in items])
    cloud_mean = _mean([float(i["cloud"]["score"]) for i in items])
    cloud_only = sum(1 for i in items if i["cloud"]["passed"] and not i["local"]["passed"])
    better = (local_mean is not None and cloud_mean is not None
              and cloud_mean > local_mean * CLOUD_BETTER)
    verdict = "cloud" if better or cloud_only >= CLOUD_ONLY_PASSES else "local"
    return {"items": items, "local_mean": local_mean, "cloud_mean": cloud_mean,
            "cloud_only_passes": cloud_only, "verdict": verdict}


def _summaries(found: dict[str, list[dict]], *, stopped: bool = False) -> dict:
    """Every step's summary; a stopped run's verdicts are None, as the trial withholds its
    winner: partial data decides nothing."""
    out = {step: _check_summary(found.get(step, [])) for step in CHECKS}
    out["enhance"] = _enhance_summary(found.get("enhance", []))
    if stopped:
        for summary in out.values():
            summary["verdict"] = None
    return out


def _routed(ctx: Any, route: str, session: TrialSession) -> Any:
    """`ctx` with every check routed to `route`, and its own F-17 client under the budget and
    the session's checkpoint."""
    data = ctx.settings.as_dict()
    for step in CHECKS:
        data["models"]["steps"][step]["route"] = route
    sub = with_models(ctx, None, Settings(data))
    sub.models = Budgeted(make_model_client(sub), BUDGET, ctx=sub, session=session)
    return sub


class _SideBySide:
    def __init__(self, ctx: Any, items: list[TrialItem], trial_run_id: str,
                 session: TrialSession) -> None:
        self.ctx, self.items, self.id = ctx, items, trial_run_id
        self.local = _routed(ctx, "local", session)
        self.cloud = _routed(ctx, "cloud", session)
        self.found: dict[str, list[dict]] = {}
        self.fetched: dict[str, Fetched] = {}
        self.previews: dict[str, Any] = {}  # label -> the decoded preview
        self.passed: dict[str, Any] = {}  # label -> the local pre-check's verdict (passed)
        self.local_drafts: dict[str, dict] = {}
        self.page = page_rgb(ctx)

    def add(self, step: str, label: str, local: dict, cloud: dict, agree: bool | None) -> None:
        self.found.setdefault(step, []).append(
            {"input": label, "local": local, "cloud": cloud, "agree": agree})
        with self.ctx.db:
            self.ctx.db.execute(
                "INSERT INTO side_by_side_items (trial_run_id, step, input, local_answer,"
                " cloud_answer, agree, created) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self.id, step, label, json.dumps(local), json.dumps(cloud),
                 None if agree is None else int(agree), utc_iso(self.ctx.clock.now())),
            )

    def _image(self, name: str, rgba: np.ndarray | None) -> str | None:
        if rgba is None:
            return None
        self.ctx.store.put(trial_path(self.id, name), on_page_png(rgba, self.page))
        return name

    # -- the steps ---------------------------------------------------------------------------

    def prechecks(self) -> None:
        fetcher = Fetcher(self.ctx)
        for item in self.items:
            got = fetcher.fetch(item)
            if isinstance(got, str):
                self.ctx.log.warning("side-by-side: %s left out: %s", item.label, got)
                continue
            try:
                self.previews[item.label] = preview_array(self.ctx, got.preview)
            except UNREADABLE as e:
                self.ctx.log.warning("side-by-side: %s left out: its preview can't be read: %s",
                                     item.label, e)
                continue
            self.fetched[item.label] = got
            try:
                lv = precheck_item(self.local, item, got)
                cv = precheck_item(self.cloud, item, got)
            except ModelAnswerInvalid as e:
                self.ctx.log.warning("side-by-side: %s's pre-check left out: %s", item.label, e)
                continue
            self.add("precheck", item.label, lv.as_dict(), cv.as_dict(), lv.verdict == cv.verdict)
            if lv.passed:
                self.passed[item.label] = lv

    def pairs(self) -> None:
        pairs: dict[str, list[TrialItem]] = {}
        for item in self.items:
            if item.pair is not None and item.label in self.fetched:
                pairs.setdefault(item.pair, []).append(item)

        def side(item: TrialItem) -> Any:
            return SimpleNamespace(image=self.previews[item.label],
                                   preview_sha256=sha256_hex(self.fetched[item.label].preview))

        for a, b in (p for p in pairs.values() if len(p) == 2):
            sa, sb = side(a), side(b)
            try:
                lv = same_photo_check(self.local, sa, sb, teacher_id=a.teacher_id)
                cv = same_photo_check(self.cloud, sa, sb, teacher_id=a.teacher_id)
            except ModelAnswerInvalid as e:
                self.ctx.log.warning("side-by-side: pair %s left out: %s", a.pair, e)
                continue

            def answer(v: Any) -> dict:
                return {"verdict": v.verdict, "evidence": v.evidence,
                        "differences": v.differences}

            self.add("same_photo", f"{a.label} + {b.label}", answer(lv), answer(cv),
                     lv.verdict == cv.verdict)

    def _original(self, item: TrialItem) -> Any:
        return original_for(self.local, item, self.fetched[item.label], self.passed[item.label])

    def _shown(self, t: DraftTry) -> np.ndarray | None:
        """The draft as the draft check saw it: the passed draft, or a failed check's image."""
        if t.image is not None:
            return t.image
        return failed_draft_image(self.local.models) if t.verdict is not None else None

    def draft_checks(self) -> None:
        for item in self.items:
            if item.label not in self.passed:
                continue
            try:
                original = self._original(item)
            except UNREADABLE as e:
                self.ctx.log.warning("side-by-side: %s left out of the drafts: its original"
                                     " can't be read: %s", item.label, e)
                continue
            t = try_draft(self.local, original, "local_chain", True)
            shown = self._shown(t)
            self.local_drafts[item.label] = {
                "score": score_of(t.verdict), "passed": t.passed,
                "image": self._image(f"{item.label}-local_chain.png", shown), "note": t.note,
            }
            if shown is None or t.verdict is None:
                continue  # no draft reached the check: nothing to compare
            try:
                cv = draft_check(self.cloud, shown, original.data,
                                 DraftCheckOptions(teacher_id=item.teacher_id))
            except ModelAnswerInvalid as e:
                self.ctx.log.warning("side-by-side: %s's draft check left out: %s", item.label, e)
                continue
            self.add("draft_check", item.label, t.verdict.record, cv.record,
                     t.verdict.passed == cv.passed)

    def notes(self) -> None:
        for note in SAMPLE_NOTES:
            try:
                lk = classify_note(self.local, note)
                ck = classify_note(self.cloud, note)
            except ModelAnswerInvalid as e:
                self.ctx.log.warning("side-by-side: a sample note left out: %s", e)
                continue
            self.add("note_kind", note, {"kind": lk.kind.value, "summary": lk.summary},
                     {"kind": ck.kind.value, "summary": ck.summary}, lk.kind == ck.kind)

    def enhance(self) -> None:
        for item in self.items:
            local = self.local_drafts.get(item.label)
            if local is None:
                continue
            t = try_draft(self.local, self._original(item), "cloud_edit", True)
            cloud = {"score": score_of(t.verdict), "passed": t.passed,
                     "image": self._image(f"{item.label}-cloud_edit.png", self._shown(t)),
                     "note": t.note}
            self.add("enhance", item.label, local, cloud, None)

    def run(self) -> None:
        self.prechecks()
        self.pairs()
        self.draft_checks()
        self.notes()
        self.enhance()


def _finish(ctx: Any, trial_run_id: str, result: dict) -> tuple[Path, Path]:
    result_json = write_json(ctx, trial_run_id, RESULT, result)
    board_json = write_board(ctx, trial_run_id)
    end_run(ctx, trial_run_id)
    return result_json, board_json


def run_side_by_side(ctx: Any, opts: TrialOptions) -> SideBySideResult:
    """AC-07's comparison (see this module's docstring). With the cloud off or no OpenRouter
    key, nothing is compared and every step stays local."""
    cloud_on = ctx.settings.value("models.cloud.enabled") is True
    if not (cloud_on and ctx.env.get("OPENROUTER_API_KEY")):
        with run_lock(ctx):  # nothing sent, but a run or trial in progress still comes first
            trial_run_id = start_run(ctx, KIND)
            steps = _summaries({})
            reason = ("models.cloud.enabled is off or OPENROUTER_API_KEY is missing: nothing to"
                      " compare, so every step stays local")
            result = {"kind": KIND, "trial_run_id": trial_run_id, "stopped_by": None,
                      "compared": False, "reason": reason, "steps": steps, "spend_usd": 0.0,
                      "worker_seconds": 0.0}
            paths = _finish(ctx, trial_run_id, result)
        return SideBySideResult(trial_run_id, None, steps, False, KIND, *paths)

    report = opts.survey_report if opts.survey_report is not None else latest_survey_report(ctx)
    count = opts.count if opts.count is not None else DEFAULT_COUNT
    items = pick_trial_set(report, load_examples(), size=count)

    def work(session: TrialSession) -> SideBySideResult:
        trial_run_id = start_run(ctx, KIND)
        mark = ledger_mark(ctx.db)
        sbs = _SideBySide(ctx, items, trial_run_id, session)
        stopped = None
        try:
            sbs.run()
        except STOPS as e:
            stopped = stop_name(e)
            ctx.log.warning("side-by-side %s stopped: %s", trial_run_id, e)
        steps = _summaries(sbs.found, stopped=stopped is not None)
        used = ledger_since(ctx.db, mark)
        result = {"kind": KIND, "trial_run_id": trial_run_id, "stopped_by": stopped,
                  "compared": True, "reason": None, "steps": steps,
                  "spend_usd": round(used.dollars, 6), "worker_seconds": round(used.seconds, 3)}
        paths = _finish(ctx, trial_run_id, result)
        return SideBySideResult(trial_run_id, stopped, steps, True, KIND, *paths)

    return on_card_session(ctx, work)
