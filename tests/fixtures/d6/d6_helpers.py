"""Helpers for review batch D6's regression tests (Neon's Phase 5 audit: 5.3, 5.14, 5.15, 5.16,
5.20): loading other cards' fixture helpers by path (read only), a stand-in llama-server on
loopback that lists the model ids a test names, and a writer connection for adding rows to a
fixture database file.
"""

from __future__ import annotations

import http.server
import importlib.util
import json
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parent

LOCAL_MODEL = "qwen3.8-27b"  # the committed models.local.model
ALTERNATE = "gemma-4-31b"  # the committed models.steps.draft_check.alternate


def load(name: str, path: Path):
    """Load a fixture helper module by file path, once per process."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def f22():
    return load("f22_helpers", FIXTURES / "f22" / "f22_helpers.py")


def f45():
    return load("f45_helpers", FIXTURES / "f45" / "f45_helpers.py")


def f59():
    return load("f59_helpers", FIXTURES / "f59" / "f59_helpers.py")


# --- a llama-server stand-in that lists the ids it is given -----------------------------------


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # quiet
        pass

    def _send(self, status: int, body: Any) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):  # noqa: N802
        with self.server.lock:
            self.server.seen.append(("GET", self.path))
            ids = list(self.server.ids)
        if self.path.split("?", 1)[0].rstrip("/") == "/v1/models":
            self._send(200, {"object": "list", "data": [
                {"id": i, "object": "model", "owned_by": "llamacpp"} for i in ids]})
            return
        self._send(404, {"error": {"code": 404, "message": "not found"}})

    def do_POST(self):  # noqa: N802
        with self.server.lock:
            self.server.seen.append(("POST", self.path))
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        self._send(500, {"error": "the D6 stand-in takes no POST"})


class ModelList:
    """A stand-in llama-server on 127.0.0.1, port 0 (the port it kept), whose `GET /v1/models`
    lists `ids`. `endpoint` is its `models.local.endpoint`; `.seen` lists (method, path)."""

    def __init__(self, ids: list[str]) -> None:
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.daemon_threads = True
        self.httpd.ids = list(ids)
        self.httpd.seen = []
        self.httpd.lock = threading.Lock()
        self.port = self.httpd.server_address[1]
        self.endpoint = f"http://127.0.0.1:{self.port}/v1"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def set_ids(self, ids: list[str]) -> None:
        with self.httpd.lock:
            self.httpd.ids = list(ids)

    @property
    def seen(self) -> list[tuple[str, str]]:
        with self.httpd.lock:
            return list(self.httpd.seen)

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(5)


# --- adding rows to a fixture database file ----------------------------------------------------


def writer(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def insert(conn: sqlite3.Connection, table: str, **values: Any) -> int:
    names = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    cur = conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})",  # noqa: S608
                       tuple(values.values()))
    return cur.lastrowid
