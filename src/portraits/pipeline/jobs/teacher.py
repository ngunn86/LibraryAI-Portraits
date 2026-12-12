"""The job kind `teacher`: one teacher's search and drafts, by F-23's `process_teacher`."""

from __future__ import annotations

from typing import Any

KIND = "teacher"
PRIORITY = 0  # below the library's requests


def process_teacher(ctx: Any, teacher_id: str, **kw: Any) -> Any:
    """F-23's `process_teacher`, imported when first called; `run` looks this name up each time,
    so a stand-in can take its place."""
    from portraits.pipeline.teacher import process_teacher as process

    return process(ctx, teacher_id, **kw)


def run(ctx: Any, job: Any) -> None:
    """Process the job's teacher. The run reads what was done from the database; the run's
    `ctx` carries its `run_id` and its model checks."""
    process_teacher(ctx, job.params["teacher_id"], run_id=getattr(ctx, "run_id", None))
