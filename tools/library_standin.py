"""The library stand-in: a fake intake for packages and answers, and a fake outbox on loopback.

It plays Library-AI from the other side (OUT-10, AC-03), for tests, the end-to-end gate (F-26)
and the owner on the workstation. It imports nothing from the tool but the contract checks.

- `intake(outgoing_dir)` takes packages from a folder laid out as the tool's `Outgoing/`
  (`<teacher_id>/<package>/` and `_answers/<item_id>.json`) as the ship account would deliver
  them, copies each taken package to `<intake_dir>/portraits/<teacher_id>/<package>/`, and keeps
  the library's queue (the contract's "What the library does with a package"). It never changes
  `outgoing_dir`.
- `start()` serves `GET /api/v2/portraits/outbox` on `127.0.0.1` by "nexus portraits outbox 1",
  with the items added by `add_decision` and `add_request`.

Run: `python tools/library_standin.py --outgoing <dir> [--port N] --key <key>`.
"""

from __future__ import annotations

import argparse
import hmac
import json
import re
import shutil
import socketserver
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

try:
    from portraits.delivery.contract import check_against_contract, validate_package_folder
except ImportError:  # run from a checkout without the package installed
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from portraits.delivery.contract import check_against_contract, validate_package_folder

OUTBOX_PATH = "/api/v2/portraits/outbox"
OUTBOX_CONTRACT = "nexus portraits outbox 1"
DECISIONS = ("approve", "turn_down", "set_main", "correct")
REQUESTS = ("try_again", "another_original", "try_link")
CURSOR = re.compile(r"^[A-Za-z0-9_.~-]{0,200}$")


@dataclass
class IntakeReport:
    """One intake pass: what it took, skipped, refused and left waiting, and the queue after it."""

    taken: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    refused: dict[str, list[str]] = field(default_factory=dict)
    answers: list[str] = field(default_factory=list)
    queue: list[dict] = field(default_factory=list)
    # packages naming a portrait or package not taken yet: they wait for the next pass
    waiting: list[str] = field(default_factory=list)


def _when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


