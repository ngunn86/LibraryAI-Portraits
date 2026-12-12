"""A stand-in job kind `request` for F-25's tests (F-45 builds the real one).

The tests add this folder to `portraits.pipeline.jobs.__path__`, so the registry loads it beside
the real kinds. It records each job it runs in `f25_helpers.EVENTS`, with the job's params."""

from __future__ import annotations

import sys

KIND = "request"

RAN: list[dict] = []


def run(ctx, job):
    RAN.append(dict(job.params))
    helpers = sys.modules.get("f25_helpers")
    if helpers is not None:
        helpers.EVENTS.append(("request", job.params.get("request_id"), ctx.clock.now()))
