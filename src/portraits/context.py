"""The context every pipeline function takes (`ctx`): records, settings, clock, log and ports."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from portraits.config import Env, Paths, Settings, load_settings, paths
from portraits.db.store import open_test_db

# --- the ports (filled by F-06, F-17 and F-37) ----------------------------------------------


class PortRefused(RuntimeError):
    """A port the context wasn't given was called (tests pass their own, or nothing is reached)."""


class HttpPort(Protocol):
    """The outbound client (F-06's `net/client.py`)."""

    def get(self, url: str, **kw: Any) -> Any: ...

    def get_json(self, url: str, **kw: Any) -> Any: ...

    def post_json(self, url: str, body: Any, **kw: Any) -> Any: ...


class ModelPort(Protocol):
    """The model client (F-17's `models/client.py`)."""

    def call(self, step: str, **kw: Any) -> Any: ...


class StorePort(Protocol):
    """The archive file store (F-37's `files.py`)."""

    def put(self, rel_path: str, data: bytes) -> Any: ...

    def get(self, rel_path: str) -> bytes: ...

    def exists(self, rel_path: str) -> bool: ...

    def check(self) -> Any: ...


class RefusingPort:
    """A port whose every method raises `PortRefused`, touching nothing."""

    def __init__(self, port: str) -> None:
        self._port = port

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)

        def refuse(*args: Any, **kw: Any) -> Any:
            raise PortRefused(f"ctx.{self._port}.{name} was called, but no {self._port} was given")

        return refuse

    def __repr__(self) -> str:
        return f"RefusingPort({self._port!r})"


# --- clocks ---------------------------------------------------------------------------------


class Clock(Protocol):
    def now(self) -> datetime: ...

    def time(self) -> float: ...

    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class SystemClock:
    """The real clock."""

    def now(self) -> datetime:
        return datetime.now(UTC)

    def time(self) -> float:
        return time.time()

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)


class FakeClock:
    """A clock that moves only when told: `advance(seconds)`, or `sleep`, which returns at once."""

    def __init__(self, now: datetime | None = None) -> None:
        now = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC) if now is None else now
        if now.tzinfo is None:
            raise ValueError("FakeClock needs a timezone-aware datetime")
        self._now = now
        self._mono = 0.0
        self._lock = threading.Lock()

    def now(self) -> datetime:
        with self._lock:
            return self._now

    def time(self) -> float:
        return self.now().timestamp()

    def monotonic(self) -> float:
        with self._lock:
            return self._mono

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("a clock doesn't go back")
        with self._lock:
            self._now += timedelta(seconds=seconds)
            self._mono += seconds

    def sleep(self, seconds: float) -> None:
        self.advance(max(0.0, seconds))


# --- the log --------------------------------------------------------------------------------


class SilentLog:
    """A log that prints nothing and keeps `(level, message)` in `records`, for tests to read."""

    def __init__(self) -> None:
        self.records: list[tuple[str, str]] = []

    def _add(self, level: str, msg: Any, args: tuple) -> None:
        text = str(msg) % args if args else str(msg)
        self.records.append((level, text))

    def debug(self, msg: Any, *args: Any, **kw: Any) -> None:
        self._add("debug", msg, args)

    def info(self, msg: Any, *args: Any, **kw: Any) -> None:
        self._add("info", msg, args)

    def warning(self, msg: Any, *args: Any, **kw: Any) -> None:
        self._add("warning", msg, args)

    def error(self, msg: Any, *args: Any, **kw: Any) -> None:
        self._add("error", msg, args)

    def exception(self, msg: Any, *args: Any, **kw: Any) -> None:
        self._add("error", msg, args)


# --- the context ----------------------------------------------------------------------------


@dataclass
class Ctx:
    db: sqlite3.Connection
    env: Env
    settings: Settings
    paths: Paths
    clock: Clock
    log: Any
    http: HttpPort
    models: ModelPort
    store: StorePort


_PARTS = ("db", "env", "settings", "paths", "clock", "log", "http", "models", "store")


def make_test_ctx(**parts: Any) -> Ctx:
    """A context for tests: each part given is used as is; the rest are safe defaults
    (a migrated in-memory database, a fake clock, a silent log, the settings with the test's
    paths, the placeholder contact, and ports that refuse every call)."""
    unknown = sorted(set(parts) - set(_PARTS))
    if unknown:
        raise TypeError(f"make_test_ctx got unknown parts: {unknown}")
    settings = parts["settings"] if "settings" in parts else load_settings()
    defaults = {
        "settings": lambda: settings,
        "paths": lambda: paths(settings, os.environ),
        "env": Env.for_tests,
        "db": open_test_db,
        "clock": FakeClock,
        "log": SilentLog,
        "http": lambda: RefusingPort("http"),
        "models": lambda: RefusingPort("models"),
        "store": lambda: RefusingPort("store"),
    }
    return Ctx(**{name: parts[name] if name in parts else defaults[name]() for name in _PARTS})