class LibraryStandin:
    """The library, as far as the portraits tool can see it."""

    def __init__(self, key: str, intake_dir: str | Path, *, port: int = 0) -> None:
        self._key = key
        self.intake_dir = Path(intake_dir)
        self.port = port
        self.url: str | None = None
        self.too_old: set[str] = set()  # cursors the outbox answers 410 for (filled by tests)
        self.answers: dict[str, dict] = {}  # item_id -> the answer taken
        self.closed_by: dict[str, str] = {}  # item_id -> the package whose request_id names it
        self.main: dict[str, str] = {}  # teacher_id -> main portrait_id
        self._items: list[dict] = []
        self._ids: set[str] = set()
        self._count = 0
        self._lock = threading.Lock()
        self._portraits: dict[str, dict] = {}  # portrait_id -> its record (status, package...)
        self._by_request: dict[str, str] = {}  # request_id -> package name
        self._handled: set[str] = set()  # report keys taken or refused: never handled again
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # ---- the library's records --------------------------------------------------------------

    def status(self, portrait_id: str) -> str | None:
        record = self._portraits.get(portrait_id)
        return record["status"] if record else None

    def queue(self) -> list[dict]:
        return [
            {k: r[k] for k in ("teacher_id", "portrait_id", "package", "replaces", "request_id")}
            for r in self._portraits.values()
            if r["status"] == "waiting"
        ]

    def _apply(self, item: dict) -> None:
        """The admin's decision (or request) in the library's own records, as it's made."""
        record = self._portraits.get(item["portrait_id"] or "")
        if record is None:
            return
        kind, pid, tid = item["kind"], record["portrait_id"], record["teacher_id"]
        if kind == "approve" and record["status"] == "waiting" and item["package"] == record[
            "package"
        ]:
            record["status"] = "approved"
            old = self._portraits.get(record["replaces"] or "")
            if old is not None and old["status"] == "approved":  # the swap
                old["status"] = "replaced"
                if self.main.get(tid) == old["portrait_id"]:
                    self.main[tid] = pid
        elif kind == "turn_down" or kind == "another_original":
            if record["status"] in ("waiting", "approved"):
                record["status"] = "turned_down"
                if self.main.get(tid) == pid:
                    del self.main[tid]
        elif kind == "set_main" and record["status"] == "approved":
            self.main[tid] = pid

    # ---- the outbox's items -----------------------------------------------------------------

    def add_decision(self, kind: str, teacher_id: str, portrait_id: str | None, *,
                     item_id: str | None = None, **fields: Any) -> dict:
        if kind not in DECISIONS:
            raise ValueError(f"{kind!r} is not a decision ({', '.join(DECISIONS)})")
        return self._add(kind, teacher_id, portrait_id, item_id, fields)

    def add_request(self, kind: str, teacher_id: str, portrait_id: str | None, *,
                    item_id: str | None = None, **fields: Any) -> dict:
        if kind not in REQUESTS:
            raise ValueError(f"{kind!r} is not a request ({', '.join(REQUESTS)})")
        return self._add(kind, teacher_id, portrait_id, item_id, fields)

    def _add(self, kind: str, teacher_id: str, portrait_id: str | None, item_id: str | None,
             fields: dict) -> dict:
        with self._lock:
            n = self._count + 1
            item = {
                "id": item_id or f"standin-{n:06d}",
                "cursor": f"{n:06d}",
                "at": fields.pop("at", None)
                or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "kind": kind,
                "teacher_id": teacher_id,
                "portrait_id": portrait_id,
                "by": fields.pop("by", "standin-admin"),
                **fields,
            }
            if item["id"] in self._ids:
                raise ValueError(f"item id {item['id']!r} is already used")
            page = {"contract": OUTBOX_CONTRACT, "items": [item], "next_cursor": item["cursor"],
                    "more": False}
            problems = check_against_contract("outbox", page)
            if problems:
                raise ValueError(f"not a valid outbox item: {'; '.join(problems)}")
            self._count = n
            self._ids.add(item["id"])
            self._items.append(item)
        self._apply(item)
        return json.loads(json.dumps(item))

    def _item(self, item_id: str) -> dict | None:
        with self._lock:
            return next((i for i in self._items if i["id"] == item_id), None)

    def page(self, after: str | None, limit: int) -> dict:
        """One outbox page: the items after `after`, oldest first (cursors sort as added)."""
        with self._lock:
            rest = [i for i in self._items if after is None or i["cursor"] > after]
        items = rest[:limit]
        return {
            "contract": OUTBOX_CONTRACT,
            "items": items,
            "next_cursor": items[-1]["cursor"] if items else (after or ""),
            "more": len(rest) > limit,
        }

    # ---- the server -------------------------------------------------------------------------

    def start(self) -> None:
        if self._server is not None:
            return
        self._server = _Server(("127.0.0.1", self.port), _handler_for(self))
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever,
                                        name="library-standin", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is None:
            return
        server.shutdown()
        server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=10)
            self._thread = None

    def key_ok(self, header: str | None) -> bool:
        expected = f"Bearer {self._key}".encode()
        return header is not None and hmac.compare_digest(header.encode(), expected)

    # ---- the intake -------------------------------------------------------------------------

    def intake(self, outgoing_dir: str | Path) -> IntakeReport:
        """One pass over `outgoing_dir`: packages first, oldest `made` first, then answers."""
        outgoing = Path(outgoing_dir)
        report = IntakeReport()
        found = []
        for teacher_dir in sorted(p for p in outgoing.iterdir() if p.is_dir()):
            if teacher_dir.name == "_answers":
                continue
            for folder in sorted(p for p in teacher_dir.iterdir() if p.is_dir()):
                key = f"{teacher_dir.name}/{folder.name}"
                if key in self._handled:
                    continue
                if not (folder / "manifest.json").is_file():
                    report.skipped.append(key)  # unfinished: its manifest comes last
                    continue
                manifest, problems = _read(folder / "manifest.json", "manifest")
                if problems:
                    self._refuse(report, key, [f"manifest.json: {p}" for p in problems])
                    continue
                found.append((_when(manifest["made"]), key, folder, manifest))
        for _made, key, folder, manifest in sorted(found, key=lambda f: (f[0], f[1])):
            self._take_package(report, key, folder, manifest)
        self._take_answers(report, outgoing / "_answers")
        report.queue = self.queue()
        return report

    def _refuse(self, report: IntakeReport, key: str, problems: list[str]) -> None:
        report.refused[key] = problems
        self._handled.add(key)

    def _take_package(self, report: IntakeReport, key: str, folder: Path,
                      manifest: dict) -> None:
        p = manifest["portrait"]
        pid, name = p["portrait_id"], manifest["package"]
        held = self._portraits.get(pid)
        named = [p["replaces"], p["replaces_waiting"]]
        if (
            any(n is not None and n not in self._portraits for n in named)
            or (manifest["supersedes"] is not None
                and (held is None or held["package"] != manifest["supersedes"]))
        ):
            report.waiting.append(key)  # names a portrait or package not taken yet
            return
        # copy first, then check the copy: what's kept is exactly what was checked
        teacher_id = manifest["teacher"]["teacher_id"]
        staging = self.intake_dir / ".incoming" / folder.parent.name / folder.name
        if staging.exists():
            shutil.rmtree(staging)
        shutil.copytree(folder, staging)
        problems = validate_package_folder(staging)
        if problems:
            shutil.rmtree(staging)
            if all(pr.endswith("listed in manifest.json but missing") for pr in problems):
                report.skipped.append(key)  # a file still on its way
            else:
                self._refuse(report, key, problems)
            _prune(self.intake_dir / ".incoming")
            return
        final = self.intake_dir / "portraits" / teacher_id / name
        final.parent.mkdir(parents=True, exist_ok=True)
        staging.rename(final)
        _prune(self.intake_dir / ".incoming")

        self._handled.add(key)
        report.taken.append(name)
        waiting = self._portraits.get(p["replaces_waiting"] or "")
        if waiting is not None and waiting["status"] == "waiting":
            waiting["status"] = "replaced"
        self._portraits[pid] = {
            "teacher_id": teacher_id,
            "portrait_id": pid,
            "package": name,
            "replaces": p["replaces"],
            "request_id": manifest["request_id"],
            "status": "waiting",  # every package, a re-issue too, arrives as a waiting draft
        }
        if manifest["request_id"] is not None:
            self._by_request[manifest["request_id"]] = name

    def _take_answers(self, report: IntakeReport, folder: Path) -> None:
        if not folder.is_dir():
            return
        for path in sorted(folder.glob("*.json")):
            key = f"_answers/{path.name}"
            if key in self._handled:
                continue
            answer, problems = _read(path, "answer")
            if problems:
                self._refuse(report, key, [f"{path.name}: {p}" for p in problems])
                continue
            item_id = answer["item_id"]
            item = self._item(item_id)
            if item is None:
                problems = [f"{path.name}: names {item_id}, an item the library never sent"]
            elif path.stem != item_id:
                problems = [f"{path.name}: the file is not named after its item, {item_id}"]
            elif item_id in self.answers:
                problems = [f"{path.name}: {item_id} already has an answer"]
            else:
                problems = [
                    f"{path.name}: {f} is {answer[a]!r}, but the item sent has {item[f]!r}"
                    for a, f in (("item_kind", "kind"), ("teacher_id", "teacher_id"),
                                 ("portrait_id", "portrait_id"))
                    if answer[a] != item[f]
                ]
            if problems:
                self._refuse(report, key, problems)
                continue
            if answer["outcome"] == "done":
                package = self._by_request.get(item_id)
                if package is None:
                    continue  # its package hasn't been taken yet: the next pass
                made = package.rsplit("-v", 1)[0]
                if made != answer["result_portrait_id"]:
                    self._refuse(report, key, [
                        f"{path.name}: result_portrait_id is {answer['result_portrait_id']}, "
                        f"but {package} answers {item_id}"])
                    continue
                self.closed_by[item_id] = package
            self._handled.add(key)
            self.answers[item_id] = answer
            report.answers.append(item_id)


