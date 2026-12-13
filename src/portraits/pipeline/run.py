"""The run: who is due a search, the plan, the queue worked one job at a time, and the report."""

from __future__ import annotations

import copy
import dataclasses
import fcntl
import json
import os
import signal
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from portraits.db.queue import claim, enqueue, fail, finish, heartbeat
from portraits.db.store import utc_iso, write_transaction
from portraits.files import report_path
from portraits.models.client import ModelAnswerInvalid, ModelUnavailable
from portraits.models.ledger import CapReached, TimeBudgetReached, check_time
from portraits.pipeline.jobs import load_kinds
from portraits.pipeline.jobs import request as request_job
from portraits.pipeline.jobs import teacher as teacher_job
from portraits.pipeline.turns import (
    NoTurn,
    holder,
    release_turn,
    should_pause,
    take_turn,
    wait_for_turn,
    worker_card_turn,
)

FULL_SLOTS = 3  # portraits per teacher (PIP-14)
PAUSE_POLL_S = 15.0  # proposed: how often a paused run looks at the call marker again
LOCK_FILE = "run.lock"
# The dry run's rough estimate (proposed): model calls per teacher at most (PIP-11's 12
# pre-checks and 6 drafts, each draft checked up to twice), and a local call's time.
CALLS_PER_TEACHER = {"precheck": 12, "same_photo": 6, "draft_check": 12, "enhance": 6}
LOCAL_SECONDS_PER_CALL = 30.0
STOP_REASONS = ("night", "month", "first_pass", "max_usd", "time_budget", "until", "stop",
                "no_turn")


class RunBusy(Exception):
    """Another run holds the run lock."""


class RunStopped(TimeBudgetReached):
    """The run stops before this model step (`reason`: `stop`, `until`, `max_usd`). A kind of
    `TimeBudgetReached`, so a teacher stops as cleanly as at the time budget (F-23)."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class RunOptions:
    teachers: tuple[str, ...] = ()
    limit: int | None = None
    max_usd: float | None = None
    until: str | None = None  # "HH:MM", UTC: the first such time after the run starts
    dry_run: bool = False
    nightly: bool = False


@dataclass
class RunPlan:
    teachers: list[str]
    estimated_cloud_usd: float
    estimated_worker_minutes: float


@dataclass
class RunReport:
    """The run's report (OUT-06); `to_dict()` is stored in `runs.report` and printed."""

    run_id: int
    started: str
    ended: str | None = None
    teachers_done: list[str] = field(default_factory=list)
    portraits: list[str] = field(default_factory=list)
    spend_usd: dict = field(default_factory=lambda: {"total": 0.0, "per_teacher": {}})
    worker_seconds: float = 0.0
    set_aside: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    outbox_applied: list = field(default_factory=list)
    requests_refused: list = field(default_factory=list)
    packages: list = field(default_factory=list)
    paused: list[dict] = field(default_factory=list)  # gave way to a call (RUN-15)
    row_problems: list = field(default_factory=list)
    suggestions: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    stopped_by: str | None = None

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


# --- who is due, and the first pass ----------------------------------------------------------


def _eligible(row: sqlite3.Row) -> bool:
    """IN-04: a checked Wikidata id, a LoC name id or both years; never a refused list id."""
    if row["ids_from"] == "refused":
        return False
    return bool(row["wikidata_qid"] or row["lcnaf_id"]
                or (row["born"] is not None and row["died"] is not None))


