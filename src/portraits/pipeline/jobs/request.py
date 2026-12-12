"""The job kind `request`: one library request's work, by F-45's `handle_request` (IN-06)."""

from __future__ import annotations

from typing import Any

from portraits.delivery.outbox import REQUEST_KIND, REQUEST_PRIORITY

KIND = REQUEST_KIND
PRIORITY = REQUEST_PRIORITY  # ahead of the teachers (RUN-02)


def run(ctx: Any, job: Any) -> Any:
    """Work the job's request; F-45's `RequestOutcome` (its `stopped_by` is None: finished)."""
    from portraits.pipeline.requests import handle_request

    return handle_request(ctx, job.params["request_id"])
