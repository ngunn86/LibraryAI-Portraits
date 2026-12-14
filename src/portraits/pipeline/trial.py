"""The recipe trial (TRI-01..TRI-09): every enhance route, with and without the blend, on the
trial set; scored by the draft check, the winner by TRI-04, kept apart from the portraits."""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import signal
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

from portraits.db.store import utc_iso
from portraits.files import trial_path
from portraits.imaging.io import decode_image, decode_preview
from portraits.imaging.same_photo import DEFAULT_SETTINGS, compare_photos
from portraits.models.client import CapReached, ModelAnswerInvalid, ModelUnavailable
from portraits.models.draft_check import CRITERIA, DraftCheckOptions, DraftVerdict, draft_check
from portraits.models.ledger import TimeBudgetReached, _night_window
from portraits.models.precheck import PrecheckVerdict, precheck
from portraits.pipeline.board import RESULT, on_page_png, page_rgb, write_board, write_json
from portraits.pipeline.run import RunOptions, RunSession, RunStopped, run_lock
from portraits.pipeline.survey import survey_teachers
from portraits.pipeline.teacher import DraftFailed, DraftOptions, UnusablePhoto, make_draft
from portraits.pipeline.trial_set import (
    TrialItem,
    example_items,
    load_examples,
    pick_trial_set,
)
from portraits.pipeline.turns import NoTurn
from portraits.sources.registry import load_sources
from portraits.sources.rights_log import candidate_id_for

__all__ = [
    "LOCAL_ROUTES",
    "NoSurvey",
    "TrialOptions",
    "TrialResult",
    "Winner",
    "choose_winner",
    "run_trial",
]

LOCAL_ROUTES = ("local_chain", "edit_fallback")  # count as free (TRI-04)
CLOUD_ROUTE = "cloud_edit"
GENERATIVE = ("edit_fallback", "cloud_edit")
WITHIN = 0.95  # TRI-04: "within 5% of the best total score"
# what stops a trial or side-by-side cleanly: what's done is kept, the files are still written
# (RunStopped, the run's checkpoint: a SIGTERM or no turn, is a kind of TimeBudgetReached)
STOPS = (CapReached, TimeBudgetReached, ModelUnavailable)
# what makes one item's picture unusable: decode_image's refusals (PIP-22, Neon 5.12)
UNREADABLE = (OSError, ValueError)


class NoSurvey(Exception):
    """No survey report to pick the trial set from."""


@dataclass(kw_only=True)
class TrialOptions:
    examples: bool = False
    side_by_side: bool = False
    count: int | None = None
    survey_report: Mapping | None = None


@dataclass(frozen=True)
class Winner:
    route: str
    blend: float
    total_score: float
    cost_usd: float
    worker_seconds: float


@dataclass(frozen=True)
class TrialResult:
    trial_run_id: str
    stopped_by: str | None
    winner: Winner | None
    kind: str = "trial"
    result_json: Path | None = None
    board_json: Path | None = None


# --- the winner (TRI-04) --------------------------------------------------------------------


def _get(entry: Any, name: str) -> Any:
    return entry[name] if isinstance(entry, Mapping) else getattr(entry, name)


def choose_winner(scores: Sequence[Any]) -> Winner | None:
    """The best total; within 5% of it, the cheaper (local routes free), a local route before a
    cloud one at equal cost (D-79: a resumed trial's cached cloud calls book nothing), then less
    worker-card time, then the higher total. Between one route's blended and no-blend results
    (the same copy, so the same cost), the higher total. None when no total is above 0."""
    entries = [
        Winner(str(_get(s, "route")), float(_get(s, "blend")), float(_get(s, "total_score")),
               float(_get(s, "cost_usd")), float(_get(s, "worker_seconds")))
        for s in scores
    ]
    entries = [e for e in entries if e.total_score > 0]
    if not entries:
        return None
    best = max(e.total_score for e in entries)
    close = [e for e in entries if e.total_score >= WITHIN * best]

    def cost(e: Winner) -> float:
        return 0.0 if e.route in LOCAL_ROUTES else e.cost_usd

    per_route: dict[str, Winner] = {}
    for e in close:  # each route's best: cheaper, then the higher total
        kept = per_route.get(e.route)
        if kept is None or (cost(e), -e.total_score) < (cost(kept), -kept.total_score):
            per_route[e.route] = e
    return min(per_route.values(), key=lambda e: (
        e.route not in LOCAL_ROUTES, cost(e), e.worker_seconds, -e.total_score))


