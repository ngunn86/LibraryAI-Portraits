"""`portraits status [--json]`: where things stand, read from the records only (RUN-05, RUN-14)."""

from __future__ import annotations

import argparse

from portraits.cli.__main__ import Command, CtxFactory
from portraits.control import status


def _arguments(parser: argparse.ArgumentParser) -> None:
    pass


def _run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
    return status(ctx_factory())


COMMAND = Command(name="status", describe="show where things stand", add_arguments=_arguments,
                  run=_run)
