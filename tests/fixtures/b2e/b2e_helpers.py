"""Helpers for B2E's regression tests (Neon 2.6, 2.7, 2.9 survey part).

They reuse F-35's helpers read-only (`tests/fixtures/f35/f35_helpers.py`: the mock transport,
the fake clock, `make_client`, teacher rows, `authors_csv`), and add a transport that answers
from F-35's recorded files and this folder's (`recorded/*.json`, same format).
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent
F35 = FIXTURES.parent / "f35"


def _load_f35():
    name = "f35_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, F35 / "f35_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


f35 = _load_f35()


class Transport(f35.Transport):
    """F-35's transport, also answering this folder's `recorded/*.json`."""

    def __init__(self):
        super().__init__()
        for path in sorted((FIXTURES / "recorded").glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.responses[f35.normalise_url(doc["url"])] = doc


def make_client(tmp_path: Path, transport, *, name: str = "client"):
    return f35.make_client(tmp_path, transport, name=name)


def sync(conn, text: str, tmp_path: Path, *, name: str, commit: str, now, enrich: bool):
    """F-31's `sync_teachers` over a fresh transport and an empty cache; returns
    `(report, transport)`."""
    from portraits.teachers.sync import sync_teachers

    transport = Transport()
    client = make_client(tmp_path, transport, name=name)
    report = sync_teachers(conn, text, client=client, commit=commit, now=now, enrich=enrich)
    return report, transport


open_db = f35.open_db
insert_teacher = f35.insert_teacher
teacher = f35.teacher
authors_csv = f35.authors_csv
