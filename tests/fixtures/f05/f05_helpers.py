"""F-05's test helpers: the library stand-in loaded by path, package folders and answers built from
the contracts' own samples, and a plain HTTP client for the stand-in's outbox.

Nothing here is product code, and nothing is recorded: see this folder's README. Loaded by F-05's
acceptance tests by file path, under the module name `f05_helpers`.

- `load_tool()`: `tools/library_standin.py` loaded by file path as the module `library_standin`
  (`tools/` is not a package).
- `samples()`: deep copies of the contract's samples, through F-03's helpers
  (`tests/fixtures/f03/cases.py`, read-only): `packages` (the two sample manifests), `answers`
  (the three sample answers) and `reissue` (v2 of the first package, from check_contracts.py).
- `variant(manifest, n, ...)`: the first sample's manifest as another portrait of the same
  teacher (`charles-fillmore-<n>`, package `-v1`), checked against the contract.
- `put_package(outgoing, manifest)`: F-03's `build_package_folder` (files whose bytes, sizes and
  SHA-256s fit the manifest, then `manifest.json`).
- `put_answer(outgoing, doc, name=None)`: `<outgoing>/_answers/<name or item_id>.json`.
- `get_outbox(standin, ...)`: `GET <standin.url>/api/v2/portraits/outbox` with httpx, never through
  a proxy (the test setup clears them; `trust_env=False` as well).
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import httpx

REPO = Path(__file__).resolve().parents[3]
TOOL = REPO / "tools" / "library_standin.py"
F03_CASES = REPO / "tests" / "fixtures" / "f03" / "cases.py"
OUTBOX_PATH = "/api/v2/portraits/outbox"
OUTBOX_CONTRACT = "nexus portraits outbox 1"
TID = "charles-fillmore"


def standin_key() -> str:
    """The fake portraits key, built at run time (no secret-shaped literal in the tree)."""
    return "-".join(["f05", "test", "portraits", "key", "4b8d2e"])


def _load(name: str, path: Path):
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


def load_tool():
    return _load("library_standin", TOOL)


def cases():
    return _load("f05_f03_cases", F03_CASES)


def samples() -> dict[str, Any]:
    ns = cases().load_check_contracts()
    return {
        "packages": copy.deepcopy(ns["PACKAGE_SAMPLE"]["packages"]),
        "answers": copy.deepcopy(ns["PACKAGE_SAMPLE"]["answers"]),
        "reissue": copy.deepcopy(ns["REISSUE"]),
    }


def check(kind: str, doc: Any) -> list[str]:
    from portraits.delivery.contract import check_against_contract

    return check_against_contract(kind, doc)


def variant(manifest: dict, n: int, *, made: str, replaces: str | None = None,
            replaces_waiting: str | None = None, request_id: str | None = None) -> dict:
    """`manifest` as portrait `charles-fillmore-<n>`, its first package, its own photograph."""
    m = copy.deepcopy(manifest)
    pid = f"{TID}-{n}"
    m["package"] = f"{pid}-v1"
    m["supersedes"] = None
    m["request_id"] = request_id
    m["made"] = made
    m["portrait"]["portrait_id"] = pid
    m["portrait"]["photograph_id"] = f"cand-f05-photograph-{n}"
    m["portrait"]["replaces"] = replaces
    m["portrait"]["replaces_waiting"] = replaces_waiting
    problems = check("manifest", m)
    assert problems == [], f"the test's own manifest for {pid} is invalid: {problems}"
    return m


def put_package(outgoing: Path, manifest: dict) -> Path:
    folder, _ = cases().build_package_folder(outgoing, manifest)
    return folder


def put_answer(outgoing: Path, doc: dict, name: str | None = None) -> Path:
    folder = outgoing / "_answers"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name or doc['item_id']}.json"
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return path


def tree(folder: Path) -> dict[str, bytes]:
    return cases().tree(folder)


def get_outbox(standin: Any, *, key: str | None = "default", after: str | None = None,
               limit: int | None = None, headers: dict | None = None) -> httpx.Response:
    """One outbox request; `key="default"` sends the stand-in's key, None sends no header."""
    params: dict[str, Any] = {}
    if after is not None:
        params["after"] = after
    if limit is not None:
        params["limit"] = limit
    sent = dict(headers or {})
    if key is not None:
        sent.setdefault("Authorization",
                        f"Bearer {standin_key() if key == 'default' else key}")
    return httpx.get(standin.url + OUTBOX_PATH, params=params, headers=sent, timeout=10,
                     trust_env=False)


def page_of(item: dict) -> dict:
    """One item alone in an outbox page, to check an item against the contract."""
    return {"contract": OUTBOX_CONTRACT, "items": [item], "next_cursor": item["cursor"],
            "more": False}


def queue_by_id(report: Any) -> dict[str, dict]:
    return {entry["portrait_id"]: entry for entry in report.queue}