def _read(path: Path, kind: str) -> tuple[Any, list[str]]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, [f"not valid JSON ({exc})"]
    return doc, check_against_contract(kind, doc)


def _prune(folder: Path) -> None:
    """Remove the empty staging folders an intake pass leaves."""
    if not folder.is_dir():
        return
    for sub in sorted(folder.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if sub.is_dir() and not any(sub.iterdir()):
            sub.rmdir()
    if not any(folder.iterdir()):
        folder.rmdir()


# ---- HTTP ---------------------------------------------------------------------------------------


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self) -> None:
        # HTTPServer's own bind looks up the host's name; on loopback there's nothing to look up
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def _handler_for(standin: LibraryStandin) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass  # quiet: the tests and the owner read the reports, not a request log

        def _send(self, status: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _error(self, status: int, kind: str, message: str, field: str | None = None) -> None:
            body = {"kind": kind, "message": message}
            if field:
                body["field"] = field
            self._send(status, body)

        def do_GET(self) -> None:  # noqa: N802
            parts = urlsplit(self.path)
            if parts.path != OUTBOX_PATH:
                self._error(404, "invalid", "The stand-in serves only the portraits outbox.")
                return
            if not standin.key_ok(self.headers.get("Authorization")):
                self._error(401, "key_off", "No portraits key, or not this one.")
                return
            query = parse_qs(parts.query, keep_blank_values=True)
            limit_text = query.get("limit", ["100"])[-1]
            if not limit_text.isdigit() or not 1 <= int(limit_text) <= 500:
                self._error(400, "invalid", "limit must be 1 to 500.", "limit")
                return
            after = query.get("after", [None])[-1]
            if after is not None and not CURSOR.match(after):
                self._error(400, "invalid", "after is not a cursor.", "after")
                return
            if after in standin.too_old:
                self._error(410, "cursor_too_old",
                            "That cursor is too old; ask again without after.")
                return
            self._send(200, standin.page(after, int(limit_text)))

    return Handler


# ---- the command --------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Play the library: serve the portraits outbox on 127.0.0.1 and take "
                    "packages and answers from Outgoing/ every few seconds.")
    parser.add_argument("--outgoing", required=True, type=Path,
                        help="the tool's Outgoing/ folder (only read)")
    parser.add_argument("--port", type=int, default=0, help="the outbox's port (0: any free one)")
    parser.add_argument("--key", required=True, help="the portraits key the outbox expects")
    parser.add_argument("--intake-dir", type=Path, default=Path("standin-intake"),
                        help="where taken packages are copied (default: ./standin-intake)")
    parser.add_argument("--every", type=float, default=10.0, help="seconds between passes")
    args = parser.parse_args(argv)

    standin = LibraryStandin(args.key, args.intake_dir, port=args.port)
    standin.start()
    print(f"outbox: {standin.url}{OUTBOX_PATH}", flush=True)
    try:
        while True:
            if args.outgoing.is_dir():
                report = standin.intake(args.outgoing)
                for name in report.taken:
                    print(f"taken: {name}", flush=True)
                for key, problems in report.refused.items():
                    print(f"refused: {key}: {'; '.join(problems)}", flush=True)
                for item_id in report.answers:
                    print(f"answer: {item_id} ({standin.answers[item_id]['outcome']})",
                          flush=True)
            time.sleep(args.every)
    except KeyboardInterrupt:
        pass
    finally:
        standin.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
