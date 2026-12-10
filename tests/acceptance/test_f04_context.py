"""F-04 acceptance: the context every pipeline function takes, and its test helper.

Shapes this file fixes (F-04 card; where it's silent, the plainest choice, named here):

- `portraits.context`:
  - `Ctx`, with attributes `db`, `env`, `settings`, `paths`, `clock`, `log`, `http`, `models`
    and `store`.
  - The port protocols `HttpPort` (`get`, `get_json`, `post_json`), `ModelPort` (`call`) and
    `StorePort` (`put`, `get`, `exists`, `check`).
  - `PortRefused` (an exception): what every method of `make_test_ctx`'s default ports raises,
    whatever arguments it's given, without touching the network or the disk.
  - `SystemClock()` and `FakeClock(now)`: `now()` returns a timezone-aware `datetime`;
    `FakeClock(now)` takes an aware `datetime`, returns it unchanged until `advance(seconds)`,
    and its `sleep(seconds)` advances it and returns at once.
  - `make_test_ctx(**parts) -> Ctx`: each part given is used as is; otherwise a migrated
    in-memory database, a `FakeClock`, a silent log (`info`, `warning`, `error` print nothing),
    settings from F-51's `load_settings()`, `paths` from F-51's `paths(settings, environ)` (so
    the test's `PORTRAITS_DB`, `PORTRAITS_ARCHIVE` and `PORTRAITS_WORK`, which
    `tests/conftest.py` points into `tmp_path`), an F-51 `Env` (`portraits.config.Env`) with
    the placeholder contact and no secrets, and refusing ports.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

T0 = datetime(2026, 12, 9, 2, 0, 0, tzinfo=UTC)


def test_f04_make_test_ctx_gives_a_migrated_database_a_fake_clock_and_refusing_ports(capsys):
    from portraits.context import Ctx, FakeClock, PortRefused, make_test_ctx

    ctx = make_test_ctx()
    assert isinstance(ctx, Ctx)

    # A migrated database: the queue's table is there and usable.
    from portraits.db.queue import claim, enqueue

    job_id = enqueue(ctx.db, "teacher", {"teacher_id": "h-emilie-cady"})
    assert claim(ctx.db, "w", now=ctx.clock.now()).id == job_id

    # A fake clock.
    assert isinstance(ctx.clock, FakeClock)
    assert ctx.clock.now() == ctx.clock.now()

    # Ports that refuse every call.
    calls = [
        lambda: ctx.http.get("https://commons.wikimedia.org/w/api.php"),
        lambda: ctx.http.get_json("https://www.wikidata.org/wiki/Special:EntityData/Q1.json"),
        lambda: ctx.http.post_json("http://127.0.0.1:8080/v1/chat/completions", {"x": 1}),
        lambda: ctx.models.call("precheck", images=[b"img"], prompt="precheck.md"),
        lambda: ctx.store.put("System/f04.txt", b"data"),
        lambda: ctx.store.get("System/f04.txt"),
        lambda: ctx.store.exists("System/f04.txt"),
        lambda: ctx.store.check(),
    ]
    for call in calls:
        with pytest.raises(PortRefused):
            call()
    assert not Path(os.environ["PORTRAITS_ARCHIVE"]).exists(), "a refused port wrote a file"

    # A silent log.
    capsys.readouterr()
    ctx.log.info("f04 info")
    ctx.log.warning("f04 warning")
    ctx.log.error("f04 error")
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_f04_make_test_ctx_uses_the_parts_a_test_passes():
    from portraits.context import FakeClock, make_test_ctx
    from portraits.db.store import open_test_db

    class FakeHttp:
        def get(self, url, **kw):
            return b"ok"

        def get_json(self, url, **kw):
            return {"url": url}

        def post_json(self, url, body, **kw):
            return {"posted": body}

    class FakeModels:
        def call(self, *args, **kw):
            return {"verdict": "pass"}

    class FakeStore:
        def put(self, rel_path, data):
            return None

        def get(self, rel_path):
            return b""

        def exists(self, rel_path):
            return False

        def check(self):
            return None

    db = open_test_db()
    clock = FakeClock(T0)
    http, models, store = FakeHttp(), FakeModels(), FakeStore()
    ctx = make_test_ctx(db=db, clock=clock, http=http, models=models, store=store)

    assert ctx.db is db and ctx.clock is clock
    assert ctx.http is http and ctx.models is models and ctx.store is store
    assert ctx.http.get_json("https://example.org/x") == {"url": "https://example.org/x"}
    assert ctx.models.call("precheck") == {"verdict": "pass"}


def test_f04_make_test_ctx_settings_and_paths_point_at_the_test_folder(tmp_path):
    import portraits.config
    from portraits.context import make_test_ctx

    ctx = make_test_ctx()
    assert ctx.settings is not None
    assert isinstance(ctx.env, portraits.config.Env)
    assert Path(ctx.paths.db) == Path(os.environ["PORTRAITS_DB"])
    assert Path(ctx.paths.archive_root) == Path(os.environ["PORTRAITS_ARCHIVE"])
    assert Path(ctx.paths.work_dir) == Path(os.environ["PORTRAITS_WORK"])
    for p in (ctx.paths.db, ctx.paths.archive_root, ctx.paths.work_dir):
        assert Path(p).is_relative_to(tmp_path)
        for workstation in ("/archive", "/fast", "/scratch", "/etc/portraits"):
            assert not str(p).startswith(workstation + "/")


def test_f04_fake_clock_advances_and_sleeps_without_waiting():
    from portraits.context import FakeClock, SystemClock

    clock = FakeClock(T0)
    assert clock.now() == T0
    clock.advance(90)
    assert clock.now() == T0 + timedelta(seconds=90)
    clock.sleep(3600)  # returns at once: no real waiting
    assert clock.now() == T0 + timedelta(seconds=3690)

    real = SystemClock().now()
    assert isinstance(real, datetime) and real.tzinfo is not None


def test_f04_the_port_protocols_name_their_methods():
    from portraits.context import HttpPort, ModelPort, StorePort

    for proto, methods in (
        (HttpPort, ("get", "get_json", "post_json")),
        (ModelPort, ("call",)),
        (StorePort, ("put", "get", "exists", "check")),
    ):
        for m in methods:
            assert callable(getattr(proto, m, None)), f"{proto.__name__}.{m} missing"
