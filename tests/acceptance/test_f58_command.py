"""F-58 acceptance, part 4: `portraits deliver --json`, and the deliver step in `nightly()`.

What it covers, the card's check: `portraits deliver --json` lists the packages made and
skipped; `nightly()` runs it after the run (and before the database copy), behind
`delivery.after_nightly`.

The shapes are fixed in `test_f58_packages.py`'s docstring. Here also:
- `src/portraits/cli/commands/deliver.py` defines F-01's `COMMAND` named `deliver`, run here as
  `main(["deliver", "--json"], ctx_factory=lambda: ctx)`: exit 0 and one JSON object on stdout,
  `{"ok": true, "command": "deliver", "result": {...}}`, whose `result` is
  `dataclasses.asdict(make_packages(ctx))`: `made` lists the package names made, `skipped` the
  entries passed (each with its `portrait_id` and `reason`).
- `nightly(ctx)` (F-25, `src/portraits/pipeline/nightly.py`) calls `make_packages(ctx)` after it
  runs the queue and before it copies the database into `System/`, only while the setting
  `delivery.after_nightly` is on. The test runs F-25's real `nightly` in a world where it has
  nothing of its own to do:
  - the paths in settings (`paths.busy_dir`, `paths.call_marker`, `paths.work_dir`,
    `paths.archive_root`, `paths.db`) and `ctx.paths` point under `tmp_path`, with no marker;
  - `ctx.http` answers only GitHub's contents request for `authors.csv` (F-31's
    `fetch_authors_csv`, through `ctx.http.get_json`), with a list whose only active row has an
    unreadable date (a row problem) and an excluded row, and the one teacher is off the list,
    so the sync adds nobody and no teacher is due;
  - `portraits.pipeline.run.RunSession.work` (how F-25's nightly works the queue while holding
    the lock and the turn; ruling 2026-12-12, was `run_queue`) is wrapped by a spy that records
    whether any package was finished when the run started, publishes one portrait (as the run
    would), then calls the real `work`.
  The database copy is found as the SQLite file(s) under `<archive root>/System/`; the newest
  must already hold the packages and the cursor that deliver wrote.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import sqlite3
from pathlib import Path

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f58" / "f58_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f58_helpers_command", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()
TID = H.TID

# A list whose one active row has an unreadable date (a row problem, as in F-31's fixture), and
# an excluded row: the sync adds and queues nobody.
AUTHORS_CSV = (
    "name,aliases,dates,country,stream,tier,status,score,cited_in,key_works,notes,"
    "wikidata_qid,lcnaf_id\n"
    "Bad Row,,c. 1850,US,New Thought,3,active,4,,,An unreadable date on an active row.,,\n"
    "Emanuel Swedenborg,,1688-1772,Sweden,Antecedents,1,excluded,28,Haller:High,"
    "Heaven and Hell,Antecedent; out of scope.,,\n"
)


class GitHubOnly:
    """`ctx.http` answering only GitHub's contents request for authors.csv; anything else fails
    the test (nothing else may reach out during these nightlies)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_json(self, url, headers=None, **kw):
        self.calls.append(url)
        if url.startswith("https://api.github.com/") and url.endswith(
                "/contents/collection/authors.csv"):
            content = base64.b64encode(AUTHORS_CSV.encode("utf-8")).decode("ascii")
            return {"type": "file", "encoding": "base64", "content": content,
                    "sha": "f58" * 13 + "f", "path": "collection/authors.csv"}
        raise AssertionError(f"unexpected request in a nightly: {url}")

    def __getattr__(self, name):
        def refuse(*a, **kw):
            raise AssertionError(f"unexpected ctx.http.{name} in a nightly")

        return refuse


def _token() -> str:
    return "-".join(["f58", "test", "github", "token"])


def _ctx(tmp_path, *, after_nightly: bool):
    from portraits.config import Env, Paths, load_settings
    from portraits.files import temp_archive_store

    store = temp_archive_store(tmp_path)
    busy = tmp_path / "run" / "busy.d"
    busy.mkdir(parents=True)
    work = tmp_path / "work"
    work.mkdir()
    db_path = tmp_path / "db" / "portraits.db"
    db_path.parent.mkdir()
    settings = load_settings(overrides={
        "paths.busy_dir": str(busy),
        "paths.call_marker": str(tmp_path / "run" / "call-on"),
        "paths.work_dir": str(work),
        "paths.archive_root": str(store.root),
        "paths.db": str(db_path),
        "delivery.after_nightly": after_nightly,
    })
    ctx = H.make_ctx(
        tmp_path, store=store, settings=settings,
        paths=Paths(db=db_path, archive_root=Path(store.root), work_dir=work),
        env=Env.for_tests(GITHUB_TOKEN=_token()), http=GitHubOnly(),
    )
    H.add_teacher(ctx.db, on_list=0)
    return ctx


