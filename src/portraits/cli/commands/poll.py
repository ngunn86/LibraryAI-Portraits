"""`portraits poll [--json]`: ask the library's outbox for its decisions and requests (OUT-16)."""

from __future__ import annotations

import argparse
import dataclasses

from portraits.cli.__main__ import Command, CommandError, CtxFactory
from portraits.delivery.outbox import poll_outbox

_ERRORS = {
    "no_key": "LIBRARY_PORTRAITS_KEY is missing from the secrets file; nothing was asked",
    "key_off": "the library refused the portraits key (switched off or replaced)",
    "out_of_scope": "the library says this key isn't the portraits key",
    "unreachable": "the library can't be reached",
}


def _arguments(parser: argparse.ArgumentParser) -> None:
    pass


def _run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
    # Light: no lock and no worker card. Each item is settled in its own transaction, so a run
    # polling at the same time only finds the other's items as duplicates.
    report = poll_outbox(ctx_factory())
    if report.error is not None:
        said = _ERRORS.get(report.error, f"the poll stopped: {report.error}")
        raise CommandError(report.error, f"{said}; {report.applied} item(s) applied before it,"
                           " and the cursor is kept")
    return dataclasses.asdict(report)


COMMAND = Command(name="poll", describe="ask the library for its decisions and requests",
                  add_arguments=_arguments, run=_run)
