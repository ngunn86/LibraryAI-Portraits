"""What the nexus-ai app's Portraits section shows: `status(ctx)`, from the records (RUN-14)."""

from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

from portraits import __version__
from portraits.config import RECIPE_VERSION, SECRET_NAMES
from portraits.db.store import utc_iso
from portraits.models.ledger import _month_bounds, _night_window
from portraits.pipeline.run import LOCK_FILE
from portraits.pipeline.turns import OWN, busy_dir, marker_live

STUCK_MINUTES = 60  # claude: a running job not heard from for this long is listed as stuck
SUMMARY_LISTS = ("teachers_done", "portraits", "set_aside", "skipped", "packages", "errors")
MASK = "[secret]"
RUN_KINDS = "('run', 'nightly')"  # the runs status reports: `run` and `run --nightly` (5.3)
PROC_LOCKS = Path("/proc/locks")  # Linux's table of the locks held


def status(ctx: Any) -> dict:
    """Where things stand, as one JSON-ready dict (the shape is `cli/schemas/status.schema.json`).

    Reads the database, the settings, the run lock, the `busy.d` marker and the trial folders;
    makes no request, writes nothing and never touches `ctx.store`, so it can run while a run
    holds the database."""
    db, s = ctx.db, ctx.settings
    now = ctx.clock.now()
    last, row_problems = _last_run(db)
    answer = {
        "running": _running(ctx),
        "last_run": last,
        "cloud": {"enabled": bool(s.value("models.cloud.enabled"))},
        "spend": _spend(ctx, now),
        "worker_card": _worker_card(ctx, now),
        "packages": _packages(db),
        "versions": {"recipe": RECIPE_VERSION, "code": __version__},
        "waiting": {
            "teachers_to_identify": _teachers_to_identify(db),
            "held_originals": [
                {"candidate_id": r["candidate_id"], "teacher_id": r["teacher_id"],
                 "source": r["source"], "licence": r["licence"]}
                for r in db.execute(
                    "SELECT candidate_id, teacher_id, source, licence FROM candidates"
                    " WHERE verdict = 'held' ORDER BY teacher_id, candidate_id")
            ],
            "row_problems": row_problems,
            "stuck_jobs": _stuck_jobs(db, now),
            "outbox": _outbox(db),
            "refused_requests": [
                {"item_id": r["request_id"], "kind": r["kind"],
                 "refused_reason": r["refused_reason"]}
                for r in db.execute(
                    "SELECT request_id, kind, refused_reason FROM requests"
                    " WHERE status = 'refused' ORDER BY request_id")
            ],
            "failed_portraits": [
                {"portrait_id": r["portrait_id"], "teacher_id": r["teacher_id"]}
                for r in db.execute(
                    "SELECT portrait_id, teacher_id FROM portraits WHERE status = 'failed'"
                    " ORDER BY portrait_id")
            ],
            "packages_not_made": _packages_not_made(db),
            "board": _board(ctx),
        },
    }
    return _mask(answer, [v for v in (ctx.env.get(n) for n in SECRET_NAMES) if v])


# --- running and the last run -----------------------------------------------------------------


def _lock_held(work_dir: Path, locks_file: Path = PROC_LOCKS) -> bool:
    """Whether a run holds F-25's run lock, found without taking any lock (a shared lock would
    make a run starting at that moment exit busy): the kernel's lock table lists an exclusive
    `flock` (`FLOCK ... WRITE`) on the lock file's device and inode. False when the lock file
    doesn't exist or the table can't be read (not known to be running)."""
    try:
        st = os.stat(Path(work_dir) / LOCK_FILE)
        table = Path(locks_file).read_text(encoding="ascii", errors="replace")
    except OSError:
        return False
    # /proc/locks writes the device as hex major:minor and the inode in decimal
    wanted = f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}:{st.st_ino}"
    for line in table.splitlines():
        fields = line.split()
        if len(fields) < 6 or fields[1] == "->":  # a waiter's line, not a lock held
            continue
        if fields[1] == "FLOCK" and fields[3] == "WRITE" and fields[5] == wanted:
            return True
    return False


def _running(ctx: Any) -> dict | None:
    if not _lock_held(ctx.paths.work_dir):
        return None
    db = ctx.db
    run = db.execute("SELECT run_id, started FROM runs WHERE kind IN " + RUN_KINDS +
                     " AND ended IS NULL ORDER BY run_id DESC LIMIT 1").fetchone()
    job = db.execute("SELECT params, step FROM jobs WHERE status = 'running'"
                     " ORDER BY heartbeat_at DESC, job_id DESC LIMIT 1").fetchone()
    # The lock without an open run row: `deliver`, or the nightly's steps before its run.
    return {
        "run_id": run["run_id"] if run else None,
        "since": run["started"] if run else None,
        "teacher_id": _teacher_of(job["params"]) if job else None,
        "step": job["step"] if job else None,
        "marker": marker_live(busy_dir(ctx) / OWN),
    }