def teachers_due(db: sqlite3.Connection, now: datetime, settings: Any) -> list[str]:
    """The teachers on the list not searched in the last `schedule.search_interval_days`, or
    never (RUN-02); a teacher whose slots are full only with `schedule.research_full_teachers`.

    A teacher is searched when a teacher job for them finished: the time is the job's last
    heartbeat, which the run sets as it marks the job done."""
    cutoff = utc_iso(now - timedelta(days=float(settings.value("schedule.search_interval_days"))))
    full_too = settings.value("schedule.research_full_teachers") is True
    rows = db.execute(
        "SELECT t.*,"
        " (SELECT MAX(j.heartbeat_at) FROM jobs j WHERE j.kind = 'teacher'"
        "   AND j.status = 'done' AND json_extract(j.params, '$.teacher_id') = t.teacher_id)"
        "   AS searched,"
        " (SELECT COUNT(*) FROM portraits p WHERE p.teacher_id = t.teacher_id"
        "   AND p.status IN ('waiting', 'approved') AND p.replaces IS NULL) AS filled"
        " FROM teachers t WHERE t.on_list = 1 ORDER BY t.teacher_id"
    ).fetchall()
    due = []
    for row in rows:
        if not _eligible(row):
            continue
        if row["searched"] is not None and row["searched"] >= cutoff:
            continue
        if row["filled"] >= FULL_SLOTS and not full_too:
            continue
        due.append(row["teacher_id"])
    return due


def first_pass_state(db: sqlite3.Connection) -> str:
    row = db.execute("SELECT value FROM app_settings WHERE key = 'first_pass_state'").fetchone()
    return row[0] if row else "not_started"


def set_first_pass_state(db: sqlite3.Connection, value: str) -> None:
    db.execute("INSERT INTO app_settings (key, value) VALUES ('first_pass_state', ?)"
               " ON CONFLICT (key) DO UPDATE SET value = excluded.value", (value,))
    db.commit()


def first_pass_spent(db: sqlite3.Connection) -> float:
    row = db.execute("SELECT COALESCE(SUM(dollars), 0) FROM spend WHERE budget = 'first_pass'")
    return float(row.fetchone()[0])


# --- the queue -------------------------------------------------------------------------------


def queued_teachers(db: sqlite3.Connection) -> list[str]:
    """Teachers with a queued or running teacher job, in the order they'd be claimed."""
    rows = db.execute(
        "SELECT json_extract(params, '$.teacher_id') FROM jobs WHERE kind = 'teacher'"
        " AND status IN ('queued', 'running') ORDER BY priority DESC, job_id"
    ).fetchall()
    return list(dict.fromkeys(r[0] for r in rows))


def queue_teachers(db: sqlite3.Connection, teacher_ids: list[str], now: datetime) -> list[str]:
    """Queue a teacher job for each teacher not already queued; return those queued now."""
    already = set(queued_teachers(db))
    added = []
    for teacher_id in teacher_ids:
        if teacher_id in already:
            continue
        enqueue(db, teacher_job.KIND, {"teacher_id": teacher_id}, teacher_job.PRIORITY, now)
        already.add(teacher_id)
        added.append(teacher_id)
    return added


def _requeue(db: sqlite3.Connection, job_id: int) -> None:
    """A job stopped part-way goes back to the queue, keeping its step (RUN-03)."""
    db.execute("UPDATE jobs SET status = 'queued', worker = NULL"
               " WHERE job_id = ? AND status = 'running'", (job_id,))
    db.commit()


def _request_status(db: sqlite3.Connection, request_id: str | None) -> str | None:
    row = db.execute("SELECT status FROM requests WHERE request_id = ?",
                     (request_id,)).fetchone()
    return row[0] if row else None


def _request_teacher(db: sqlite3.Connection, request_id: str | None) -> str | None:
    row = db.execute("SELECT teacher_id FROM requests WHERE request_id = ?",
                     (request_id,)).fetchone()
    return row[0] if row else None


# --- the plan --------------------------------------------------------------------------------


def _cloud_model(settings: Any, step: str, block: dict, route: str | None = None) -> str | None:
    """The cloud model a call of `step` goes to, or None when it stays local."""
    if settings.value("models.cloud.enabled") is not True:
        return None
    if route == "local" or block.get("route", "local") != "cloud":
        return None
    return block.get("cloud_model")


