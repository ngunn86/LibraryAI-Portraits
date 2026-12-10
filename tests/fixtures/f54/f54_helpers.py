"""Helpers for F-54's gate tests: a replay-mode world over `tests/fixtures/f54/recorded/`, and the
gate's own glue from a source's `FoundCandidate` to F-32's `RightsEntry`.

Every name taken from other cards is here, so a ruling that renames one changes one place:
F-51's `load_settings(overrides=...)` and `read_env(path)`; F-06's `make_http_client(settings,
env, *, mode="replay", fixture_dir=..., cache_dir=...)`, `normalise_url`; F-04's
`make_test_ctx(...)`, `FakeClock`, `open_test_db`; F-01's `main([...], ctx_factory=...)`; F-32's
`RightsEntry`.

Phase 2 has no code that hands a source's findings to the rights log (that is F-11's gatherer, in
Phase 5), so `to_entry` maps the fields itself: every `RightsEntry` field is taken from the
`FoundCandidate` attribute of the same name, except `rights_evidence`, which F-07 gives as a
`RightsEvidence` (statements and licence link) and F-32 stores as text: here, its statements
joined with " | ", then the licence link, if any.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent
RECORDED = FIXTURES / "recorded"
OWNER = "f54-owner"  # the made-up library-pipeline owner in the GitHub answer's URL
CONTACT = "f54-tests@example.invalid"
NOW = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 11, 3, 0, tzinfo=UTC)


def token() -> str:
    """A fake GitHub token, built at run time (no secret-shaped literal in the repo)."""
    return "_".join(["f54", "test", "github", "token", "0054"])


def recorded_urls() -> list[str]:
    """The URL of every response in `recorded/` (GitHub's included)."""
    return [
        json.loads(p.read_text(encoding="utf-8"))["url"] for p in sorted(RECORDED.glob("*.json"))
    ]


@dataclass
class World:
    ctx: Any
    conn: Any
    client: Any
    settings: Any
    env: Any
    requests: list[str] = field(default_factory=list)


def make_world(tmp_path: Path, monkeypatch) -> World:
    """F-06's client in **replay** mode over `recorded/` (no transport: nothing can leave), with
    every GET it's asked for kept in `.requests`; a migrated database on `tmp_path`; and an F-04
    context holding them, the settings naming `f54-owner`'s library-pipeline and a secrets file
    with the fake token."""
    from portraits.config import load_settings, read_env
    from portraits.context import FakeClock, make_test_ctx
    from portraits.db.store import open_test_db
    from portraits.net.client import make_http_client

    env_file = tmp_path / "secrets.env"
    env_file.write_text(f"USER_AGENT_CONTACT={CONTACT}\nGITHUB_TOKEN={token()}\n",
                        encoding="utf-8")
    os.chmod(env_file, 0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    settings = load_settings(overrides={"sources.library_pipeline.owner": OWNER})
    env = read_env(env_file)
    client = make_http_client(settings, env, mode="replay", fixture_dir=FIXTURES,
                              cache_dir=tmp_path / "http-cache")
    world_requests: list[str] = []
    real_get = client.get

    def logged_get(url, **kwargs):
        world_requests.append(str(url))
        return real_get(url, **kwargs)

    monkeypatch.setattr(client, "get", logged_get)  # get_json goes through self.get
    conn = open_test_db(tmp_path / "f54.db")
    ctx = make_test_ctx(db=conn, settings=settings, env=env, http=client,
                        clock=FakeClock(NOW))
    return World(ctx=ctx, conn=conn, client=client, settings=settings, env=env,
                 requests=world_requests)


def run_command(world: World, capsys, *args: str) -> tuple[int, dict]:
    """`portraits <args> --json` on the world's context: the exit code and the one JSON line."""
    from portraits.cli.__main__ import main

    capsys.readouterr()
    code = main([*args, "--json"], ctx_factory=lambda: world.ctx)
    out = capsys.readouterr().out
    assert out.count("\n") == 1, out
    return code, json.loads(out)


def rights_text(evidence: Any) -> str | None:
    """F-07's `RightsEvidence` as the text F-32 keeps."""
    if evidence is None:
        return None
    parts = [str(s) for s in (getattr(evidence, "statements", None) or ())]
    if getattr(evidence, "licence_url", None):
        parts.append(str(evidence.licence_url))
    return " | ".join(parts) or None


def to_entry(teacher_id: str, found: Any, seen_at: datetime):
    """The gate's glue: one source finding as F-32's `RightsEntry`."""
    from portraits.sources.rights_log import RightsEntry

    values: dict[str, Any] = {}
    for f in fields(RightsEntry):
        if f.name in ("teacher_id", "seen_at"):
            continue
        if f.name == "rights_evidence":
            values[f.name] = rights_text(getattr(found, "rights_evidence", None))
        elif hasattr(found, f.name):
            values[f.name] = getattr(found, f.name)
    return RightsEntry(teacher_id=teacher_id, seen_at=seen_at, **values)
