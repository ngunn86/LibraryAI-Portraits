"""The context every pipeline function takes (`ctx`): records, settings, clock, log and ports."""

from __future__ import annotations

import copy
import logging
import os
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from portraits.config import ConfigError, Env, Paths, Settings, load_settings, paths, read_env
from portraits.db.store import migrate, open_db, open_db_read_only, open_test_db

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


class UnavailablePort:
    """A part the read-only context couldn't build (`status`, `doctor`): every use raises
    `PortRefused` with the reason, so `doctor` reports it as a failed check, never at start-up."""

    def __init__(self, port: str, reason: str) -> None:
        self._port = port
        self._reason = reason

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        raise PortRefused(f"ctx.{self._port} is unavailable: {self._reason}")

    def __repr__(self) -> str:
        return f"UnavailablePort({self._port!r})"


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
    # what open_ctx opened, for close(); not copied by dataclasses.replace (a scratch context)
    _owned: list = field(default_factory=list, init=False, repr=False, compare=False)

    def close(self) -> None:
        """Close what `open_ctx` opened (the database connection, the HTTP client); safe to call
        twice, and a no-op on a test context."""
        owned, self._owned = self._owned, []
        for part in reversed(owned):
            part.close()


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


# --- the live context (Neon 5.1) ------------------------------------------------------------


def secrets_path(settings: Settings) -> Path:
    """The secrets file as `load_settings` resolves it: $PORTRAITS_ENV_FILE, else
    `paths.env_file` (IN-11)."""
    return Path(os.environ.get("PORTRAITS_ENV_FILE") or settings.value("paths.env_file"))


def _settings_without_secrets() -> Settings:
    """`load_settings()` with an empty secrets file: the read-only context's settings when the
    secrets file can't be read, so `doctor` still checks the rest. Raises the settings' own
    ConfigError if they are at fault."""
    from portraits import config

    data = copy.deepcopy(config._COMMITTED)
    config._apply_local(data, config._local_file(None))
    for key, committed in config._COMMITTED.items():
        config._check_types(data.get(key), committed, key)
    config._check_values(data, Env())
    return Settings(data)


def _settings_and_env(read_only: bool) -> tuple[Settings, Env]:
    try:
        settings = load_settings()
    except ConfigError as error:
        if not read_only:
            raise
        try:
            settings = _settings_without_secrets()
        except ConfigError:
            # load_settings' error names the real problem (an empty secrets file can fail
            # checks of its own, such as the cloud key's)
            raise error from None
        try:
            read_env(secrets_path(settings))
        except ConfigError:
            return settings, Env()  # the secrets file was at fault: doctor reports it
        raise error from None
    return settings, read_env(secrets_path(settings))


def open_ctx(*, read_only: bool = False) -> Ctx:
    """The real context, from the environment alone: the settings, the secrets file, the paths,
    the system clock, the `portraits` logger, F-06's live HTTP client, F-17's model client,
    F-37's archive store and the database. Close it with `ctx.close()`.

    `read_only=False` (the writing commands): the database is opened with `open_db` (made when
    missing) and migrated; any part that can't be built raises.
    `read_only=True` (`status`, `doctor`; RUN-12, RUN-14): the database is opened read-only, no
    migration is applied and no file or folder is made; a missing database, folder or an
    unreadable secrets file leaves that part unavailable instead of raising, so `doctor`
    reports it as a failed check. Only a bad setting still raises ConfigError.
    """
    from portraits.files import ArchiveStore
    from portraits.models.client import make_model_client
    from portraits.net.client import make_http_client

    settings, env = _settings_and_env(read_only)
    p = paths(settings, os.environ)
    clock = SystemClock()
    owned: list = []

    def part(name: str, build: Any) -> Any:
        try:
            return build()
        except (ConfigError, OSError, sqlite3.Error) as e:
            if not read_only:
                raise
            return UnavailablePort(name, f"{type(e).__name__}: {e}")

    def database() -> Any:
        if read_only:
            if not Path(p.db).is_file():
                return UnavailablePort("db", f"no database file at {p.db}")
            conn = open_db_read_only(p.db)
            owned.append(conn)
            return conn
        conn = open_db(p.db)
        owned.append(conn)
        migrate(conn)
        return conn

    def http() -> Any:
        # the cache folder is made only when an answer is first cached, never here
        client = make_http_client(settings, env, clock=clock, cache_dir=p.work_dir / "http-cache")
        owned.append(client)
        return client

    try:
        ctx = Ctx(db=part("db", database), env=env, settings=settings, paths=p, clock=clock,
                  log=logging.getLogger("portraits"), http=part("http", http),
                  models=RefusingPort("models"),
                  store=part("store", lambda: ArchiveStore(p.archive_root)))
        ctx._owned = owned
        ctx.models = part("models", lambda: make_model_client(ctx))
    except BaseException:
        for opened in reversed(owned):
            opened.close()
        raise
    return ctx