# --- shared with the side-by-side -----------------------------------------------------------


class TrialSession(RunSession):
    """The run's stops for a trial or side-by-side (RUN-15, Neon 5.7), with no `runs` row and
    no report of its own: its SIGTERM handler, `on_card` (the turn on the worker card) and
    `checkpoint` (a stop; giving the card back while a call is on or a higher job holds it;
    `no_turn` past the wait limit), all F-25's."""

    def __init__(self, ctx: Any) -> None:
        super().__init__(ctx, RunOptions(), kind="trial")
        self.until_at = None

    def __enter__(self) -> TrialSession:
        try:
            self._old_handler = signal.signal(signal.SIGTERM, self._on_sigterm)
            self._handler_set = True
        except ValueError:  # not the main thread: no handler of our own
            pass
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if self._handler_set:
            signal.signal(signal.SIGTERM, self._old_handler
                          if self._old_handler is not None else signal.SIG_DFL)
            self._handler_set = False
        return False


def card_time_used(ctx: Any) -> tuple[float, float]:
    """The worker-card seconds booked in the night window holding now, by any run or trial
    (every backend but `cloud` and `cpu`, as F-17's `check_time` counts them), and the night's
    limit (`worker_card.max_minutes_per_night`). A trial books its time with no run id."""
    limit = float(ctx.settings.value("worker_card.max_minutes_per_night")) * 60.0
    start, end = _night_window(ctx.db, ctx.settings, None, ctx.clock.now())
    row = ctx.db.execute(
        "SELECT COALESCE(SUM(seconds), 0) FROM worker_time WHERE at >= ? AND at < ?"
        " AND backend NOT IN ('cloud', 'cpu')", (start, end)).fetchone()
    return float(row[0]), limit


class Budgeted:
    """`ctx.models` with every request's budget named and no run id (TRI-07, TRI-09). It keeps
    the last request of each step, so a draft the check failed can still be shown. With a
    session, every request and every worker-card step (F-19's `need_card`) first passes the
    session's checkpoint and, when it uses the card, the night's worker-card time (Neon 5.7)."""

    def __init__(self, inner: Any, budget: str, *, ctx: Any = None,
                 session: TrialSession | None = None) -> None:
        self._inner = inner
        self.budget = budget
        self._ctx = ctx
        self._session = session
        self.last: dict[str, Any] = {}

    def _named(self, request: Any) -> Any:
        named = dataclasses.replace(request, budget=self.budget, run_id=None)
        self.last[named.step] = named
        return named

    def _local(self, request: Any) -> bool:
        """Whether a JSON request goes to the local model server (F-17's routing)."""
        s = self._ctx.settings
        block = s.value("models.steps").get(request.step) or {}
        return not (s.value("models.cloud.enabled") is True and request.route != "local"
                    and block.get("route", "local") == "cloud")

    def _check(self, on_card: bool) -> None:
        if self._session is None:
            return
        self._session.checkpoint()
        if on_card:
            used, limit = card_time_used(self._ctx)
            if used >= limit:
                raise TimeBudgetReached(
                    f"the night's worker-card time is used: {used:.0f} s of {limit:.0f} s"
                    " (worker_card.max_minutes_per_night)")

    def checkpoint(self) -> None:
        """Before worker-card work that isn't a model call (F-19's chain and edit fallback)."""
        self._check(on_card=True)

    def call_json(self, request: Any) -> Any:
        self._check(on_card=self._session is not None and self._local(request))
        return self._inner.call_json(self._named(request))

    def call_image(self, request: Any) -> Any:
        self._check(on_card=False)  # the cloud image model only
        return self._inner.call_image(self._named(request))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def with_models(ctx: Any, models: Any, settings: Any = None) -> Any:
    """A shallow copy of `ctx` with other models (and settings); the rest is shared."""
    out = copy.copy(ctx)
    out.models = models
    if settings is not None:
        out.settings = settings
    return out


