"""F-59's checks, part 4: no web pages and no server (RUN-14, D-75, D-77).

Check covered here, with the card's failure example ("a module in `src/portraits/` that opens a
listening socket fails the card"): no module in `src/portraits/` imports `http.server`,
`socketserver` or a web framework, or binds a listening socket.

How it's checked (the test author's choice):
- **statically**, every `.py` file under `src/portraits/` is parsed (`ast`): no `import` or
  `from ... import` of a server or web framework module (`FORBIDDEN_MODULES` below, a module or
  any of its submodules), no string naming one of the standard library's servers (an
  `importlib.import_module("http.server")`),
  and no call of a listening name (`LISTENING_CALLS`: `.bind(`, `.listen(`, `serve_forever`,
  `create_server`, `start_server`, `make_server`, `run_simple`, ...). `socket` itself is allowed
  (architecture.md lists it), for connecting only;
- the scanner is shown to catch each kind of offence in a stand-in module written under the
  test's own folder (the failure example), and to pass a clean one;
- **at run time**, importing every module of the `portraits` package binds and listens on no
  socket (`socket.socket.bind` and `listen` are watched while they're imported).
"""

from __future__ import annotations

import ast
import importlib
import pkgutil
import socket
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src" / "portraits"

FORBIDDEN_MODULES = (
    "http.server", "socketserver", "wsgiref", "xmlrpc.server",
    "flask", "fastapi", "django", "aiohttp", "starlette", "bottle", "tornado", "uvicorn",
    "hypercorn", "gunicorn", "waitress", "sanic", "falcon", "cherrypy", "quart", "litestar",
    "werkzeug", "pyramid", "twisted", "gradio", "streamlit", "dash", "panel", "nicegui",
)
STDLIB_SERVERS = ("http.server", "socketserver", "wsgiref", "xmlrpc.server")
LISTENING_CALLS = (
    "bind", "listen", "serve_forever", "create_server", "start_server", "start_unix_server",
    "make_server", "run_simple", "serve", "run_app",
)


def _forbidden(module: str | None) -> bool:
    if not module:
        return False
    return any(module == m or module.startswith(m + ".") for m in FORBIDDEN_MODULES)


def scan(path: Path) -> list[str]:
    """What in the module at `path` imports a server or web framework, or listens."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        where = f"{path.name}:{getattr(node, 'lineno', 0)}"
        if isinstance(node, ast.Import):
            found += [f"{where} imports {a.name}" for a in node.names if _forbidden(a.name)]
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and _forbidden(node.module):
                found.append(f"{where} imports from {node.module}")
            elif node.level == 0 and node.module in ("http", "xmlrpc"):
                found += [f"{where} imports {node.module}.{a.name}" for a in node.names
                          if _forbidden(f"{node.module}.{a.name}")]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if any(node.value.strip() == m or node.value.strip().startswith(m + ".")
                   for m in STDLIB_SERVERS):
                found.append(f"{where} names {node.value!r}")
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else (
                func.id if isinstance(func, ast.Name) else None)
            if name in LISTENING_CALLS:
                found.append(f"{where} calls {name}()")
    return found


def test_f59_no_module_in_src_portraits_imports_a_server_or_web_framework_or_binds_a_listening_socket():  # noqa: E501
    files = sorted(SRC.rglob("*.py"))
    assert len(files) > 40, "the scan really covers the package"
    found = [hit for f in files for hit in scan(f)]
    assert found == []


@pytest.mark.parametrize("source", [
    "import http.server\n",
    "from http.server import HTTPServer\n",
    "from http import server\n",
    "import socketserver\n",
    "from flask import Flask\n",
    "import fastapi.routing\n",
    "import importlib\nimportlib.import_module('http.server')\n",
    "import socket\ns = socket.socket()\ns.bind(('127.0.0.1', 0))\ns.listen()\n",
    "import socket\nsocket.create_server(('127.0.0.1', 0))\n",
    "import asyncio\nasyncio.start_server(None, '127.0.0.1', 0)\n",
])
def test_f59_a_module_that_opens_a_listening_socket_or_imports_a_server_fails_the_scan(
    tmp_path, source
):
    module = tmp_path / "listening.py"
    module.write_text(source, encoding="utf-8")
    assert scan(module), source


def test_f59_a_module_that_only_connects_passes_the_scan(tmp_path):
    module = tmp_path / "client_only.py"
    module.write_text(
        "import socket\nimport http.client\n"
        "def ask(host):\n"
        "    with socket.create_connection((host, 443), timeout=5) as s:\n"
        "        return s.getpeername()\n",
        encoding="utf-8")
    assert scan(module) == []


def test_f59_importing_every_module_of_the_package_binds_no_socket(monkeypatch):
    import portraits

    seen: list[str] = []
    real_bind, real_listen = socket.socket.bind, socket.socket.listen

    def bind(self, address):
        seen.append(f"bind {address!r}")
        return real_bind(self, address)

    def listen(self, *args):
        seen.append("listen")
        return real_listen(self, *args)

    monkeypatch.setattr(socket.socket, "bind", bind)
    monkeypatch.setattr(socket.socket, "listen", listen)

    names = [m.name for m in pkgutil.walk_packages(portraits.__path__, "portraits.")]
    assert "portraits.control" in names
    for name in names:
        if name.endswith("__main__") and name in sys.modules:
            continue
        importlib.import_module(name)
    assert seen == []
