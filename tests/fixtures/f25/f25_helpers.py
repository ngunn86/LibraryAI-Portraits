"""Helpers for F-25's acceptance tests: a test world in the test's own folder, an HTTP port that
replays the hand-made GitHub and Wikidata recordings and stands in for the model servers, a
stand-in for F-23's `process_teacher`, a fake clock with hooks, markers, and the command.

Every name these helpers take from other cards is here, so a ruling that renames one changes one
place: F-51's `load_settings(overrides=...)`, `Env.for_tests`, `Paths` and the settings
`paths.busy_dir`, `paths.call_marker`, `models.cloud.enabled`, `models.steps.<step>.route`;
F-04's `make_test_ctx`, `open_test_db`, `FakeClock` and the tables of `0001_init.sql`; F-06's
`make_http_client(..., mode="replay", fixture_dir=...)`; F-17's `make_model_client`,
`ModelRequest`, `record_spend`, `record_time`; F-37's `ArchiveStore`; F-01's `main`.
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

FIXTURES = Path(__file__).resolve().parent

# 02:00 UTC: an hour into the night that starts at `schedule.hour` (1) UTC.
T0 = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC)

CONTACT = "f25-tests@example.org"

# The three teachers of `authors_f25.csv` (ids as F-31's sync makes them), and one off the list.
TEACHERS = [
    ("alice-teacher", "Alice Teacher", 1850, 1920, "Q9900002501", 1),
    ("bertram-teacher", "Bertram Teacher", 1860, 1930, "Q9900002502", 1),
    ("cora-teacher", "Cora Teacher", 1870, 1940, "Q9900002503", 1),
    ("dov-teacher", "Dov Teacher", 1855, 1925, "Q9900002504", 0),
]
ALICE, BERTRAM, CORA, DOV = (t[0] for t in TEACHERS)

# The stand-in steps' answer schema (the real steps' schemas are F-18's, F-21's ...).
SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}

CLOUD_COST = 0.0123  # each stand-in cloud answer's reported cost (OpenRouter's usage.cost)
LOCAL_SECONDS = 60.0  # each stand-in local answer moves the fake clock this far


def github_token() -> str:
    return "_".join(["f25", "test", "github", "token", "0042"])


def openrouter_key() -> str:
    return "-".join(["f25", "fake", "openrouter", "key", "7q2z"])


# --- the clock -----------------------------------------------------------------------------


def hook_clock(start: datetime = T0):
    """F-04's `FakeClock`, with `hooks`: functions called with the clock after every `sleep`.
    `slept` is the total time slept."""
    from portraits.context import FakeClock

    class HookClock(FakeClock):
        def __init__(self, now):
            super().__init__(now)
            self.hooks: list = []
            self.slept = 0.0

        def sleep(self, seconds: float) -> None:
            super().sleep(seconds)
            self.slept += max(0.0, seconds)
            for hook in list(self.hooks):
                hook(self)

    return HookClock(start)


# --- the HTTP port -------------------------------------------------------------------------


def _llama_answer(content: str) -> dict:
    return {
        "id": "chatcmpl-f25standin",
        "object": "chat.completion",
        "model": "stand-in",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 105},
    }


def _openrouter_answer(content: str) -> dict:
    return {
        "id": "gen-f25standin",
        "provider": "Anthropic",
        "model": "stand-in",
        "object": "chat.completion",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": content, "refusal": None}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 105,
                  "cost": CLOUD_COST},
    }


class Http:
    """F-04's `HttpPort`: GETs replay `recorded/*.json` through F-06's client in replay mode
    (GitHub's contents answer for `authors_f25.csv`, and Wikidata's entities); `post_json`
    stands in for the model servers: llama-server's answer on loopback, OpenRouter's (with
    `usage.cost`) for the cloud. Every POST is kept in `posts` with the clock's time;
    `on_post(http, url, body)` hooks run before each answer."""

    def __init__(self, settings, env, clock, cache_dir: Path):
        from portraits.net.client import make_http_client

        self._replay = make_http_client(settings, env, mode="replay", fixture_dir=FIXTURES,
                                        clock=clock, cache_dir=cache_dir)
        self.clock = clock
        self.gets: list[str] = []
        self.posts: list[dict] = []
        self.on_post: list = []

    def get(self, url, **kw):
        self.gets.append(str(url))
        return self._replay.get(url, **kw)

    def get_json(self, url, **kw):
        self.gets.append(str(url))
        return self._replay.get_json(url, **kw)

    def post_json(self, url, body, *, headers=None):
        cloud = "openrouter.ai" in str(url)
        self.posts.append({"url": str(url), "body": json.loads(json.dumps(body)),
                           "at": self.clock.now(), "cloud": cloud})
        for hook in list(self.on_post):
            hook(self, str(url), body)
        content = json.dumps({"ok": True})
        if cloud:
            return _openrouter_answer(content)
        self.clock.advance(LOCAL_SECONDS)
        return _llama_answer(content)


# --- the world -----------------------------------------------------------------------------


def make_world(tmp_path: Path, monkeypatch, *, cloud: bool = False, overrides=None,
               clock=None):
    """A context in `tmp_path`: a migrated database file, an archive store, a work folder, the
    marker folder `run/busy.d/` and the call marker `run/call-on` (not created), the secrets
    (contact, GitHub token, and the OpenRouter key when `cloud`), F-17's real model client over
    `Http`, and a hook clock at `T0`. With `cloud`, the cloud is on and `precheck` is routed to
    it (`note_kind` stays local). Returns a namespace: ctx, http, clock, paths, busy, call_on,
    archive."""
    from portraits.config import Env, Paths, load_settings
    from portraits.context import make_test_ctx
    from portraits.db.store import open_test_db
    from portraits.files import ArchiveStore
    from portraits.models.client import make_model_client

    run_dir = tmp_path / "run"
    busy = run_dir / "busy.d"
    busy.mkdir(parents=True)
    archive = tmp_path / "archive"
    archive.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    db_path = tmp_path / "portraits.db"
    monkeypatch.setenv("PORTRAITS_DB", str(db_path))
    monkeypatch.setenv("PORTRAITS_ARCHIVE", str(archive))
    monkeypatch.setenv("PORTRAITS_WORK", str(work))

    ov = {
        "paths.busy_dir": str(busy),
        "paths.call_marker": str(run_dir / "call-on"),
        "paths.db": str(db_path),
        "paths.archive_root": str(archive),
        "paths.work_dir": str(work),
    }
    values = {"USER_AGENT_CONTACT": CONTACT, "GITHUB_TOKEN": github_token()}
    if cloud:
        ov["models.cloud.enabled"] = True
        ov["models.steps.precheck.route"] = "cloud"
        values["OPENROUTER_API_KEY"] = openrouter_key()
        # F-17's client reads the key from the secrets file when it starts
        env_file = tmp_path / "secrets.env"
        env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
        env_file.chmod(0o600)
        monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    ov.update(overrides or {})
    settings = load_settings(overrides=ov)
    env = Env.for_tests(**values)
    clock = clock or hook_clock()
    http = Http(settings, env, clock, tmp_path / "http-cache")
    ctx = make_test_ctx(
        db=open_test_db(db_path),
        settings=settings,
        env=env,
        paths=Paths(db=db_path, archive_root=archive, work_dir=work),
        clock=clock,
        http=http,
        store=ArchiveStore(archive),
    )
    ctx.models = make_model_client(ctx)
    return SimpleNamespace(ctx=ctx, http=http, clock=clock, busy=busy,
                           call_on=run_dir / "call-on", archive=archive, work=work,
                           db_path=db_path, tmp=tmp_path)


def add_teachers(db, teachers=TEACHERS, at: datetime = T0) -> None:
    """The teachers as F-31's sync stores them (on the list unless the row says 0)."""
    stamp = at.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    for tid, name, born, died, qid, on_list in teachers:
        db.execute(
            "INSERT INTO teachers (teacher_id, name, aliases, born, died, wikidata_qid, ids_from,"
            " dates_from, key_works, on_list, first_seen, last_seen)"
            " VALUES (?, ?, '[]', ?, ?, ?, 'list', 'list', '[]', ?, ?, ?)",
            (tid, name, born, died, qid, on_list, stamp, stamp),
        )
    db.commit()