def _last_run(db: Any) -> tuple[dict | None, list]:
    """The newest finished run or nightly (never a survey), and its report's row problems
    (IN-02)."""
    row = db.execute("SELECT run_id, started, ended, stopped_by, report FROM runs"
                     " WHERE kind IN " + RUN_KINDS + " AND ended IS NOT NULL"
                     " ORDER BY ended DESC, run_id DESC LIMIT 1").fetchone()
    if row is None:
        return None, []
    report = _json(row["report"])
    if not isinstance(report, dict):
        report = {}
    summary: dict[str, Any] = {k: len(report.get(k) or []) for k in SUMMARY_LISTS}
    spend = report.get("spend_usd")
    summary["spend_usd"] = float(spend.get("total") or 0) if isinstance(spend, dict) else 0.0
    problems = report.get("row_problems") or []
    last = {"run_id": row["run_id"], "started": row["started"], "ended": row["ended"],
            "stopped_by": row["stopped_by"], "summary": summary}
    return last, problems if isinstance(problems, list) else []


# --- spend, worker-card time and packages -------------------------------------------------------


def _sum(db: Any, sql: str, params: tuple) -> float:
    return round(float(db.execute(sql, params).fetchone()[0]), 6)


def _spend(ctx: Any, now: Any) -> dict:
    """Counted as F-17's ledger counts its caps; the sub-budgets count in none of the three."""
    db, s = ctx.db, ctx.settings
    night = _night_window(db, s, None, now)
    month = _month_bounds(now)
    regular = "SELECT COALESCE(SUM(dollars), 0) FROM spend WHERE budget = 'regular'"
    state = db.execute("SELECT value FROM app_settings WHERE key = 'first_pass_state'").fetchone()
    return {
        "tonight": {"usd": _sum(db, regular + " AND at >= ? AND at < ?", night),
                    "cap_usd": float(s.value("budgets.night"))},
        "month": {"usd": _sum(db, regular + " AND at >= ? AND at < ?", month),
                  "cap_usd": float(s.value("budgets.month"))},
        "first_pass": {
            "usd": _sum(db, "SELECT COALESCE(SUM(dollars), 0) FROM spend"
                        " WHERE budget = 'first_pass'", ()),
            "cap_usd": float(s.value("budgets.first_pass")),
            "state": state[0] if state and state[0] else "not_started",
        },
    }


def _worker_card(ctx: Any, now: Any) -> dict:
    """Tonight's model time on the worker card: every backend but cloud and cpu (RUN-15)."""
    seconds = _sum(ctx.db, "SELECT COALESCE(SUM(seconds), 0) FROM worker_time"
                   " WHERE backend NOT IN ('cloud', 'cpu') AND at >= ? AND at < ?",
                   _night_window(ctx.db, ctx.settings, None, now))
    return {"tonight_minutes": round(seconds / 60.0, 3),
            "budget_minutes": float(ctx.settings.value("worker_card.max_minutes_per_night"))}


def _shipped() -> set[str]:
    """The packages the ship job has recorded as shipped in the archive's `Shipping/`. Its record
    is the workstation's to define (Q-30, D-80) and isn't yet, so none is read: until it is,
    every package counts as not shipped."""
    return set()


def _packages(db: Any) -> dict:
    made = [r[0] for r in db.execute("SELECT package FROM packages WHERE kind = 'package'")]
    answers = db.execute("SELECT COUNT(*) FROM packages WHERE kind = 'answer'").fetchone()[0]
    shipped = _shipped()
    return {"made": len(made), "answers": int(answers),
            "not_shipped": sum(1 for p in made if p not in shipped)}


# --- waiting for you ----------------------------------------------------------------------------


def _teachers_to_identify(db: Any) -> list[dict]:
    """IN-13, IN-04, SRC-06a: on the list with a suggestion, with refused list ids (never
    searched, so even with both years), or with no Wikidata id, no LoC id and not both years."""
    rows = db.execute(
        "SELECT teacher_id, name, suggestion FROM teachers WHERE on_list = 1 AND ("
        " suggestion IS NOT NULL OR ids_from = 'refused' OR (wikidata_qid IS NULL"
        " AND lcnaf_id IS NULL AND (born IS NULL OR died IS NULL))) ORDER BY teacher_id")
    return [{"teacher_id": r["teacher_id"], "name": r["name"],
             "suggestion": _json(r["suggestion"])} for r in rows]