def _price(settings: Any, model: str | None) -> float:
    prices = settings.value("models.cloud.prices")
    return float(prices.get(model, {}).get("max_usd_per_call", 0.0)) if model else 0.0


def plan_run(ctx: Any, opts: RunOptions) -> RunPlan:
    """What a run with `opts` would do, from the database alone: the teachers in the order
    they'd run, and the estimated cloud spend and worker-card time. Writes nothing."""
    s = ctx.settings
    order = queued_teachers(ctx.db)
    extra = list(opts.teachers)
    if opts.nightly:
        extra += teachers_due(ctx.db, ctx.clock.now(), s)
    order += [t for t in dict.fromkeys(extra) if t not in order]
    if opts.limit is not None:
        order = order[: opts.limit]

    cloud = local_calls = 0.0
    for step, block in s.value("models.steps").items():
        calls = CALLS_PER_TEACHER.get(step, 0)
        model = _cloud_model(s, step, block)
        if model:
            cloud += calls * _price(s, model)
        else:
            local_calls += calls
    per_teacher = min(cloud, float(s.value("budgets.teacher_run")))
    usd = per_teacher * len(order)
    if opts.max_usd is not None:
        usd = min(usd, opts.max_usd)
    minutes = local_calls * LOCAL_SECONDS_PER_CALL / 60.0 * len(order)
    minutes = min(minutes, float(s.value("worker_card.max_minutes_per_night")))
    return RunPlan(order, round(usd, 4), round(minutes, 1))


# --- the lock --------------------------------------------------------------------------------


@contextmanager
def run_lock(ctx: Any) -> Iterator[None]:
    """One run at a time: an exclusive `flock` on `run.lock` in the work folder, taken on its
    own open file, so a second run is refused in the same process too."""
    folder = Path(ctx.paths.work_dir)
    folder.mkdir(parents=True, exist_ok=True)
    fd = os.open(folder / LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o640)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RunBusy("another portraits run is running; try later") from None
        yield
    finally:
        os.close(fd)  # releases the lock


# --- one run ---------------------------------------------------------------------------------


def _until_at(text: str | None, start: datetime) -> datetime | None:
    if text is None:
        return None
    hour, minute = (int(p) for p in text.split(":"))
    at = start.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return at if at > start else at + timedelta(days=1)


class _RunModels:
    """The model client as the run hands it to a job: each request gets the run's `run_id` and
    budget, and the run's checks before it is sent; a cap, the time budget or a server that
    doesn't answer is noted for the run before it goes on up."""

    def __init__(self, inner: Any, session: RunSession) -> None:
        self._inner = inner
        self._session = session

    @property
    def run_id(self) -> int:
        return self._session.run_id

    def call_json(self, request: Any) -> Any:
        return self._call(self._inner.call_json, request, self._estimate(request))

    def call_image(self, request: Any) -> Any:
        s = self._session.ctx.settings
        return self._call(self._inner.call_image, request,
                          _price(s, request.model or s.value("models.cloud.image_model")))

    def checkpoint(self) -> None:
        """The run's checks before worker-card work that isn't a model call (F-19's chain and
        edit fallback): a stop, `--until`, and giving the card back while a call is on or a
        higher job holds it."""
        self._session.checkpoint()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def _estimate(self, request: Any) -> float | None:
        s = self._session.ctx.settings
        block = s.value("models.steps").get(request.step)
        if block is None:
            return None
        model = _cloud_model(s, request.step, block, request.route)
        return _price(s, request.model or model) if model else None

    def _call(self, method: Callable[[Any], Any], request: Any, estimate: float | None) -> Any:
        session = self._session
        session.checkpoint(estimate)
        changes: dict[str, Any] = {}
        if request.run_id is None:
            changes["run_id"] = session.run_id
        if request.budget == "regular" and session.budget == "first_pass":
            changes["budget"] = "first_pass"
        if changes:
            request = dataclasses.replace(request, **changes)
        try:
            return method(request)
        except CapReached as e:
            session.cap_reached(e)
            raise
        except TimeBudgetReached:
            session.halt("time_budget")
            raise
        except ModelUnavailable as e:
            session.skip(str(e))
            raise


