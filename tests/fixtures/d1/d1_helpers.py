"""Helpers for review batch D1's regression tests (Neon 5.1: the live context).

A "live install" (`make_live_install`) is set up only the way the workstation sets one up: the
`PORTRAITS_*` environment variables and files in the test's own folder, never a `ctx_factory`:
- folders `db/`, `work/`, `archive/`, `busy.d/`, `models/` under `tmp_path`;
- `PORTRAITS_DB` (`db/portraits.db`), `PORTRAITS_ARCHIVE`, `PORTRAITS_WORK`;
- `PORTRAITS_ENV_FILE` -> `secrets.env` (mode 600; fake values built at run time, with
  `USER_AGENT_CONTACT`);
- `PORTRAITS_LOCAL_SETTINGS` -> `local.toml`: the paths (`paths.busy_dir`, `paths.call_marker`,
  `paths.models_dir`, `paths.env_file`), the stand-in endpoints, the library's made-up host,
  F-56's two tiny ONNX models with their SHA-256s, and the edit fallback on;
- with `servers=True`, F-22's stand-in llama-server and ComfyUI on 127.0.0.1, port 0;
- with `db=True`, the database made by F-04's `open_db` (WAL) and `migrate`, filled with F-22's
  fixture records (`fill_status_db`), then closed.

It reuses F-22's helpers (`tests/fixtures/f22/f22_helpers.py`) and F-56's ONNX stand-ins,
read-only.

The spies (`ConnSpy`, `HttpSpy`) note every SQLite connection and every F-06 `HttpClient` made
while a command runs, so a test can check that each was closed once `main()` returned.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parent


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


F22 = _load("f22_helpers", FIXTURES / "f22" / "f22_helpers.py")

CONTACT = "portraits-tests@example.org"


def fake_secrets() -> dict[str, str]:
    return {
        "GITHUB_TOKEN": "-".join(["d1", "fake", "github", "token", "h3j9"]),
        "LIBRARY_PORTRAITS_KEY": "-".join(["d1", "fake", "portraits", "key", "p5r1"]),
    }


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def write_local_settings(path: Path, values: dict[str, Any]) -> Path:
    lines = [f"{name} = {_toml_value(v)}" for name, v in values.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@dataclass
class LiveInstall:
    tmp: Path
    db_path: Path
    env_file: Path
    local_file: Path
    secrets: dict[str, str]
    llama: Any = None
    comfy: Any = None
    extra: list = field(default_factory=list)

    def close(self) -> None:
        for server in (self.llama, self.comfy):
            if server is not None:
                server.__exit__(None, None, None)


def make_live_install(tmp_path: Path, monkeypatch, *, servers: bool = True,
                      db: bool = True) -> LiveInstall:
    from portraits.db.store import migrate, open_db

    for name in ("db", "work", "archive", "busy.d", "models"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "db" / "portraits.db"
    monkeypatch.setenv("PORTRAITS_DB", str(db_path))
    monkeypatch.setenv("PORTRAITS_ARCHIVE", str(tmp_path / "archive"))
    monkeypatch.setenv("PORTRAITS_WORK", str(tmp_path / "work"))
    monkeypatch.delenv("LIBRARY_API_URL", raising=False)

    secrets = fake_secrets()
    env_file = F22.write_secrets(tmp_path / "secrets.env",
                                 {"USER_AGENT_CONTACT": CONTACT, **secrets})
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))

    h56 = F22.f56()
    upscaler = h56.make_upscaler_onnx(tmp_path / "models" / "upscaler-standin.onnx")
    matte = h56.make_matter_onnx(tmp_path / "models" / "matte-standin.onnx", size=1024)

    llama = comfy = None
    llama_port = comfy_port = 9  # nothing listens (servers=False): such checks fail, never hang
    if servers:
        llama = F22.StandInServer("llama").__enter__()
        comfy = F22.StandInServer("comfyui").__enter__()
        llama_port, comfy_port = llama.port, comfy.port

    local_file = write_local_settings(tmp_path / "local.toml", {
        "paths.db": str(db_path),
        "paths.archive_root": str(tmp_path / "archive"),
        "paths.work_dir": str(tmp_path / "work"),
        "paths.models_dir": str(tmp_path / "models"),
        "paths.env_file": str(env_file),
        "paths.busy_dir": str(tmp_path / "busy.d"),
        "paths.call_marker": str(tmp_path / "call-on"),
        "models.local.endpoint": f"http://127.0.0.1:{llama_port}/v1",
        "models.comfyui.endpoint": f"http://127.0.0.1:{comfy_port}",
        "library.api_base": F22.LIBRARY_API,
        "restore.upscaler.file": str(upscaler),
        "restore.upscaler.sha256": F22.sha256_of(upscaler),
        "restore.matte.file": str(matte),
        "restore.matte.sha256": F22.sha256_of(matte),
        "restore.edit_fallback.enabled": True,
        "models.cloud.enabled": False,
    })
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(local_file))

    if db:
        conn = open_db(db_path)
        try:
            migrate(conn)
            F22.fill_status_db(conn)
            conn.commit()
        finally:
            conn.close()

    return LiveInstall(tmp=tmp_path, db_path=db_path, env_file=env_file, local_file=local_file,
                       secrets=secrets, llama=llama, comfy=comfy)


# --- spies ---------------------------------------------------------------------------------


class ConnSpy:
    """Notes every connection `sqlite3.connect` returns while installed (`install(monkeypatch)`)."""

    def __init__(self) -> None:
        self.conns: list[sqlite3.Connection] = []
        self.targets: list[str] = []

    def install(self, monkeypatch) -> ConnSpy:
        real = sqlite3.connect

        def connect(database, *args, **kwargs):
            conn = real(database, *args, **kwargs)
            self.conns.append(conn)
            self.targets.append(str(database))
            return conn

        monkeypatch.setattr(sqlite3, "connect", connect)
        return self

    def still_open(self) -> list[str]:
        """The targets of the connections that still answer a query."""
        open_ = []
        for conn, target in zip(self.conns, self.targets, strict=True):
            try:
                conn.execute("SELECT 1")
            except sqlite3.ProgrammingError:  # "Cannot operate on a closed database."
                continue
            open_.append(target)
        return open_


class HttpSpy:
    """Notes every F-06 `HttpClient` made, and every `close()` called on one."""

    def __init__(self) -> None:
        self.made: list[Any] = []
        self.closed: list[int] = []

    def install(self, monkeypatch) -> HttpSpy:
        from portraits.net import client as net

        real_init = net.HttpClient.__init__
        real_close = net.HttpClient.close
        spy = self

        def init(self, *args, **kwargs):
            real_init(self, *args, **kwargs)
            spy.made.append(self)

        def close(self):
            spy.closed.append(id(self))
            return real_close(self)

        monkeypatch.setattr(net.HttpClient, "__init__", init)
        monkeypatch.setattr(net.HttpClient, "close", close)
        return self

    def not_closed(self) -> list[Any]:
        return [c for c in self.made if id(c) not in self.closed]


def run_main(capsys, argv: list[str]):
    """`main(argv)` with no `ctx_factory`: the default, live context."""
    from portraits.cli.__main__ import main

    capsys.readouterr()
    code = main(argv)
    captured = capsys.readouterr()
    return F22.Answer(code, captured.out, captured.err)


def applied_migrations(db_path: Path) -> set[str]:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
    finally:
        conn.close()


def journal_mode(db_path: Path) -> str:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
    finally:
        conn.close()
