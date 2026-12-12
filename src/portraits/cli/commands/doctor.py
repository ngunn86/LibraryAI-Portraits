"""`portraits doctor [--network] [--json]`: the install's health, spending nothing (RUN-12)."""

from __future__ import annotations

import argparse
import dataclasses

from portraits.cli.__main__ import Command, CommandError, CtxFactory
from portraits.config import ConfigError
from portraits.doctor import run_doctor


def _arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--network", action="store_true",
                        help="also ask the sources, GitHub and the library (a read only)")


def _run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
    import portraits

    try:
        ctx = ctx_factory()
    except ConfigError as e:  # a setting or the secrets file stops start-up; the message names it
        raise CommandError("config", f"doctor couldn't start (portraits {portraits.__version__}):"
                           f" {e}") from None
    report = run_doctor(ctx, network=args.network)
    result = dataclasses.asdict(report)
    if report.failed:
        problems = "; ".join(f"{c.name}: {c.detail}" for c in report.checks if not c.ok)
        raise CommandError("failed", f"doctor found {len(report.failed)} problem(s)"
                           f" (portraits {report.version}): {problems}", result=result)
    return result


COMMAND = Command(name="doctor", describe="check the install", add_arguments=_arguments, run=_run)
