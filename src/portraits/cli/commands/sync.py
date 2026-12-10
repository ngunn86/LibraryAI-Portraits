"""`portraits sync [--json]`: read authors.csv through GitHub and sync the teachers (IN-12)."""

from __future__ import annotations

import argparse
import dataclasses

from portraits.cli.__main__ import Command, CommandError, CtxFactory
from portraits.teachers.authors import AuthorsFileError
from portraits.teachers.github import GitHubReadError, fetch_authors_csv
from portraits.teachers.sync import sync_teachers


def _arguments(parser: argparse.ArgumentParser) -> None:
    pass


def _run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
    ctx = ctx_factory()
    token = ctx.env.get("GITHUB_TOKEN")
    if not token:
        raise CommandError("missing_secret", "GITHUB_TOKEN is missing from the secrets file")
    try:
        text, commit = fetch_authors_csv(ctx.http, token, ctx.settings)
        report = sync_teachers(ctx.db, text, client=ctx.http, commit=commit,
                               now=ctx.clock.now())
    except GitHubReadError as e:
        raise CommandError("github", str(e)) from None
    except AuthorsFileError as e:
        raise CommandError(e.reason, f"{e.reason}: {e}; the teachers are unchanged") from None
    return dataclasses.asdict(report)


COMMAND = Command(name="sync", describe="read the teacher list", add_arguments=_arguments,
                  run=_run)
