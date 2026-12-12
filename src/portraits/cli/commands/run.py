"""`portraits run [--teachers ID[,ID…]] [--limit N] [--max-usd N] [--until HH:MM] [--dry-run]
[--nightly] [--json]`: work the queue, or the night's run (RUN-05, RUN-08)."""

from __future__ import annotations

import argparse
import dataclasses
import re

from portraits.cli.__main__ import EXIT_BUSY, EXIT_USAGE, Command, CommandError, CtxFactory
from portraits.pipeline.nightly import nightly
from portraits.pipeline.run import RunBusy, RunOptions, plan_run, run_queue
from portraits.pipeline.turns import NoTurn

_HHMM = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")


def _teachers(text: str) -> tuple[str, ...]:
    ids = tuple(t.strip() for t in text.split(",") if t.strip())
    if not ids:
        raise argparse.ArgumentTypeError("give at least one teacher id")
    return tuple(dict.fromkeys(ids))


def _positive_int(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text!r}") from None
    if n < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return n


def _dollars(text: str) -> float:
    try:
        n = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not n >= 0 or n == float("inf"):
        raise argparse.ArgumentTypeError("must be 0 or more")
    return n


def _hhmm(text: str) -> str:
    if not _HHMM.fullmatch(text):
        raise argparse.ArgumentTypeError(f"not a UTC time HH:MM: {text!r}")
    return text


def _arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--teachers", type=_teachers, default=(), metavar="ID[,ID...]",
                        help="queue these teachers first, whatever their last search")
    parser.add_argument("--limit", type=_positive_int, metavar="N",
                        help="at most N teachers this run")
    parser.add_argument("--max-usd", type=_dollars, metavar="N",
                        help="stop before this run's cloud spend would pass N dollars")
    parser.add_argument("--until", type=_hhmm, metavar="HH:MM",
                        help="stop at this UTC time (the first after the run starts)")
    parser.add_argument("--dry-run", action="store_true",
                        help="show the plan and its estimates; change nothing")
    parser.add_argument("--nightly", action="store_true",
                        help="the night's run: sync, queue those due, run, copy the database")


def _run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
    opts = RunOptions(teachers=args.teachers, limit=args.limit, max_usd=args.max_usd,
                      until=args.until, dry_run=args.dry_run, nightly=args.nightly)
    ctx = ctx_factory()
    if opts.teachers:
        known = {r[0] for r in ctx.db.execute("SELECT teacher_id FROM teachers")}
        unknown = [t for t in opts.teachers if t not in known]
        if unknown:
            raise CommandError("unknown_teacher", f"no such teacher: {', '.join(unknown)}",
                               EXIT_USAGE)
    if opts.dry_run:
        return dataclasses.asdict(plan_run(ctx, opts))
    try:
        if opts.nightly:
            return nightly(ctx, opts).to_dict()
        return run_queue(ctx, opts).to_dict()
    except RunBusy as e:
        raise CommandError("busy", str(e), EXIT_BUSY) from None
    except NoTurn as e:
        raise CommandError("no_turn", str(e), EXIT_BUSY) from None


COMMAND = Command(name="run", describe="make portraits", add_arguments=_arguments, run=_run)
