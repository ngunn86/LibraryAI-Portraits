"""Taking turns on the worker card: the `busy.d` markers and the call marker (RUN-15)."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

# the workstation's jobs that come before the tool on the worker card (the hand-off's list)
HIGHER = ("sermon", "music", "library", "enlarge")
OWN = "portraits"
POLL_S = 30.0  # proposed: how often a wait looks at the markers again


class NoTurn(Exception):
    """No turn on the worker card: the wait limit passed ("no turn tonight"), or the run was
    asked to stop while it waited (`stopped`)."""

    def __init__(self, message: str, *, stopped: bool = False) -> None:
        super().__init__(message)
        self.stopped = stopped


def busy_dir(ctx: Any) -> Path:
    return Path(ctx.settings.value("paths.busy_dir"))


def call_marker(ctx: Any) -> Path:
    return Path(ctx.settings.value("paths.call_marker"))


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # another account's process: alive
        return True
    return True


def marker_live(path: Path) -> bool:
    """Whether the marker at `path` stands: it exists and its process lives. A marker without a
    readable process id stands (another job may write none); one whose process is gone doesn't."""
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    try:
        pid = int(text.split()[0])
    except (IndexError, ValueError):
        return True
    return pid > 0 and _alive(pid)


def holder(ctx: Any) -> str | None:
    """The first higher job holding the worker card, or None."""
    folder = busy_dir(ctx)
    return next((name for name in HIGHER if marker_live(folder / name)), None)


def should_pause(ctx: Any) -> str | None:
    """Why the run must not start its next step: a call is on (`call-on` exists); else None."""
    marker = call_marker(ctx)
    if marker.exists():
        return f"a call is on ({marker})"
    return None


def _write_marker(path: Path) -> None:
    """Our process id into `path`, written under a temporary name and renamed into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(f"{os.getpid()}\n")
        os.chmod(tmp, 0o644)  # the workstation's other accounts read it
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _remove_own(path: Path) -> None:
    """Remove our marker, only if it still holds our process id."""
    try:
        if path.read_text(encoding="utf-8").strip() == str(os.getpid()):
            path.unlink()
    except FileNotFoundError:
        pass


def wait_for_turn(ctx: Any, *, stopping: Callable[[], bool] = lambda: False) -> None:
    """Wait (on `ctx.clock`) while a higher job's marker stands; raise `NoTurn` past
    `worker_card.max_wait_minutes`, or at once (`stopped`) when `stopping()` turns true."""
    limit = float(ctx.settings.value("worker_card.max_wait_minutes")) * 60.0
    started = ctx.clock.now()
    while (name := holder(ctx)) is not None:
        if stopping():
            raise NoTurn("stopped while waiting for the worker card", stopped=True)
        waited = (ctx.clock.now() - started).total_seconds()
        if waited >= limit:
            raise NoTurn(
                f"no turn tonight: the {name} job held the worker card for "
                f"{waited / 60:.0f} minutes (worker_card.max_wait_minutes)"
            )
        ctx.clock.sleep(min(POLL_S, limit - waited))


def release_turn(ctx: Any) -> None:
    """Give the card back mid-run: remove `busy.d/portraits` if it is ours."""
    _remove_own(busy_dir(ctx) / OWN)


def take_turn(ctx: Any) -> None:
    """Hold the card again after giving it back: write `busy.d/portraits` (our process id)."""
    _write_marker(busy_dir(ctx) / OWN)


@contextmanager
def worker_card_turn(ctx: Any, *, stopping: Callable[[], bool] = lambda: False) -> Iterator[None]:
    """Wait for a turn, then hold `busy.d/portraits` (our process id) until the block ends.

    A `portraits` marker left by a process that's gone is replaced. Past the wait limit, raises
    `NoTurn` ("no turn tonight") without writing the marker."""
    wait_for_turn(ctx, stopping=stopping)
    marker = busy_dir(ctx) / OWN
    _write_marker(marker)
    try:
        yield
    finally:
        _remove_own(marker)