def add_portraits(db, teacher_id: str, statuses, at: datetime = T0) -> None:
    """Portraits `<teacher_id>-1`, `-2` ... with the given statuses."""
    stamp = at.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    for n, status in enumerate(statuses, start=1):
        db.execute(
            "INSERT INTO portraits (portrait_id, teacher_id, status, created, updated)"
            " VALUES (?, ?, ?, ?, ?)",
            (f"{teacher_id}-{n}", teacher_id, status, stamp, stamp),
        )
    db.commit()


def iso(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def first_pass_state(db) -> str:
    return db.execute(
        "SELECT value FROM app_settings WHERE key = 'first_pass_state'"
    ).fetchone()[0]


def set_first_pass_state(db, value: str) -> None:
    db.execute("UPDATE app_settings SET value = ? WHERE key = 'first_pass_state'", (value,))
    db.commit()


def spend_rows(db) -> list[dict]:
    return [dict(r) for r in db.execute("SELECT * FROM spend ORDER BY spend_id").fetchall()]


def runs(db) -> list[dict]:
    return [dict(r) for r in db.execute("SELECT * FROM runs ORDER BY run_id").fetchall()]


def jobs(db, kind: str | None = None) -> list[dict]:
    rows = [dict(r) for r in db.execute("SELECT * FROM jobs ORDER BY job_id").fetchall()]
    for r in rows:
        r["params"] = json.loads(r["params"])
    return [r for r in rows if kind is None or r["kind"] == kind]


def snapshot(db) -> dict[str, list[tuple]]:
    """Every table's rows (schema_migrations aside)."""
    names = [r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()]
    return {
        n: sorted((tuple(r) for r in db.execute(f"SELECT * FROM {n}").fetchall()), key=repr)
        for n in sorted(names) if n != "schema_migrations"
    }


# --- markers -------------------------------------------------------------------------------


def dead_pid() -> int:
    """The process id of a child that has exited and been reaped (no process has it now)."""
    child = subprocess.Popen([sys.executable, "-c", "pass"], env={})
    child.wait()
    return child.pid


def write_marker(path: Path, pid: int) -> Path:
    path.write_text(f"{pid}\n", encoding="utf-8")
    return path


# --- the stand-in for F-23's process_teacher ------------------------------------------------

EVENTS: list[tuple] = []  # ("teacher" | "request", id, time): what ran, in order


class FakeTeacher:
    """Stands in for `portraits.pipeline.teacher.process_teacher(ctx, teacher_id)`.

    `plans[teacher_id]` is a list of actions, done in order (the default plan: none):
    - `("model", step)`: one `ctx.models.call_json` for `step` (`precheck`: the cloud when the
      world has it on; `note_kind`: local), each with its own prompt version, so each is its
      own cache entry; the request carries no `run_id` and the default budget;
    - `("publish",)`: a `waiting` portrait `<teacher_id>-<n>` and a `changes` entry
      `published`, as F-24 writes them;
    - `("set_aside", reason)`: a photograph `<teacher_id>-ph<n>` set aside now, in the run;
    - `("advance", seconds)`: the fake clock moves on;
    - `("raise", exception)`: raised;
    - a callable: called with `(ctx, teacher_id)`.

    With `swallow`, a `ModelUnavailable`, `CapReached` or `TimeBudgetReached` from a model call
    is caught and the teacher returns at once, as F-23's card says `process_teacher` does
    ("stops the teacher cleanly ... the result says why"); otherwise it propagates.
    `calls` keeps `(teacher_id, time)` per call, `answers` each finished model call."""

    def __init__(self, plans=None, *, swallow: bool = False):
        self.plans = dict(plans or {})
        self.swallow = swallow
        self.calls: list[tuple[str, datetime]] = []
        self.answers: list[tuple[str, str]] = []
        self.ctxs: list = []

    def __call__(self, ctx, teacher_id, *args, **kwargs):
        from portraits.models.client import ModelRequest, ModelUnavailable
        from portraits.models.ledger import CapReached, TimeBudgetReached

        now = ctx.clock.now()
        self.calls.append((teacher_id, now))
        self.ctxs.append(ctx)
        EVENTS.append(("teacher", teacher_id, now))
        published = set_aside = 0
        for n, action in enumerate(self.plans.get(teacher_id, []), start=1):
            if callable(action):
                action(ctx, teacher_id)
                continue
            kind = action[0]
            if kind == "model":
                request = ModelRequest(
                    step=action[1], prompt_name="f25-standin.md",
                    prompt_version=f"f25-{teacher_id}-{n}", text="F-25 stand-in step",
                    schema=SCHEMA, teacher_id=teacher_id,
                )
                try:
                    ctx.models.call_json(request)
                except (ModelUnavailable, CapReached, TimeBudgetReached):
                    if self.swallow:
                        return SimpleNamespace(teacher_id=teacher_id)
                    raise
                self.answers.append((teacher_id, request.prompt_version))
            elif kind == "publish":
                published += 1
                stamp = iso(ctx.clock.now())
                pid = f"{teacher_id}-{published}"
                ctx.db.execute(
                    "INSERT INTO portraits (portrait_id, teacher_id, status, created, updated)"
                    " VALUES (?, ?, 'waiting', ?, ?)", (pid, teacher_id, stamp, stamp))
                ctx.db.execute(
                    "INSERT INTO changes (kind, teacher_id, portrait_id, at)"
                    " VALUES ('published', ?, ?, ?)", (teacher_id, pid, stamp))
                ctx.db.commit()
            elif kind == "set_aside":
                set_aside += 1
                stamp = iso(ctx.clock.now())
                run_id = ctx.db.execute("SELECT MAX(run_id) FROM runs").fetchone()[0]
                ctx.db.execute(
                    "INSERT INTO photographs (photograph_id, teacher_id, set_aside_reason,"
                    " set_aside_at, set_aside_run_id, created) VALUES (?, ?, ?, ?, ?, ?)",
                    (f"{teacher_id}-ph{set_aside}", teacher_id, action[1], stamp, run_id, stamp))
                ctx.db.commit()
            elif kind == "advance":
                ctx.clock.advance(action[1])
            elif kind == "raise":
                raise action[1]
            else:
                raise AssertionError(f"unknown action {action!r}")
        return SimpleNamespace(teacher_id=teacher_id)


def install_teacher(monkeypatch, fake: FakeTeacher) -> FakeTeacher:
    """Put `fake` where the teacher job calls it: the name `process_teacher` in
    `portraits.pipeline.jobs.teacher`, looked up when a job runs."""
    module = importlib.import_module("portraits.pipeline.jobs.teacher")
    monkeypatch.setattr(module, "process_teacher", fake)
    EVENTS.clear()
    return fake


def add_standin_jobs(monkeypatch) -> None:
    """Make the `request` kind run the stand-in's `run` (`jobs/f25_request.py`): F-45's real
    kind (`portraits.pipeline.jobs.request`) keeps its module and `KIND`, and only its `run`
    is replaced, looked up when a job runs (ruling 2026-12-12, so two modules never define
    one kind). Before F-45, the stand-in's folder is added to the package's `__path__`."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("f25_request", FIXTURES / "jobs" /
                                                  "f25_request.py")
    standin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(standin)
    try:
        real = importlib.import_module("portraits.pipeline.jobs.request")
    except ModuleNotFoundError:
        package = importlib.import_module("portraits.pipeline.jobs")
        monkeypatch.setattr(package, "__path__", [*package.__path__, str(FIXTURES / "jobs")])
        return
    assert real.KIND == standin.KIND == "request"
    monkeypatch.setattr(real, "run", standin.run)


# --- the command ---------------------------------------------------------------------------


def run_cli(world, capsys, *args: str) -> tuple[int, dict]:
    """`portraits run <args> --json` in this process with the world's context; returns the
    exit code and the one JSON answer on stdout (stderr is kept in `world.err`)."""
    from portraits.cli.__main__ import main

    capsys.readouterr()
    code = main(["run", *args, "--json"], ctx_factory=lambda: world.ctx)
    captured = capsys.readouterr()
    world.err = captured.err
    out = captured.out.strip().splitlines()
    assert out, "the command printed no answer on stdout"
    return code, json.loads(out[-1])


def answers_in(text: str) -> list[dict]:
    """Every one-line JSON answer in `text`."""
    found = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{") and '"ok"' in line:
            try:
                found.append(json.loads(line))
            except ValueError:
                continue
    return found


def step_names(steps) -> list[str]:
    """A nightly's steps as names: each is a name, a dict with `name`, or has `.name`."""
    names = []
    for s in steps:
        if isinstance(s, str):
            names.append(s)
        elif isinstance(s, dict):
            names.append(s["name"])
        else:
            names.append(s.name)
    return names