def _stuck_jobs(db: Any, now: Any) -> list[dict]:
    """Failed jobs no newer done job of the same kind and target resolved (5.14), and running
    ones not heard from for over STUCK_MINUTES."""
    cutoff = utc_iso(now - timedelta(minutes=STUCK_MINUTES))
    newest_done: dict[tuple[str, str], int] = {}
    for r in db.execute("SELECT job_id, kind, params FROM jobs WHERE status = 'done'"):
        target = _target_of(r["kind"], r["params"])
        if target is not None:
            key = (r["kind"], target)
            newest_done[key] = max(newest_done.get(key, 0), r["job_id"])
    rows = db.execute(
        "SELECT job_id, kind, status, params, error FROM jobs WHERE status = 'failed'"
        " OR (status = 'running' AND COALESCE(heartbeat_at, created) < ?) ORDER BY job_id",
        (cutoff,))
    stuck = []
    for r in rows:
        target = _target_of(r["kind"], r["params"])
        if (r["status"] == "failed" and target is not None
                and newest_done.get((r["kind"], target), 0) > r["job_id"]):
            continue  # resolved by a newer done job
        stuck.append({"job_id": r["job_id"], "kind": r["kind"], "status": r["status"],
                      "teacher_id": _teacher_of(r["params"]), "error": r["error"]})
    return stuck


def _outbox(db: Any) -> list[dict]:
    """The library's items that couldn't apply (IN-07, IN-08)."""
    rows = db.execute(
        "SELECT decision_id AS item_id, kind, status FROM library_decisions"
        " WHERE status IN ('conflict', 'invalid')"
        " UNION ALL SELECT request_id AS item_id, kind, status FROM requests"
        " WHERE status IN ('conflict', 'invalid') ORDER BY item_id")
    return [{"item_id": r["item_id"], "kind": r["kind"], "status": r["status"]} for r in rows]


def _packages_not_made(db: Any) -> list[dict]:
    """The `changes` entries after F-58's cursor whose package or answer wasn't made: a package
    the validator refused stays here, while later entries made behind a held cursor don't
    (5.14). A portrait's change counts as made by a package made at or after it."""
    row = db.execute("SELECT value FROM app_settings WHERE key = 'deliver_cursor'").fetchone()
    cursor = int(row[0]) if row and row[0] else 0
    rows = db.execute(
        "SELECT c.change_id, c.kind, c.portrait_id, c.item_id FROM changes c"
        " WHERE c.change_id > ?"
        " AND NOT (c.kind = 'published' AND EXISTS (SELECT 1 FROM packages p"
        "  WHERE p.kind = 'package' AND p.portrait_id = c.portrait_id AND p.made >= c.at))"
        " AND NOT (c.kind = 'answered' AND EXISTS (SELECT 1 FROM packages p"
        "  WHERE p.kind = 'answer' AND p.item_id = c.item_id))"
        " ORDER BY c.change_id", (cursor,))
    return [{"change_id": r["change_id"], "kind": r["kind"], "portrait_id": r["portrait_id"],
             "item_id": r["item_id"]} for r in rows]


def _board(ctx: Any) -> dict | None:
    """The newest trial or side-by-side (TRI-05, AC-07), with its files' paths when they exist."""
    row = ctx.db.execute("SELECT trial_run_id, kind, started, ended FROM trial_runs"
                         " ORDER BY started DESC, trial_run_id DESC LIMIT 1").fetchone()
    if row is None:
        return None
    folder = Path(ctx.paths.archive_root) / "trial" / row["trial_run_id"]

    def found(name: str) -> str | None:
        path = folder / name
        return str(path) if path.is_file() else None

    return {"trial_run_id": row["trial_run_id"], "kind": row["kind"], "started": row["started"],
            "ended": row["ended"], "board_json": found("board.json"),
            "result_json": found("result.json")}


# --- small helpers ------------------------------------------------------------------------------


def _json(text: Any) -> Any:
    if text is None:
        return None
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _teacher_of(params: Any) -> str | None:
    value = _json(params)
    teacher = value.get("teacher_id") if isinstance(value, dict) else None
    return teacher if isinstance(teacher, str) else None


def _target_of(kind: Any, params: Any) -> str | None:
    """What a job works on: its request for a `request` job, otherwise its teacher."""
    value = _json(params)
    if not isinstance(value, dict):
        return None
    target = value.get("request_id" if kind == "request" else "teacher_id")
    return target if isinstance(target, str) else None


def _mask(value: Any, secrets: list[str]) -> Any:
    """`value` with every secret's value masked in every string (IN-11): a job's error can
    quote one."""
    if not secrets:
        return value
    if isinstance(value, str):
        for secret in sorted(secrets, key=len, reverse=True):
            value = value.replace(secret, MASK)
        return value
    if isinstance(value, dict):
        return {k: _mask(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v, secrets) for v in value]
    return value