def latest_survey_report(ctx: Any) -> dict:
    row = ctx.db.execute(
        "SELECT report FROM runs WHERE kind = 'survey' AND report IS NOT NULL"
        " ORDER BY run_id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        raise NoSurvey("no survey report yet: run `portraits survey` first")
    return json.loads(row[0])


def start_run(ctx: Any, kind: str) -> str:
    """A new `trial_runs` row; its id is `<kind>-<UTC time>-<n>`."""
    stamp = ctx.clock.now().strftime("%Y%m%dT%H%M%SZ")
    n = ctx.db.execute("SELECT COUNT(*) FROM trial_runs").fetchone()[0] + 1
    while True:
        trial_run_id = f"{kind}-{stamp}-{n}"
        if ctx.db.execute("SELECT 1 FROM trial_runs WHERE trial_run_id = ?",
                          (trial_run_id,)).fetchone() is None:
            break
        n += 1
    with ctx.db:
        ctx.db.execute(
            "INSERT INTO trial_runs (trial_run_id, kind, label, started) VALUES (?, ?, ?, ?)",
            (trial_run_id, kind, kind, utc_iso(ctx.clock.now())),
        )
    return trial_run_id


def end_run(ctx: Any, trial_run_id: str) -> None:
    with ctx.db:
        ctx.db.execute("UPDATE trial_runs SET ended = ? WHERE trial_run_id = ?",
                       (utc_iso(ctx.clock.now()), trial_run_id))


def stop_name(e: BaseException) -> str:
    if isinstance(e, RunStopped):  # the checkpoint's: stop (SIGTERM), no_turn
        return e.reason
    if isinstance(e, CapReached):
        return e.cap or "cap"
    if isinstance(e, TimeBudgetReached):
        return "time_budget"
    return "model_unavailable"


@dataclass(frozen=True)
class Usage:
    """What the ledgers booked since a mark: all of it, and the enhanced copy's share."""

    dollars: float = 0.0
    seconds: float = 0.0  # on the worker card (RUN-15: not `cloud`, not `cpu`)
    copy_dollars: float = 0.0
    copy_seconds: float = 0.0


def ledger_mark(db: Any) -> tuple[int, int]:
    t = db.execute("SELECT COALESCE(MAX(time_id), 0) FROM worker_time").fetchone()[0]
    s = db.execute("SELECT COALESCE(MAX(spend_id), 0) FROM spend").fetchone()[0]
    return int(t), int(s)


def ledger_since(db: Any, mark: tuple[int, int]) -> Usage:
    copy_step = "(step = 'enhance' OR step LIKE 'enhance.%')"
    card = "backend NOT IN ('cloud', 'cpu')"
    t, s = mark

    def one(sql: str, n: int) -> float:
        return float(db.execute(sql, (n,)).fetchone()[0])

    return Usage(
        dollars=one("SELECT COALESCE(SUM(dollars), 0) FROM spend WHERE spend_id > ?", s),
        seconds=one(f"SELECT COALESCE(SUM(seconds), 0) FROM worker_time WHERE time_id > ?"
                    f" AND {card}", t),
        copy_dollars=one("SELECT COALESCE(SUM(dollars), 0) FROM spend WHERE spend_id > ?"
                         f" AND {copy_step}", s),
        copy_seconds=one(f"SELECT COALESCE(SUM(seconds), 0) FROM worker_time WHERE time_id > ?"
                         f" AND {card} AND {copy_step}", t),
    )


@dataclass
class Fetched:
    """One item's pictures: the preview (pre-checked) and the full original (drafted)."""

    preview: bytes
    original: bytes
    width: int | None
    height: int | None
    candidate_id: str


class Fetcher:
    """Finds each survey item's file again by asking its registered source, and fetches its
    preview and full original; an example's original file is both. Nothing is written."""

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx
        self.sources = {s.name: s for s in load_sources()}
        self.found: dict[tuple[str, str], list] = {}

    def _found(self, item: TrialItem) -> Any:
        key = (str(item.source), item.teacher_id)
        if key not in self.found:
            teachers = survey_teachers(self.ctx.db, item.teacher_id)
            source = self.sources.get(str(item.source))
            if not teachers or source is None:
                self.found[key] = []
            else:
                self.found[key] = list(source.find(self.ctx.http, teachers[0]))
        return next((c for c in self.found[key] if c.source_id == item.source_id), None)

    def _get(self, url: str, **kw: Any) -> bytes:
        resp = self.ctx.http.get(url, **kw)
        if not resp.ok:
            raise OSError(f"{url} answered {resp.status}")
        return resp.body

    def fetch(self, item: TrialItem) -> Fetched | str:
        """The item's pictures, or why they couldn't be had this time."""
        if item.is_example:
            data = Path(item.original).read_bytes()
            pic = decode_image(data, self.ctx.settings.value("max_decode_megapixels"))
            return Fetched(data, data, pic.width, pic.height, f"example:{item.teacher_id}")
        try:
            found = self._found(item)
            if found is None:
                return "not found again at its source"
            if not found.file_url:
                return "its source gives no file link"
            original = self._get(found.file_url, cache=False)
            preview = self._get(found.preview_url) if found.preview_url else original
        except Exception as e:  # noqa: BLE001 - one item's file failing leaves only that item out
            return f"couldn't be fetched: {type(e).__name__}: {e}"
        return Fetched(preview, original, found.width, found.height,
                       candidate_id_for(found.source, found.source_id))


def precheck_item(ctx: Any, item: TrialItem, got: Fetched) -> PrecheckVerdict:
    return precheck(ctx, SimpleNamespace(preview=got.preview, teacher_id=item.teacher_id,
                                         run_id=None, width=got.width, height=got.height))


def original_for(ctx: Any, item: TrialItem, got: Fetched, verdict: PrecheckVerdict) -> Any:
    """What `make_draft` reads: the original, its face box from the pre-check, its damage."""
    pic = decode_image(got.original, ctx.settings.value("max_decode_megapixels"))
    frac = verdict.face_box_fraction
    box = [frac[0] * pic.width, frac[1] * pic.height, frac[2] * pic.width, frac[3] * pic.height]
    return SimpleNamespace(
        data=got.original, teacher_id=item.teacher_id, candidate_id=got.candidate_id,
        face_box=box, damage=verdict.damage or "none", run_id=None, approx_date={},
        best_known=False,
    )


def preview_array(ctx: Any, data: bytes) -> np.ndarray:
    """A preview as F-11 compares them, through the hardened decoder (D5's `decode_preview`):
    uint8 RGB at most `preview_px` on its long side. Raises one of `UNREADABLE`."""
    return decode_preview(data, int(ctx.settings.value("preview_px")),
                          ctx.settings.value("max_decode_megapixels"))


def score_of(verdict: DraftVerdict | None) -> int:
    """The draft check's five criteria summed (0 without a check)."""
    if verdict is None:
        return 0
    return sum(verdict.criteria[c].score for c in CRITERIA if c in verdict.criteria)


@dataclass
class DraftTry:
    """One draft made or tried: its verdict, its picture (white-1000, RGBA) and what failed."""

    passed: bool = False
    verdict: DraftVerdict | None = None
    image: np.ndarray | None = None
    note: str | None = None
    usage: Usage = field(default_factory=Usage)


def try_draft(ctx: Any, original: Any, route: str, blend: bool) -> DraftTry:
    """One draft through F-23's `make_draft` with a forced route; a passed draft's verdict is
    asked again (the step cache answers), a failed one's comes with its failure."""
    mark = ledger_mark(ctx.db)
    out = DraftTry()
    try:
        draft = make_draft(ctx, original, DraftOptions(force_route=route, blend=blend))
        out.image = draft.images["white-1000"]
        out.verdict = draft_check(ctx, out.image, original.data, DraftCheckOptions(
            copy_model=draft.models.get("edit") if route in GENERATIVE else None,
            teacher_id=original.teacher_id,
        ))
        out.passed = out.verdict.passed
    except DraftFailed as e:
        out.verdict, out.note = e.verdict, f"{e.kind}: {e.reason}"
    except (UnusablePhoto, ModelAnswerInvalid) as e:
        out.note = f"{type(e).__name__}: {e}"
    finally:
        out.usage = ledger_since(ctx.db, mark)
    return out


def failed_draft_image(models: Budgeted) -> np.ndarray | None:
    """The draft the last draft check was shown (image 2, on the page colour), as opaque RGBA."""
    request = models.last.get("draft_check")
    if request is None or len(request.images) < 2:
        return None
    rgb = decode_image(bytes(request.images[1])).rgb
    return np.dstack([rgb, np.full(rgb.shape[:2], 255, np.uint8)])


# --- the trial ------------------------------------------------------------------------------


def _pip20(items: Sequence[TrialItem], previews: dict[str, np.ndarray]) -> dict:
    """PIP-20's thresholds re-measured on the set's curated pairs (TRI-03)."""
    pairs: dict[str, list[TrialItem]] = {}
    for item in items:
        if item.pair is not None:
            pairs.setdefault(item.pair, []).append(item)
    out = []
    for a, b in (p for p in pairs.values() if len(p) == 2):
        if a.label not in previews or b.label not in previews:
            continue
        c = compare_photos(previews[a.label], previews[b.label], DEFAULT_SETTINGS)
        out.append({"a": a.label, "b": b.label, "expected": a.expected, "verdict": c.verdict,
                    "inliers": None if c.inliers is None else int(c.inliers)})
    same = [p["inliers"] for p in out if p["expected"] == "same" and p["inliers"] is not None]
    diff = [p["inliers"] for p in out
            if p["expected"] == "different" and p["inliers"] is not None]
    return {
        "current": {k: DEFAULT_SETTINGS[k] for k in ("same_min_inliers", "diff_max_inliers")},
        "measured": {"same_min_inliers": min(same) if same else None,
                     "diff_max_inliers": max(diff) if diff else None},
        "pairs": out,
    }


def _engraving(records: list[dict]) -> dict:
    """D-47's engraving verdict: keep when every drafted engraving has a passing draft."""
    engravings = [r for r in records if r["case"] == "engraving"]
    drafted = [r for r in engravings if r["drafts"]]
    verdict = None
    if drafted:
        ok = all(any(d["passed"] for d in r["drafts"]) for r in drafted)
        verdict = "keep" if ok else "drop"
    return {"items": [r["label"] for r in engravings], "verdict": verdict}


class _Trial:
    def __init__(self, ctx: Any, items: list[TrialItem], kind: str, trial_run_id: str) -> None:
        self.ctx, self.items, self.kind, self.id = ctx, items, kind, trial_run_id
        s = ctx.settings
        self.blend = float(s.recipe["enhance_blend"])
        self.routes = [*LOCAL_ROUTES, *([CLOUD_ROUTE] if s.value("models.cloud.enabled") else [])]
        self.page = page_rgb(ctx)
        self.fetcher = Fetcher(ctx)
        self.previews: dict[str, np.ndarray] = {}
        self.stopped: str | None = None

    def _row(self, item: TrialItem, step: str, *, route=None, model=None, blend=None,
             scores=None, dollars=0.0, seconds=0.0) -> None:
        with self.ctx.db:
            self.ctx.db.execute(
                "INSERT INTO trial_items (trial_run_id, kind, label, is_example, step, route,"
                " model, blend, scores, dollars, worker_seconds, created)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.id, item.case, item.label, int(item.is_example), step, route, model, blend,
                 None if scores is None else json.dumps(scores), dollars, seconds,
                 utc_iso(self.ctx.clock.now())),
            )

    def _draft(self, item: TrialItem, original: Any, route: str, blend: bool,
               copy_part: tuple[float, float]) -> tuple[dict, tuple[float, float]]:
        """One draft's entry in `result.json`. The no-blend draft reuses the blended one's
        copy (F-19's step cache), so the copy's cost and time count for both."""
        t = try_draft(self.ctx, original, route, blend)
        u = t.usage
        if blend or u.copy_dollars or u.copy_seconds:
            copy_part = (u.copy_dollars, u.copy_seconds)
            dollars, seconds = u.dollars, u.seconds
        else:
            dollars, seconds = u.dollars + copy_part[0], u.seconds + copy_part[1]
        image = None
        if t.passed and t.image is not None:
            image = f"{item.label}-{route}-{'blend' if blend else 'noblend'}.png"
            self.ctx.store.put(trial_path(self.id, image), on_page_png(t.image, self.page))
        b = self.blend if blend else 0.0
        entry = {"route": route, "blend": b, "passed": t.passed, "score": score_of(t.verdict),
                 "cost_usd": round(dollars, 6), "worker_seconds": round(seconds, 3),
                 "image": image, "note": t.note}
        self._row(item, "draft", route=route, model=t.verdict.model if t.verdict else None,
                  blend=b, scores={"passed": t.passed, "score": entry["score"],
                                   "record": t.verdict.record if t.verdict else None,
                                   "note": t.note},
                  dollars=entry["cost_usd"], seconds=entry["worker_seconds"])
        return entry, copy_part

    def _item(self, item: TrialItem, rec: dict) -> None:
        got = self.fetcher.fetch(item)
        if isinstance(got, str):
            rec["outcome"] = got
            return
        try:
            self.previews[item.label] = preview_array(self.ctx, got.preview)
        except UNREADABLE as e:
            rec["outcome"] = f"the preview can't be read: {type(e).__name__}: {e}"
            return
        try:
            verdict = precheck_item(self.ctx, item, got)
        except ModelAnswerInvalid as e:
            rec["outcome"] = f"the pre-check gave no valid answer: {e}"
            return
        rec["precheck"] = "pass" if verdict.passed else "fail"
        self._row(item, "precheck", scores=verdict.as_dict())
        if not verdict.passed:
            rec["outcome"] = "refused at pre-check: " + "; ".join(verdict.reasons)
            return
        try:
            original = original_for(self.ctx, item, got, verdict)
        except UNREADABLE as e:
            rec["outcome"] = f"the original can't be read: {type(e).__name__}: {e}"
            return
        for route in self.routes:
            copy_part = (0.0, 0.0)
            for blend in (True, False):
                entry, copy_part = self._draft(item, original, route, blend, copy_part)
                rec["drafts"].append(entry)
        passed = sum(d["passed"] for d in rec["drafts"])
        rec["outcome"] = f"drafted: {passed} of {len(rec['drafts'])} drafts passed"

    def run(self) -> list[dict]:
        records = []
        for item in self.items:
            rec = {"label": item.label, "case": item.case, "teacher_id": item.teacher_id,
                   "is_example": item.is_example, "expected": item.expected,
                   "source_id": item.source_id, "precheck": None, "outcome": None,
                   "drafts": []}
            records.append(rec)
            if self.stopped is not None:
                rec["outcome"] = f"not reached: stopped by {self.stopped}"
                continue
            try:
                self._item(item, rec)
            except STOPS as e:
                self.stopped = stop_name(e)
                self.ctx.log.warning("trial %s stopped: %s", self.id, e)
                rec["outcome"] = f"stopped by {self.stopped}: {e}"
        return records

    def contenders(self, records: list[dict]) -> list[dict]:
        out = []
        for route in self.routes:
            for b in (self.blend, 0.0):
                drafts = [d for r in records for d in r["drafts"]
                          if d["route"] == route and d["blend"] == b]
                out.append({
                    "route": route, "blend": b,
                    "total_score": float(sum(d["score"] for d in drafts)),
                    "cost_usd": round(sum(d["cost_usd"] for d in drafts), 6),
                    "worker_seconds": round(sum(d["worker_seconds"] for d in drafts), 3),
                    "drafts": len(drafts), "passed": sum(d["passed"] for d in drafts),
                })
        return out


