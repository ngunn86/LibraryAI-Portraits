"""`portraits deliver [--json]`: make the delivery packages and answers waiting (OUT-15)."""

from __future__ import annotations

import argparse
import dataclasses

from portraits.cli.__main__ import Command, CtxFactory
from portraits.delivery.package import make_packages


def _arguments(parser: argparse.ArgumentParser) -> None:
    pass


def _run(args: argparse.Namespace, ctx_factory: CtxFactory) -> dict:
    return dataclasses.asdict(make_packages(ctx_factory()))


COMMAND = Command(name="deliver", describe="make delivery packages", add_arguments=_arguments,
                  run=_run)
