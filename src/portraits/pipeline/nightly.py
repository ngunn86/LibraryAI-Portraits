"""The night's run (RUN-08): each step in `STEPS`, in order; only the run step takes a turn on
the worker card."""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from portraits.db.store import backup_db
from portraits.delivery.package import make_packages
from portraits.files import system_path
from portraits.pipeline.run import (
    RunOptions,
    RunReport,
    RunSession,
    first_pass_spent,
    first_pass_state,
    queue_teachers,
    run_lock,
    set_first_pass_state,
    teachers_due,
)
from portraits.pipeline.turns import NoTurn
from portraits.sources.rights_log import export_rights_csv
from portraits.teachers.enrich import export_suggestions_csv
from portraits.teachers.github import fetch_authors_csv
from portraits.teachers.sync import sync_teachers

KEEP_COPIES = 14  # RUN-16
_COPY = re.compile(r"portraits-[0-9]{4}-[0-9]{2}-[0-9]{2}\.db")


@dataclass
class NightlyResult:
    steps: list[dict]
    report: RunReport | None

    def to_dict(self) -> dict:
        return {"steps": self.steps,
                "report": self.report.to_dict() if self.report is not None else None}


# --- the steps: each takes the run's session and returns what it did ------------------------


def sync_step(session: RunSession) -> dict:
    """Sync the teacher list from GitHub, enriching teachers without ids or years (IN-12, IN-13)."""
    ctx = session.ctx
    token = ctx.env.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is missing from the secrets file; the list wasn't read")
    text, commit = fetch_authors_csv(ctx.http, token, ctx.settings)
    report = sync_teachers(ctx.db, text, client=ctx.http, commit=commit,
                           now=ctx.clock.now(), enrich=True)
    session.row_problems = list(report.row_problems)
    session.suggestions = [
        {"teacher_id": r["teacher_id"], **json.loads(r["suggestion"])}
        for r in ctx.db.execute("SELECT teacher_id, suggestion FROM teachers WHERE on_list = 1"
                                " AND suggestion IS NOT NULL ORDER BY teacher_id")
    ]
    csv_text = export_suggestions_csv(ctx.db)
    if csv_text.count("\n") > 1:  # more than the header
        ctx.store.put(system_path("suggested-authors.csv"), csv_text.encode("utf-8"))
    return {"commit": commit, "added": report.added, "left_list": report.left_list,
            "row_problems": len(report.row_problems)}


def poll_step(session: RunSession) -> dict:
    """Ask the library's outbox for its decisions and requests (OUT-16): requests become
    priority jobs before the teachers are queued."""
    return session.poll()


def queue_step(session: RunSession) -> dict:
    """Start the first pass on the first nightly (RUN-04), then queue `--teachers` and the
    teachers due a search (RUN-02), none twice."""
    db = session.ctx.db
    state = first_pass_state(db)
    if state == "not_started":
        set_first_pass_state(db, state := "active")
    if state == "active" and first_pass_spent(db) >= float(
        session.ctx.settings.value("budgets.first_pass")
    ):
        set_first_pass_state(db, state := "done")
    now = session.ctx.clock.now()
    queued = session.queue_named()
    queued += queue_teachers(db, teachers_due(db, now, session.ctx.settings), now)
    return {"queued": queued, "first_pass_state": state}


def run_step(session: RunSession) -> dict:
    """Work the queue, holding a turn on the worker card (RUN-15; with no turn tonight the run
    is stored as `no_turn` and the other steps still run); the first pass is done once the
    queue empties or its spend reaches its cap (RUN-04)."""
    db = session.ctx.db
    result = session.on_card(session.work) or {"jobs": 0, "stopped_by": session.stopped_by}
    if first_pass_state(db) == "active":
        left = db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued', 'running')")
        cap = float(session.ctx.settings.value("budgets.first_pass"))
        if (left.fetchone()[0] == 0 or session.stopped_by == "first_pass"
                or first_pass_spent(db) >= cap):
            set_first_pass_state(db, "done")
    return {**result, "teachers_done": len(session.teachers_done),
            "first_pass_state": first_pass_state(db)}


def deliver_step(session: RunSession) -> dict:
    """Make the packages and answers waiting (OUT-15), behind `delivery.after_nightly`."""
    if not session.ctx.settings.value("delivery.after_nightly"):
        return {"skipped": "delivery.after_nightly is off"}
    result = make_packages(session.ctx)
    session.packages += list(result.made)  # the run's report lists them (OUT-06)
    return dataclasses.asdict(result)


def backup_step(session: RunSession) -> dict:
    """Copy the database into `System/portraits-<YYYY-MM-DD>.db` (SQLite's backup API, the
    run's UTC date), keeping the 14 newest copies (RUN-16)."""
    folder = Path(session.ctx.paths.archive_root) / "System"
    dest = backup_db(session.ctx.db, folder / f"portraits-{session.started.date().isoformat()}.db")
    copies = sorted(p for p in folder.iterdir() if _COPY.fullmatch(p.name))
    removed = []
    for old in copies[:-KEEP_COPIES]:
        old.unlink()
        removed.append(old.name)
    return {"copy": dest.name, "removed": removed}


def rights_log_step(session: RunSession) -> dict:
    """Write the whole rights log to `System/rights-log.csv` (SRC-12), through the store, whose
    files are 0640."""
    text = export_rights_csv(session.ctx.db)
    session.ctx.store.put(system_path("rights-log.csv"), text.encode("utf-8"))
    return {"rows": text.count("\n") - 1}


STEPS: list[tuple[str, Callable[[RunSession], dict | None]]] = [
    ("sync", sync_step),
    ("poll", poll_step),
    ("queue", queue_step),
    ("run", run_step),
    ("deliver", deliver_step),
    ("backup", backup_step),
    ("rights_log", rights_log_step),
]


def nightly(ctx: Any, opts: RunOptions | None = None) -> NightlyResult:
    """The night's run: the lock, then each step in `STEPS` (only `run` holds the worker card).
    A step that fails is reported and the next goes on; after a stop (SIGTERM) the rest are
    skipped. Raises `RunBusy` when another run holds the lock, and `NoTurn` after keeping the
    report when the run step had no turn."""
    opts = dataclasses.replace(opts or RunOptions(), nightly=True)
    steps: list[dict] = []
    with run_lock(ctx):
        session = RunSession(ctx, opts, kind="nightly")
        with session:
            for name, step in STEPS:
                steps.append({"name": name, **_do(session, name, step)})
    if session.no_turn:
        raise NoTurn(session.no_turn)
    return NightlyResult(steps, session.report)


def _do(session: RunSession, name: str, step: Callable[[RunSession], dict | None]) -> dict:
    if session.stopping():
        return {"skipped": "stop"}
    try:
        return step(session) or {}
    except Exception as e:  # noqa: BLE001 - one step's failure is reported; the night goes on
        error = f"{type(e).__name__}: {e}"
        session.ctx.log.exception("nightly step %s failed: %s", name, error)
        session.errors.append({"step": name, "error": error})
        return {"error": error}
