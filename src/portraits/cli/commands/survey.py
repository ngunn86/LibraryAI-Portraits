"""`portraits survey [--teacher ID] [--json]`: what every registered source would find (SRC-14)."""

from __future__ import annotations

import argparse
import dataclasses

import httpx

from portraits.cli.__main__ import Command, CommandError, CtxFactory
from portraits.net.client import HttpStatusError, TooManyRedirectsError
from portraits.pipeline.survey import run_survey, survey_teachers
from portraits.sources.registry import load_sources
from portraits.sources.wikidata import WikidataError

# A source's request that failed: no answer, a timeout, too many redirects, an error status,
# or an answer Wikidata's reader couldn't use.
_REQUEST_ERRORS = (httpx.HTTPError, TooManyRedirectsError, HttpStatusError, WikidataError)


def _arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--teacher", metavar="ID", help="survey this teacher only")


def _run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
    ctx = ctx_factory()
    teachers = survey_teachers(ctx.db, args.teacher)
    if args.teacher is not None and not teachers:
        raise CommandError("unknown_teacher", f"no teacher {args.teacher!r} is on the list")
    sources = load_sources()
    try:
        report = run_survey(ctx.db, sources, teachers, client=ctx.http, now=ctx.clock.now())
    except _REQUEST_ERRORS as e:
        raise CommandError("source", f"a source's request failed: {e}; nothing was kept") from None
    return dataclasses.asdict(report)


COMMAND = Command(name="survey", describe="survey the sources' coverage", add_arguments=_arguments,
                  run=_run)
