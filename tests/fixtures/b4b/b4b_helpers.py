"""Helpers for batch B4b's regression tests (Gemini Neon's audit, findings 4.1, 4.2, 4.6, 4.9).

Nothing here is product code, and nothing is recorded: every ComfyUI answer is hand-made from
ComfyUI's documented API (see F-19's fixtures README). F-19's helpers (`tests/fixtures/f19/`)
are loaded read-only, by file path, under the name they load themselves with, so both share one
module.

Added here:
- `ControlComfyUI`: F-19's `FakeComfyUI`, which also answers ComfyUI's two control requests and
  keeps what they were sent (`controls`: a list of `(path, body)`):
  - `POST /interrupt` (body optional: newer ComfyUI takes `{"prompt_id": ...}`) and
    `POST /queue` with `{"delete": [<prompt_id>, ...]}`. Real ComfyUI answers both with HTTP 200
    and an EMPTY body (no JSON); that's the default here. With `control_status=500` both fail.
  - `partial_polls=n`: the first `n` polls of `/history/<prompt_id>` answer an entry that isn't
    finished yet: `{"<id>": {"prompt": [], "outputs": {}, "status": {"completed": false,
    "messages": []}}}` (no `status_str`), as Neon describes; then the finished entry.
- `over_budget(db, run_id)`: books one worker-card row in `worker_time` that puts the run past
  `worker_card.max_minutes_per_night`.
- `GPU_PROVIDERS`: a `restore.providers` setting whose first provider is a GPU one.
"""

from __future__ import annotations

import http.server
import importlib.util
import json
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

_F19 = Path(__file__).resolve().parents[1] / "f19" / "f19_helpers.py"


def _load_f19():
    name = "f19_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _F19)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


F19 = _load_f19()

GPU_PROVIDERS = ["ROCMExecutionProvider", "CPUExecutionProvider"]
CPU_PROVIDERS = ["CPUExecutionProvider"]
# the time ledger's steps that may run on the worker card through onnxruntime (RUN-15)
ONNX_STEPS = {"enhance.chain.upscale", "enhance.chain.matte", "enhance.chain.matte_original",
              "enhance.matte"}


def over_budget(db, settings, run_id: int, *, teacher_id: str = F19.TEACHER) -> float:
    """Book one `local` row that puts `run_id` 60 s past the night's worker-card budget."""
    from portraits.models.ledger import record_time

    limit_s = float(settings.value("worker_card.max_minutes_per_night")) * 60
    record_time(
        db,
        run_id=run_id,
        teacher_id=teacher_id,
        step="draft_check",
        backend="local",
        model="b4b-earlier-model-step",
        seconds=limit_s + 60,
        at=F19.fake_clock().now(),
    )
    return limit_s


def enhance_rows(db) -> list[dict]:
    return F19.rows(
        db, "SELECT step, backend, seconds FROM worker_time WHERE step LIKE 'enhance.%'"
    )


class _ControlHandler(F19._ComfyHandler):
    def do_POST(self):
        fake = self.server.fake
        parts = urlsplit(self.path)
        if parts.path not in ("/interrupt", "/queue"):
            return super().do_POST()
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            body = raw
        status = fake._control(parts.path, body)
        if status == 200:
            self._send(200, b"", "text/plain")  # real ComfyUI: 200, empty body
        else:
            self._json(status, {"error": "stand-in failure"})


class ControlComfyUI(F19.FakeComfyUI):
    """F-19's fake ComfyUI, plus `/interrupt`, `/queue` and unfinished history entries."""

    def __init__(self, result=None, *, control_status: int = 200, partial_polls: int = 0,
                 **kw) -> None:
        super().__init__(result, **kw)
        self.control_status = control_status
        self.partial_polls = partial_polls
        self.controls: list[tuple[str, object]] = []
        self._partial: dict[str, int] = {}

    def _control(self, path: str, body) -> int:
        with self._lock:
            self.controls.append((path, body))
            self.log.append(("POST", path, {}))
            return self.control_status

    def _history(self, prompt_id: str) -> dict:
        with self._lock:
            seen = self._partial.get(prompt_id, 0)
            if (
                prompt_id in self._outputs
                and self.mode == "ok"
                and seen < self.partial_polls
            ):
                self._partial[prompt_id] = seen + 1
                self._polls[prompt_id] = self._polls.get(prompt_id, 0) + 1
                status = {"completed": False, "messages": []}
                return {prompt_id: {"prompt": [], "outputs": {}, "status": status}}
        return super()._history(prompt_id)

    def __enter__(self):
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ControlHandler)
        self.httpd.daemon_threads = True
        self.httpd.fake = self
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def control_paths(self) -> list[str]:
        with self._lock:
            return [p for p, _ in self.controls]