class RunSession:
    """One run's life: its `runs` row (with `started`, which the night caps read), its SIGTERM
    handler, the checks before each step, the queue worked job by job, and the report."""

    def __init__(self, ctx: Any, opts: RunOptions, *, kind: str = "run") -> None:
        self.ctx = ctx
        self.opts = opts
        self.kind = kind
        self.run_id: int = 0
        self.budget = "regular"
        self.stopped_by: str | None = None
        self.no_turn: str | None = None
        self.teachers_done: list[str] = []
        self.skipped: list[dict] = []
        self.errors: list = []
        self.row_problems: list = []
        self.suggestions: list = []
        self.outbox_applied: list = []
        self.requests_refused: list = []
        self.packages: list = []
        self.paused: list[dict] = []
        self.report: RunReport | None = None
        self._stop_asked = False
        self._on_card = False  # holding busy.d/portraits (inside `on_card`)
        self._job_halted = False
        self._job_skip: str | None = None
        self._handler_set = False
        self._old_handler: Any = None

    # -- the session --------------------------------------------------------------------------

    def __enter__(self) -> RunSession:
        db = self.ctx.db
        self.started = self.ctx.clock.now()
        self.until_at = _until_at(self.opts.until, self.started)
        started_by = "nightly" if self.kind == "nightly" else "command"
        cur = db.execute("INSERT INTO runs (kind, started_by, started) VALUES (?, ?, ?)",
                         (self.kind, started_by, utc_iso(self.started)))
        self.run_id = cur.lastrowid
        db.commit()
        last = db.execute("SELECT COALESCE(MAX(change_id), 0) FROM changes").fetchone()
        self._watermark = last[0]
        self.run_ctx = copy.copy(self.ctx)
        self.run_ctx.models = _RunModels(self.ctx.models, self)
        self.run_ctx.run_id = self.run_id
        try:
            self._old_handler = signal.signal(signal.SIGTERM, self._on_sigterm)
            self._handler_set = True
        except ValueError:  # not the main thread: no handler of our own
            pass
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        try:
            if exc is not None:
                self.errors.append({"error": f"{exc_type.__name__}: {exc}"})
            self.report = self._finish()
        finally:
            if self._handler_set:
                signal.signal(signal.SIGTERM, self._old_handler
                              if self._old_handler is not None else signal.SIG_DFL)
        return False

    def _on_sigterm(self, signum: int, frame: Any) -> None:
        self._stop_asked = True

    def stopping(self) -> bool:
        """A stop asked (SIGTERM) or already made."""
        return self._stop_asked or self.stopped_by == "stop"

    def on_card(self, work: Callable[[], Any]) -> Any:
        """Do `work` holding a turn on the worker card (RUN-15); with no turn, note it
        (`gave_way`) and return None."""
        try:
            with worker_card_turn(self.ctx, stopping=self.stopping):
                self._on_card = True
                try:
                    return work()
                finally:
                    self._on_card = False
        except NoTurn as e:
            self.gave_way(e)
            return None

    def gave_way(self, e: NoTurn) -> None:
        """No turn on the worker card: stopped while waiting, or no turn tonight."""
        if e.stopped:
            self.halt("stop")
        else:
            self.halt("no_turn")
            self.no_turn = str(e)

    # -- the checks ---------------------------------------------------------------------------

    def halt(self, reason: str) -> None:
        """Stop the run cleanly for `reason`; the job in progress goes back to the queue."""
        self.stopped_by = self.stopped_by or reason
        self._job_halted = True

    def skip(self, reason: str) -> None:
        """Skip the current teacher, keeping the first reason."""
        self._job_skip = self._job_skip or reason

    def cap_reached(self, e: CapReached) -> None:
        if e.cap == "teacher_run":
            self.skip(f"cap {e.cap}: {e}")
        else:
            self.halt(e.cap or "night")

    def _spent(self) -> float:
        row = self.ctx.db.execute("SELECT COALESCE(SUM(dollars), 0) FROM spend WHERE run_id = ?",
                                  (self.run_id,))
        return float(row.fetchone()[0])

    def _stop_reason(self) -> str | None:
        if self._stop_asked:
            return "stop"
        if self.until_at is not None and self.ctx.clock.now() >= self.until_at:
            return "until"
        return None

    def checkpoint(self, estimate: float | None = None) -> None:
        """Before each step: raise `RunStopped` after a SIGTERM, at `--until`, or when a cloud
        call costing up to `estimate` would pass `--max-usd`; give the card back and wait while
        a call is on or a higher job holds it (RUN-15), and stop (`no_turn`) when a higher job
        holds it past `worker_card.max_wait_minutes`."""
        reason = self._stop_reason()
        if reason is None and estimate is not None and self.opts.max_usd is not None:
            if self._spent() + estimate > self.opts.max_usd + 1e-9:
                reason = "max_usd"
        if reason is None:
            reason = self._give_way()
        if reason is not None:
            self.halt(reason)
            raise RunStopped(reason, f"the run stops: {reason}")

    def _give_way(self) -> str | None:
        """While a call is on or (holding the card) a higher job holds it, remove our marker
        and wait; write it again once both are clear. Returns a stop reason, or None."""
        ctx = self.ctx
        if should_pause(ctx) is None and not (self._on_card and holder(ctx) is not None):
            return None
        if self._on_card:
            release_turn(ctx)
        while True:
            why = should_pause(ctx)
            if why is not None:
                began = ctx.clock.now()
                reason = None
                while reason is None and should_pause(ctx) is not None:
                    ctx.clock.sleep(PAUSE_POLL_S)
                    reason = self._stop_reason()
                self.paused.append({"reason": why, "at": utc_iso(began),
                                    "seconds": (ctx.clock.now() - began).total_seconds()})
                if reason is not None:
                    return reason
            elif self._on_card and holder(ctx) is not None:
                try:
                    wait_for_turn(ctx, stopping=self.stopping)
                except NoTurn as e:
                    self.gave_way(e)
                    return self.stopped_by
            else:
                break
        reason = self._stop_reason()  # a stop or --until that came during the wait
        if reason is not None:
            return reason
        if self._on_card:
            take_turn(ctx)
        return None

    # -- the work -----------------------------------------------------------------------------

    def poll(self) -> dict:
        """Ask the library's outbox first (OUT-16), and queue again any library request whose
        job a model stop failed. Never stops the run: a library that doesn't answer is
        reported in `errors` and the run goes on; with no portraits key the poll is skipped."""
        from portraits.delivery.outbox import poll_outbox
        from portraits.pipeline.requests import requeue_waiting_requests

        report = poll_outbox(self.ctx)
        self.outbox_applied += report.settled
        self.requests_refused += [s for s in report.settled if s["outcome"] == "refused"]
        requeued = requeue_waiting_requests(self.ctx)
        if report.error == "no_key":  # not set up for the library: skipped, not an error (ruled)
            return {"skipped": "no key", "requeued": requeued}
        if report.error is not None:
            self.errors.append({"step": "poll", "error": report.error})
        return {**dataclasses.asdict(report), "requeued": requeued}

    def queue_named(self) -> list[str]:
        """`--teachers`: queue those teachers, in order, whatever their last search."""
        return queue_teachers(self.ctx.db, list(self.opts.teachers), self.ctx.clock.now())

    def work(self) -> dict:
        """Work the queue: the highest priority first (the library's requests), then the
        teachers, one job at a time, until it's empty, `--limit` teachers are done, or the run
        stops."""
        db = self.ctx.db
        kinds = load_kinds()
        self.budget = "first_pass" if first_pass_state(db) == "active" else "regular"
        with write_transaction(db):  # we hold the lock: a running job is a stopped run's
            db.execute("UPDATE jobs SET status = 'queued', worker = NULL WHERE status = 'running'")
        worker = f"run-{self.run_id}-{os.getpid()}"
        teachers = 0
        while self.stopped_by is None:
            try:
                self.checkpoint()
            except RunStopped:
                break
            nxt = db.execute("SELECT kind FROM jobs WHERE status = 'queued'"
                             " ORDER BY priority DESC, job_id LIMIT 1").fetchone()
            if nxt is None:
                break
            if (nxt[0] == teacher_job.KIND and self.opts.limit is not None
                    and teachers >= self.opts.limit):
                break
            job = claim(db, worker, self.ctx.clock.now())
            if job is None:
                break
            if job.kind == teacher_job.KIND:
                teachers += 1
            self._run_job(kinds, job, worker)
        return {"jobs": teachers, "stopped_by": self.stopped_by}

    def _run_job(self, kinds: dict, job: Any, worker: str) -> None:
        db = self.ctx.db
        self._job_halted = False
        self._job_skip = None
        teacher_id = job.params.get("teacher_id")
        request_id = job.params.get("request_id")
        was_settled = False
        if job.kind == request_job.KIND:
            if teacher_id is None:
                teacher_id = _request_teacher(db, request_id)
            was_settled = _request_status(db, request_id) in ("done", "refused")
        module = kinds.get(job.kind)
        error = None
        settled = False
        if module is None:
            error = f"no job kind {job.kind!r} is registered"
        else:
            try:
                result = module.run(self.run_ctx, job)
                settled = self._settled_request(job, result, already=was_settled)
                self._after_job(result)
            except CapReached as e:
                self.cap_reached(e)
            except RunStopped as e:
                self.halt(e.reason)
            except TimeBudgetReached:
                self.halt("time_budget")
            except ModelUnavailable as e:
                self.skip(str(e))
            except ModelAnswerInvalid as e:
                self.skip(f"model_answer_invalid: {e}")
            except Exception as e:  # noqa: BLE001 - one job's failure is reported; the run goes on
                error = f"{type(e).__name__}: {e}"
                self.ctx.log.exception("job %s (%s) failed: %s", job.id, job.kind, error)
        named = {"request_id": request_id} if request_id is not None else {}
        if settled:  # the request ended done or refused: its job is finished, whatever the run
            finish(db, job.id, worker=worker)  # noted (a run-wide cap still stops the run)
        elif self._job_halted:
            _requeue(db, job.id)
        elif error is not None:
            fail(db, job.id, error, worker=worker)
            self.errors.append({"job_id": job.id, "kind": job.kind, "teacher_id": teacher_id,
                                **named, "error": error})
        elif self._job_skip is not None:
            fail(db, job.id, self._job_skip, worker=worker)
            self.skipped.append({"teacher_id": teacher_id, **named, "reason": self._job_skip})
        else:
            heartbeat(db, job.id, self.ctx.clock.now(), worker=worker)  # when it was searched
            finish(db, job.id, worker=worker)
            if job.kind == teacher_job.KIND:
                self.teachers_done.append(teacher_id)

    def _settled_request(self, job: Any, result: Any, *, already: bool = False) -> bool:
        """Whether a `request` job's request ended (`done` or `refused`, F-45); a refusal made
        in this job (not `already` settled before it ran, as after a crash) joins
        `requests_refused`. A cap noted during it was the request's: only a run-wide cap's halt
        stays, to stop the rest of the run."""
        if job.kind != request_job.KIND or getattr(result, "status", None) not in ("done",
                                                                                 "refused"):
            return False
        if result.status == "refused" and not already:
            self.requests_refused.append({"item_id": result.request_id, "kind": "request",
                                          "outcome": "refused",
                                          "reason": result.refused_reason})
        self._job_skip = None
        return True

    def _after_job(self, result: Any) -> None:
        """A job that returned may still have stopped part-way: F-23 catches a stop raised
        outside a model call (the chain's time-budget check) and says so in `stopped_by`. When
        the result says the job finished (`stopped_by` None), it's done, and a used time budget
        only ends the run; otherwise a used budget sends the job back to the queue."""
        said = getattr(result, "stopped_by", "unknown")
        detail = getattr(result, "stop_detail", None) or str(said)
        if self._job_halted or self._job_skip is not None:
            return  # already noted by the run's model client
        if said == "model_unavailable":
            self.skip(detail)
        elif said == "model_answer_invalid":  # skipped like an unavailable model: still due
            self.skip(f"model_answer_invalid: {detail}")
        elif said == "cap_reached":
            self.skip(detail)  # a run-wide cap stops the run at the next cloud call
        over = check_time(self.ctx.db, self.ctx.settings, run_id=self.run_id,
                          now=self.ctx.clock.now()).over
        if said == "time_budget_reached" or (over and said is not None):
            self.halt("time_budget")
        elif over:
            self.stopped_by = self.stopped_by or "time_budget"  # finished; the run ends here

    # -- the report ---------------------------------------------------------------------------

    def _finish(self) -> RunReport:
        db = self.ctx.db
        if db.in_transaction:
            db.rollback()  # a job's unfinished writes are not the run's
        rid = self.run_id
        per_teacher: dict[str, float] = {}
        total = 0.0
        for teacher_id, dollars in db.execute(
            "SELECT teacher_id, SUM(dollars) FROM spend WHERE run_id = ? GROUP BY teacher_id"
            " ORDER BY teacher_id", (rid,)
        ).fetchall():
            total += float(dollars)
            if teacher_id is not None:
                per_teacher[teacher_id] = float(dollars)
        seconds = db.execute(
            "SELECT COALESCE(SUM(seconds), 0) FROM worker_time WHERE run_id = ?"
            " AND backend NOT IN ('cloud', 'cpu')", (rid,)).fetchone()[0]
        report = RunReport(
            run_id=rid,
            started=utc_iso(self.started),
            ended=utc_iso(self.ctx.clock.now()),
            teachers_done=list(self.teachers_done),
            portraits=[r[0] for r in db.execute(
                "SELECT portrait_id FROM changes WHERE kind = 'published' AND change_id > ?"
                " ORDER BY change_id", (self._watermark,)).fetchall()],
            spend_usd={"total": total, "per_teacher": per_teacher},
            worker_seconds=float(seconds),
            set_aside=[dict(r) for r in db.execute(
                "SELECT teacher_id, photograph_id, set_aside_reason AS reason FROM photographs"
                " WHERE set_aside_run_id = ? ORDER BY set_aside_at, photograph_id", (rid,))],
            skipped=list(self.skipped),
            outbox_applied=list(self.outbox_applied),
            requests_refused=list(self.requests_refused),
            packages=list(self.packages),
            paused=list(self.paused),
            row_problems=list(self.row_problems),
            suggestions=list(self.suggestions),
            errors=list(self.errors),
            stopped_by=self.stopped_by,
        )
        try:
            body = report.to_dict()
            self.ctx.store.put(report_path(f"run-{rid}.json"),
                               json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8"))
            self.ctx.store.put(report_path(f"run-{rid}.txt"),
                               report_text(body).encode("utf-8"))
        except Exception as e:  # noqa: BLE001 - a report that can't be written is still kept
            self.ctx.log.error("run %s: the report files could not be written: %s", rid, e)
            report.errors.append({"error": f"report files not written: {type(e).__name__}: {e}"})
        counts = {"teachers_done": len(report.teachers_done), "portraits": len(report.portraits),
                  "skipped": len(report.skipped), "set_aside": len(report.set_aside)}
        with write_transaction(db):
            db.execute(
                "UPDATE runs SET ended = ?, counts = ?, errors = ?, stopped_by = ?, report = ?"
                " WHERE run_id = ?",
                (report.ended, json.dumps(counts), json.dumps(report.errors, default=str),
                 report.stopped_by, json.dumps(report.to_dict(), default=str), rid),
            )
        return report


def run_queue(ctx: Any, opts: RunOptions | None = None) -> RunReport:
    """A plain run: take the lock, poll the library's outbox, take a turn on the worker card,
    queue `--teachers`, and work the queue. Raises `RunBusy` when another run holds the lock,
    and `NoTurn` ("no turn tonight", after the run's report is kept) when the worker card
    never came free."""
    opts = opts or RunOptions()
    with run_lock(ctx):
        session = RunSession(ctx, opts)
        with session:
            try:
                session.poll()  # light: before the turn on the worker card
            except Exception as e:  # noqa: BLE001 - the run goes on without new items
                ctx.log.exception("the poll failed: %s", e)
                session.errors.append({"step": "poll", "error": f"{type(e).__name__}: {e}"})

            def queue_and_work() -> None:
                session.queue_named()
                session.work()

            session.on_card(queue_and_work)
    if session.no_turn:
        raise NoTurn(session.no_turn)
    return session.report


# --- the plain-words report ------------------------------------------------------------------

_STOPS = {
    None: "The run ended by itself.",
    "night": "The night's spending cap was reached.",
    "month": "The month's spending cap was reached.",
    "first_pass": "The first pass's spending cap was reached.",
    "max_usd": "The run's own spending limit (--max-usd) was reached.",
    "time_budget": "The night's time on the worker card was used up.",
    "until": "The run reached its end time (--until).",
    "stop": "The run was asked to stop (a stop or the UPS).",
    "no_turn": "The run gave way: no turn on the worker card tonight.",
}


def _skip_label(entry: dict) -> str:
    """Who a skip was: the request (and its teacher), or the teacher."""
    if entry.get("request_id") is not None:
        teacher = entry.get("teacher_id")
        return f"request {entry['request_id']}" + (f" ({teacher})" if teacher else "")
    return str(entry.get("teacher_id") or "unknown")


def report_text(report: dict) -> str:
    """The report in plain words (OUT-06)."""
    lines = [f"Portraits run {report['run_id']}: {report['started']} to {report['ended']}", ""]
    done = report["teachers_done"]
    lines.append(f"Teachers done ({len(done)}): {', '.join(done) or 'none'}")
    lines.append(f"Portraits made ({len(report['portraits'])}): "
                 f"{', '.join(report['portraits']) or 'none'}")
    spend = report["spend_usd"]
    lines.append(f"Cloud spend: ${spend['total']:.2f}")
    for teacher_id, dollars in spend["per_teacher"].items():
        lines.append(f"  {teacher_id}: ${dollars:.2f}")
    lines.append(f"Time on the worker card: {report['worker_seconds'] / 60:.1f} minutes")
    lines.append(f"Set aside ({len(report['set_aside'])}):")
    lines += [f"  {s['teacher_id']}, {s['photograph_id']}: {s['reason']}"
              for s in report["set_aside"]]
    lines.append(f"Skipped ({len(report['skipped'])}):")
    lines += [f"  {_skip_label(s)}: {s['reason']}" for s in report["skipped"]]
    for key, title in (("outbox_applied", "Library items applied"),
                       ("requests_refused", "Requests refused"),
                       ("packages", "Packages made"),
                       ("row_problems", "Authors-list rows reported"),
                       ("suggestions", "Suggested for authors.csv"),
                       ("paused", "Gave way to a call"),
                       ("errors", "Errors")):
        items = report[key]
        lines.append(f"{title} ({len(items)}):")
        lines += [f"  {json.dumps(i, ensure_ascii=False, default=str)}" for i in items]
    lines += ["", _STOPS.get(report["stopped_by"], f"Stopped by {report['stopped_by']}.")]
    return "\n".join(lines) + "\n"
