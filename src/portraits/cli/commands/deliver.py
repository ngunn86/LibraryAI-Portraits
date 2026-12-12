"""`portraits deliver [--json]`: make the delivery packages and answers waiting (OUT-15)."""

from __future__ import annotations

import argparse
import dataclasses

from portraits.cli.__main__ import EXIT_BUSY, Command, CommandError, CtxFactory
from portraits.delivery.package import make_packages
from portraits.pipeline.run import RunBusy, run_lock


def _arguments(parser: argparse.ArgumentParser) -> None:
    pass


def _run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
    # The run's lock, which the nightly's deliver step holds too: two writers would clash on
    # one package (a temporary file cleared mid-write, a manifest put twice).
    ctx = ctx_factory()
    try:
        with run_lock(ctx):
            return dataclasses.asdict(make_packages(ctx))
    except RunBusy as e:
        raise CommandError("busy", str(e), EXIT_BUSY) from None


COMMAND = Command(name="deliver", describe="make delivery packages", add_arguments=_arguments,
                  run=_run)