def trial_items(ctx: Any, opts: TrialOptions) -> list[TrialItem]:
    """The trial set: the examples alone with `examples`, else picked from the survey report."""
    if opts.examples:
        return example_items(load_examples())
    report = opts.survey_report if opts.survey_report is not None else latest_survey_report(ctx)
    size = opts.count if opts.count is not None else 20
    return pick_trial_set(report, load_examples(), size=size)


def on_card_session(ctx: Any, work: Any) -> Any:
    """`work(session)` under the run lock (`RunBusy` when a run or trial holds it), the
    session's SIGTERM handler and a turn on the worker card (Neon 5.7). With no turn at the
    start, or a stop while waiting for it, raises `NoTurn` before anything is written."""
    with run_lock(ctx), TrialSession(ctx) as session:
        out = session.on_card(lambda: work(session))
    if out is None:
        raise NoTurn(session.no_turn or "stopped while waiting for the worker card",
                     stopped=session.no_turn is None)
    return out


def run_trial(ctx: Any, opts: TrialOptions) -> TrialResult:
    """The recipe trial; see this module's docstring. Takes the run lock and holds the worker
    card for all its work; a SIGTERM, a higher job past the wait, the night's worker-card time
    or a cap stops it cleanly, with the partial result and board written (Neon 5.7)."""
    from portraits.config import RECIPE_VERSION

    kind = "examples" if opts.examples else "trial"
    budget = "trial_examples" if opts.examples else "trial"

    def work(session: TrialSession) -> TrialResult:
        items = trial_items(ctx, opts)
        trial_run_id = start_run(ctx, kind)
        tctx = with_models(ctx, Budgeted(ctx.models, budget, ctx=ctx, session=session))
        mark = ledger_mark(ctx.db)
        trial = _Trial(tctx, items, kind, trial_run_id)
        records = trial.run()
        contenders = trial.contenders(records)
        winner = None if trial.stopped else choose_winner(contenders)
        used = ledger_since(ctx.db, mark)
        result = {
            "kind": kind,
            "trial_run_id": trial_run_id,
            "recipe_version": RECIPE_VERSION,
            "stopped_by": trial.stopped,
            "contenders": contenders,
            "winner": None if winner is None else dataclasses.asdict(winner),
            "items": records,
            "engraving": _engraving(records),
            "pip20": _pip20(items, trial.previews),
            "spend_usd": round(used.dollars, 6),
            "worker_seconds": round(used.seconds, 3),
        }
        result_json = write_json(ctx, trial_run_id, RESULT, result)
        board_json = write_board(ctx, trial_run_id)
        end_run(ctx, trial_run_id)
        return TrialResult(trial_run_id, trial.stopped, winner, kind, result_json, board_json)

    return on_card_session(ctx, work)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
