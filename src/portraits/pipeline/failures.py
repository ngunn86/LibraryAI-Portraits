"""Set-asides (PIP-11, PIP-12): a photograph that failed is remembered and never tried again."""

from __future__ import annotations

import sqlite3
from typing import Any

from portraits.db.store import utc_iso

__all__ = ["is_set_aside", "record_failure"]


def record_failure(
    ctx: Any,
    photograph_id: str,
    candidate_id: str | None,
    reason: str,
    *,
    run_id: int | None = None,
) -> None:
    """Set the photograph aside with its reason, date and run, and mark the copy that failed
    (`candidates.outcome = 'set_aside'`), in one transaction."""
    reason = str(reason).strip() or "set aside"
    now = utc_iso(ctx.clock.now())
    with ctx.db:
        ctx.db.execute(
            "UPDATE photographs SET set_aside_reason = ?, set_aside_at = ?, set_aside_run_id = ?"
            " WHERE photograph_id = ?",
            (reason, now, run_id, photograph_id),
        )
        if candidate_id is not None:
            ctx.db.execute(
                "UPDATE candidates SET outcome = 'set_aside', outcome_reason = ?"
                " WHERE candidate_id = ?",
                (reason, candidate_id),
            )


def is_set_aside(db: sqlite3.Connection, photograph_id: str) -> bool:
    row = db.execute(
        "SELECT set_aside_reason FROM photographs WHERE photograph_id = ?", (photograph_id,)
    ).fetchone()
    return row is not None and row[0] is not None
