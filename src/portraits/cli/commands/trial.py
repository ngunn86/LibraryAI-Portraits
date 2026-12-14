"""`portraits trial [--side-by-side] [--examples] [--count N] [--json]`: the recipe trial, the
examples, or the local-against-cloud side-by-side (TRI-01..TRI-09, AC-07)."""

from __future__ import annotations

import argparse

from portraits.cli.__main__ import EXIT_BUSY, EXIT_USAGE, Command, CommandError, CtxFactory
from portraits.pipeline.run import RunBusy
from portraits.pipeline.side_by_side import run_side_by_side
from portraits.pipeline.trial import NoSurvey, TrialOptions, run_trial
from portraits.pipeline.turns import NoTurn


def _positive_int(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text!r}") from None
    if n < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return n


def _arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--side-by-side", action="store_true",
                        help="compare each model step locally and in the cloud (AC-07)")
    parser.add_argument("--examples", action="store_true",
                        help="the owner's three examples only (budget trial_examples)")
    parser.add_argument("--count", type=_positive_int, metavar="N",
                        help="survey originals in the set (default 20; 30 for --side-by-side);"
                        " curated ones are always kept")


def _run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
    if args.side_by_side and args.examples:
        raise CommandError("usage", "--side-by-side and --examples can't be used together",
                           EXIT_USAGE)
    opts = TrialOptions(examples=args.examples, side_by_side=args.side_by_side,
                        count=args.count)
    ctx = ctx_factory()
    try:
        out = run_side_by_side(ctx, opts) if opts.side_by_side else run_trial(ctx, opts)
    except RunBusy as e:  # a run or another trial holds the run lock (Neon 5.7)
        raise CommandError("busy", str(e), EXIT_BUSY) from None
    except NoTurn as e:
        raise CommandError("no_turn", str(e), EXIT_BUSY) from None
    except NoSurvey as e:
        raise CommandError("no_survey", str(e)) from None
    return {
        "trial_run_id": out.trial_run_id,
        "kind": out.kind,
        "stopped_by": out.stopped_by,
        "result_json": None if out.result_json is None else str(out.result_json),
        "board_json": None if out.board_json is None else str(out.board_json),
    }


COMMAND = Command(name="trial", describe="run the recipe trial", add_arguments=_arguments,
                  run=_run)
