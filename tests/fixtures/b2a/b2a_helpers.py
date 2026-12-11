"""Helpers for batch B2a's regression tests (Neon 2.1, 2.2 host part, 2.9 CAPTCHA part).

- `load_f06_helpers()`: F-06's merged helpers (`tests/fixtures/f06/f06_helpers.py`), read-only.
- `StandInProxy`: a stand-in HTTP proxy on 127.0.0.1, port 0 (the port it kept is `.port`). It
  counts every connection it accepts (`.connections`) and the first line each sent (`.lines`),
  then answers 403 and closes, so nothing it's sent goes further.
"""

from __future__ import annotations

import importlib.util
import socketserver
import sys
import threading
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1]


def load_f06_helpers():
    name = "f06_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = FIXTURES / "f06" / "f06_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _ProxyHandler(socketserver.StreamRequestHandler):
    def handle(self):
        server = self.server
        with server.lock:
            server.connections += 1
        line = self.rfile.readline(4096)
        with server.lock:
            server.lines.append(line.decode("latin-1", "replace").strip())
        self.wfile.write(
            b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        )


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class StandInProxy:
    def __enter__(self):
        self.server = _Server(("127.0.0.1", 0), _ProxyHandler)
        self.server.lock = threading.Lock()
        self.server.connections = 0
        self.server.lines = []
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    @property
    def connections(self) -> int:
        with self.server.lock:
            return self.server.connections

    @property
    def lines(self) -> list[str]:
        with self.server.lock:
            return list(self.server.lines)

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
