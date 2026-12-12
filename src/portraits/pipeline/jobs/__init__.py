"""The job registry: each module in this folder is a job kind, with `KIND` and `run(ctx, job)`."""

from __future__ import annotations

import importlib
import pkgutil
from types import ModuleType


def load_kinds() -> dict[str, ModuleType]:
    """Import every module found on this package's `__path__` (looked at each call, so kinds
    added later are found) and return them by their `KIND`. Two modules with one kind, or a
    module without `KIND` and `run`, is an error."""
    kinds: dict[str, ModuleType] = {}
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda i: i.name):
        module = importlib.import_module(f"{__name__}.{info.name}")
        kind = getattr(module, "KIND", None)
        if not isinstance(kind, str) or not callable(getattr(module, "run", None)):
            raise TypeError(f"job module {module.__name__} must export KIND and run(ctx, job)")
        if kind in kinds:
            raise ValueError(f"two job modules define the kind {kind!r}")
        kinds[kind] = module
    return kinds