def _wrap_run_queue(monkeypatch, ctx, seen: dict):
    # Ruling 2026-12-12: F-25's nightly() works the queue with RunSession.work (holding the run
    # lock and the turn itself), not run_queue, so the spy wraps that method.
    import portraits.pipeline.run as run_mod

    real = run_mod.RunSession.work

    def spy(session, *args, **kwargs):
        seen["calls"] = seen.get("calls", 0) + 1
        seen["manifests_at_start"] = len(list(H.outgoing(ctx).rglob("manifest.json")))
        seen["published"] = H.publish(ctx)
        return real(session, *args, **kwargs)

    monkeypatch.setattr(run_mod.RunSession, "work", spy)


def _copies(root: Path) -> list[Path]:
    system = root / "System"
    if not system.exists():
        return []
    out = []
    for p in system.rglob("*"):
        if p.is_file():
            with p.open("rb") as fh:
                if fh.read(16) == b"SQLite format 3\x00":
                    out.append(p)
    return sorted(out, key=lambda p: (p.stat().st_mtime_ns, p.name))


def test_f58_deliver_json_lists_the_packages_made_and_skipped(tmp_path, capsys):
    from portraits.cli.__main__ import main

    ctx = H.make_ctx(tmp_path)
    H.add_teacher(ctx.db)
    pid = H.publish(ctx)
    failed = H.publish_failed(ctx)
    H.add_change(ctx.db, "published", portrait_id=failed)  # an entry that can't be packaged

    capsys.readouterr()
    code = main(["deliver", "--json"], ctx_factory=lambda: ctx)
    out = capsys.readouterr().out
    assert code == 0
    answer = json.loads(out)
    assert answer["ok"] is True and answer["command"] == "deliver"
    result = answer["result"]
    assert result["made"] == [f"{pid}-v1"]
    assert [s["portrait_id"] for s in result["skipped"]] == [failed]
    assert all(isinstance(s["reason"], str) and s["reason"] for s in result["skipped"])
    for key in ("answers", "failed", "changed"):
        assert result[key] == []
    assert (H.package_dir(ctx, f"{pid}-v1") / "manifest.json").exists()

    # again: nothing new
    code = main(["deliver", "--json"], ctx_factory=lambda: ctx)
    again = json.loads(capsys.readouterr().out)
    assert code == 0 and again["ok"] is True
    assert again["result"]["made"] == [] and again["result"]["skipped"] == []


def test_f58_nightly_runs_deliver_after_the_run_and_before_the_database_copy(
        tmp_path, monkeypatch):
    from portraits.pipeline.nightly import nightly

    ctx = _ctx(tmp_path, after_nightly=True)
    before_run = H.publish(ctx)  # published by an earlier run, not yet delivered
    seen: dict = {}
    _wrap_run_queue(monkeypatch, ctx, seen)

    nightly(ctx)

    assert seen.get("calls") == 1, "nightly() didn't work the queue"
    assert seen["manifests_at_start"] == 0  # nothing was delivered before the run
    during_run = seen["published"]
    for pid in (before_run, during_run):
        assert (H.package_dir(ctx, f"{pid}-v1") / "manifest.json").exists(), pid
    last = ctx.db.execute("SELECT max(change_id) FROM changes").fetchone()[0]
    assert H.cursor(ctx.db) == last

    copies = _copies(Path(ctx.store.root))
    assert copies, "no database copy in System/"
    copy = sqlite3.connect(copies[-1])
    try:
        names = {r[0] for r in copy.execute("SELECT package FROM packages")}
        cur = copy.execute(
            "SELECT value FROM app_settings WHERE key = 'deliver_cursor'").fetchone()
    finally:
        copy.close()
    assert {f"{before_run}-v1", f"{during_run}-v1"} <= names
    assert cur is not None and int(cur[0]) == last
    assert all("api.github.com" in u for u in ctx.http.calls)


def test_f58_nightly_skips_deliver_when_after_nightly_is_off(tmp_path, monkeypatch):
    from portraits.pipeline.nightly import nightly

    ctx = _ctx(tmp_path, after_nightly=False)
    H.publish(ctx)
    seen: dict = {}
    _wrap_run_queue(monkeypatch, ctx, seen)

    nightly(ctx)

    assert seen.get("calls") == 1
    assert list(H.outgoing(ctx).rglob("manifest.json")) == []
    assert H.count(ctx.db, "SELECT count(*) FROM packages") == 0
    assert H.cursor(ctx.db) is None
