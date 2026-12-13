"""Helpers for review batch D3's regression tests (Gemini Neon's Phase 5 audit: 5.5, 5.7's run,
nightly and turns parts, 5.10).

They build on F-25's test world, imported read-only from `tests/fixtures/f25/f25_helpers.py`
(loaded under the module name `f25_helpers`, as F-25's own tests load it), and add:

- `D3Teacher`: a stand-in for F-23's `process_teacher` that can meet a malformed model answer
  (`ModelAnswerInvalid`) and either let it out or catch it and return, as F-23's real
  `process_teacher` does (`stopped_by = "model_answer_invalid"`);
- `bad_answers(world, monkeypatch)`: the world's stand-in model server answers text that isn't
  JSON to every request whose text holds `BAD` (F-17's client asks twice, then raises
  `ModelAnswerInvalid`);
- `add_request` / `queue_request`: a library request row (`requests`) and its `request` job, as
  F-45's poll leaves them;
- `marker_pid(world)`: the text of `busy.d/portraits`, or None.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

F25 = Path(__file__).resolve().parents[1] / "f25" / "f25_helpers.py"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _load("f25_helpers", F25)

BAD = "D3-BAD-ANSWER"  # a request whose text holds this gets answers that aren't JSON
MY_PID = str(os.getpid())


def marker_pid(world) -> str | None:
    path = world.busy / "portraits"
    try:
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None


def bad_answers(world, monkeypatch) -> None:
    """Every model POST whose body holds `BAD` is answered (in llama-server's shape) with text
    that isn't JSON; the POST is still kept in `world.http.posts` and its hooks still run."""
    http = world.http
    original = http.post_json

    def post_json(url, body, *, headers=None):
        answer = original(url, body, headers=headers)
        if BAD in json.dumps(body):
            return h._llama_answer("this is not JSON at all")
        return answer

    monkeypatch.setattr(http, "post_json", post_json)


def request(step: str, teacher_id: str, n: int, *, bad: bool = False):
    """A model request for `step` (F-17's `ModelRequest`), its own cache entry; with `bad`, its
    text holds `BAD`."""
    from portraits.models.client import ModelRequest

    return ModelRequest(
        step=step, prompt_name="d3-standin.md", prompt_version=f"d3-{teacher_id}-{n}",
        text=f"D3 stand-in step {BAD if bad else ''}", schema=h.SCHEMA, teacher_id=teacher_id,
    )


def publish(ctx, teacher_id: str, n: int) -> str:
    """A `waiting` portrait `<teacher_id>-<n>` and its `published` change, as F-24 writes them."""
    stamp = h.iso(ctx.clock.now())
    pid = f"{teacher_id}-{n}"
    ctx.db.execute("INSERT INTO portraits (portrait_id, teacher_id, status, created, updated)"
                   " VALUES (?, ?, 'waiting', ?, ?)", (pid, teacher_id, stamp, stamp))
    ctx.db.execute("INSERT INTO changes (kind, teacher_id, portrait_id, at)"
                   " VALUES ('published', ?, ?, ?)", (teacher_id, pid, stamp))
    ctx.db.commit()
    return pid


class D3Teacher:
    """Stands in for `portraits.pipeline.teacher.process_teacher(ctx, teacher_id, run_id=...)`.

    `plans[teacher_id]` is a list of actions, done in order:
    - `("model", step)`: one good `ctx.models.call_json` (`note_kind` local; `precheck` cloud in
      the cloud world);
    - `("bad", step)`: one call that gets two answers that aren't JSON; the client's
      `ModelAnswerInvalid` goes on up;
    - `("bad_caught", step)`: the same call, its `ModelAnswerInvalid` caught: the teacher stops
      at once and returns `stopped_by = "model_answer_invalid"` (F-23's `process_teacher`);
    - `("invalid_result",)`: returns `stopped_by = "model_answer_invalid"` without a model call
      (as when the bad answer came outside the run's model wrapper);
    - `("publish",)`: a waiting portrait `<teacher_id>-<n>`;
    - a callable: called with `(ctx, teacher_id)`.

    A teacher that finishes returns `stopped_by = None`. `calls` keeps `(teacher_id, time)`."""

    def __init__(self, plans=None):
        self.plans = dict(plans or {})
        self.calls: list = []

    def __call__(self, ctx, teacher_id, *args, **kwargs):
        from portraits.models.client import ModelAnswerInvalid

        self.calls.append((teacher_id, ctx.clock.now()))
        published = 0
        for n, action in enumerate(self.plans.get(teacher_id, []), start=1):
            if callable(action):
                action(ctx, teacher_id)
                continue
            kind = action[0]
            if kind == "model":
                ctx.models.call_json(request(action[1], teacher_id, n))
            elif kind == "bad":
                ctx.models.call_json(request(action[1], teacher_id, n, bad=True))
            elif kind == "bad_caught":
                try:
                    ctx.models.call_json(request(action[1], teacher_id, n, bad=True))
                except ModelAnswerInvalid as e:
                    return SimpleNamespace(teacher_id=teacher_id,
                                           stopped_by="model_answer_invalid",
                                           stop_detail=str(e))
            elif kind == "invalid_result":
                return SimpleNamespace(teacher_id=teacher_id, stopped_by="model_answer_invalid",
                                       stop_detail="step note_kind: two answers that weren't "
                                                   "valid JSON for the schema")
            elif kind == "publish":
                published += 1
                publish(ctx, teacher_id, published)
            else:
                raise AssertionError(f"unknown action {action!r}")
        return SimpleNamespace(teacher_id=teacher_id, stopped_by=None, stop_detail=None)


def add_request(db, request_id: str, teacher_id: str, *, kind: str = "try_again",
                portrait_id: str | None = None) -> None:
    """A `queued` library request, as F-45's poll stores it."""
    stamp = h.iso(h.T0)
    db.execute(
        "INSERT INTO requests (request_id, teacher_id, portrait_id, kind, status, payload,"
        " received_at, updated) VALUES (?, ?, ?, ?, 'queued', '{}', ?, ?)",
        (request_id, teacher_id, portrait_id, kind, stamp, stamp),
    )
    db.commit()


def queue_request(db, request_id: str) -> None:
    """The request's `request` job (F-45's kind), ahead of the teachers."""
    from portraits.db.queue import enqueue
    from portraits.delivery.outbox import REQUEST_KIND, REQUEST_PRIORITY

    enqueue(db, REQUEST_KIND, {"request_id": request_id}, REQUEST_PRIORITY, h.T0)


def request_status(db, request_id: str) -> str:
    return db.execute("SELECT status FROM requests WHERE request_id = ?",
                      (request_id,)).fetchone()[0]


def request_jobs(db, request_id: str) -> list[dict]:
    return [j for j in h.jobs(db, "request") if j["params"].get("request_id") == request_id]


def last_report(db) -> dict:
    """The newest run's stored report (`runs.report`)."""
    row = h.runs(db)[-1]
    return json.loads(row["report"])
