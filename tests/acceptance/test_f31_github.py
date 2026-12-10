"""F-31 acceptance tests, part 2: reading `authors.csv` through GitHub, and `portraits sync`
(IN-03, IN-11, IN-12).

Shapes this file fixes (the card names the modules and functions; the rest is the plainest
choice, fixed here; `SyncReport` and the stored teachers are fixed in test_f31_sync.py):

- `portraits.teachers.github.fetch_authors_csv(client, token, settings) -> tuple[str, str]`:
  - `client` is F-06's `HttpClient`, `token` the GitHub token, `settings` F-51's `Settings`;
  - it makes exactly one request through `client`: a GET of
    `https://api.github.com/repos/<owner>/<repo>/contents/collection/authors.csv`, `<owner>` and
    `<repo>` being the settings `sources.library_pipeline.owner` and `.repo` (a query string,
    such as `ref`, is allowed), with the header `Authorization: Bearer <token>` (or GitHub's
    older `token <token>`);
  - the answer is GitHub's contents format (JSON, `encoding` `base64`, `content` broken into
    lines); it returns the decoded text and the answer's `sha`. **The second value is the file's
    git blob id, not a commit id:** GitHub's contents answer carries no commit id, and the card
    allows only this one GET (reported to the conductor). It is what `sync_teachers` gets as
    `commit` and stores in `list_row`;
  - the module makes no write call (no POST, PUT, PATCH or DELETE, no `post_json`) and no
    request except through `client` (no httpx or urllib of its own).
- `portraits sync [--json]` (`src/portraits/cli/commands/sync.py`, a module defining F-01's
  `COMMAND`), run here as `main(["sync", "--json"], ctx_factory=...)` with an F-04 `Ctx` from
  `make_test_ctx(db=..., settings=..., env=..., http=..., clock=...)`:
  - it reads `GITHUB_TOKEN` from the secrets file: `ctx.env`, which is F-51's `read_env()` of
    `PORTRAITS_ENV_FILE` (the tests set both the same way, so either way of reading it works);
  - it makes its requests through `ctx.http`, writes through `ctx.db`, and takes `now` from
    `ctx.clock.now()`; then `fetch_authors_csv`, then `sync_teachers`;
  - success: exit 0, one JSON object on stdout, F-01's `{"ok": true, "command": "sync",
    "result": {...}}`, whose `result` is the report (`dataclasses.asdict(SyncReport)`'s keys:
    `commit`, `added`, `renamed`, `updated`, `unchanged`, `left_list`, `row_problems`,
    `refused_ids`, `slug_clashes`, `eligibility`);
  - without `GITHUB_TOKEN`: exit 1, `ok` false, the error's message names `GITHUB_TOKEN`, and
    no request is made;
  - a broken file (F-02's whole-file refusals): exit 1, `ok` false, the error names the
    reason code (for example `missing_column`), and the database is exactly as it was;
  - a GitHub answer that isn't 200 (a 401, say): exit 1, `ok` false, the database exactly as
    it was, and no Wikidata request;
  - the token appears in no output and in no file the run writes.
"""

from __future__ import annotations

import base64
import importlib.util
import inspect
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f31"


def _helpers():
    name = "f31_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "f31_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()

NOW = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)
REPORT_KEYS = {"commit", "added", "renamed", "updated", "unchanged", "left_list",
               "row_problems", "refused_ids", "slug_clashes", "eligibility"}
ON_LIST = [
    "charles-fillmore", "emma-curtis-hopkins", "bertha-example", "clara-example",
    "ralph-waldo-trine", "myrtle-fillmore", "wrong-years", "not-a-person", "gone-missing",
    "emile-coue",
]


def _contents_fixture() -> dict:
    return json.loads((FIXTURES / "github_contents_authors.json").read_text(encoding="utf-8"))


def _auth_ok(request, token: str) -> bool:
    value = request.headers.get("authorization", "")
    return value in (f"Bearer {token}", f"token {token}")


def _expected_path(s) -> str:
    owner, repo = h.pipeline_repo(s)
    return f"/repos/{owner}/{repo}/contents/collection/authors.csv"


def _files_holding(root: Path, secret: str, skip: Path) -> list[str]:
    hits = []
    for p in root.rglob("*"):
        if p.is_file() and p != skip and secret.encode() in p.read_bytes():
            hits.append(str(p.relative_to(root)))
    return hits


# --- fetch_authors_csv ---------------------------------------------------------------------


def test_f31_the_only_github_call_is_a_get_of_authors_csv_with_the_token_as_its_authorization(
    tmp_path, monkeypatch
):
    from portraits.teachers.github import fetch_authors_csv

    contents = _contents_fixture()
    transport = h.Transport(github=contents)
    s = h.settings({"sources.library_pipeline.owner": "f31-owner",
                    "sources.library_pipeline.repo": "f31-pipeline-copy"})
    client, s, _ = h.make_client(tmp_path, monkeypatch, transport, s=s)

    text, commit = fetch_authors_csv(client, h.token(), s)

    assert text == h.main_csv()
    assert commit == contents["sha"] == h.blob_sha(h.main_csv().encode("utf-8"))

    assert transport.count == 1
    (request,) = transport.requests
    assert request.method == "GET"
    assert request.url.scheme == "https" and request.url.host == "api.github.com"
    assert request.url.path == "/repos/f31-owner/f31-pipeline-copy/contents/collection/authors.csv"
    assert _auth_ok(request, h.token())
    assert transport.to("raw.githubusercontent.com") == []


def test_f31_the_github_module_has_no_write_call():
    import portraits.teachers.github as github
    import portraits.teachers.sync as sync

    source = inspect.getsource(github)
    for forbidden in ("post_json", '"POST"', '"PUT"', '"PATCH"', '"DELETE"', "'POST'", "'PUT'",
                      "'PATCH'", "'DELETE'", ".put(", ".patch(", ".delete(", "import httpx",
                      "from httpx", "urllib.request", "import requests", "socket"):
        assert forbidden not in source, forbidden

    # Nor does the sync write anywhere but the database.
    sync_source = inspect.getsource(sync)
    for forbidden in ("post_json", "import httpx", "from httpx", "urllib.request"):
        assert forbidden not in sync_source, forbidden


def test_f31_the_fixture_is_githubs_own_contents_format():
    contents = _contents_fixture()
    assert contents["type"] == "file" and contents["encoding"] == "base64"
    assert contents["path"] == "collection/authors.csv"
    assert "\n" in contents["content"]  # GitHub breaks the base64 into lines
    assert base64.b64decode(contents["content"]).decode("utf-8") == h.main_csv()
    assert contents == h.contents_response(h.main_csv())


# --- portraits sync --json -----------------------------------------------------------------


def _ctx(tmp_path, monkeypatch, transport, *, with_token=True, conn=None):
    from portraits.context import FakeClock, make_test_ctx
    from portraits.db.store import open_test_db

    client, s, env = h.make_client(tmp_path, monkeypatch, transport, with_token=with_token,
                                   name="cmd")
    conn = conn if conn is not None else open_test_db(tmp_path / "cmd.db")
    ctx = make_test_ctx(db=conn, settings=s, env=env, http=client, clock=FakeClock(NOW))
    return ctx, conn, s


def _run(ctx, capsys) -> tuple[int, dict, str]:
    from portraits.cli.__main__ import main

    capsys.readouterr()
    code = main(["sync", "--json"], ctx_factory=lambda: ctx)
    out = capsys.readouterr()
    assert out.out.count("\n") == 1, out.out
    return code, json.loads(out.out), out.out + out.err


def test_f31_portraits_sync_json_prints_the_report_as_one_json_object(
    tmp_path, monkeypatch, capsys
):
    s = h.settings()
    owner, repo = h.pipeline_repo(s)
    contents = h.contents_response(h.main_csv(), owner=owner, repo=repo)
    transport = h.Transport(github=contents)
    ctx, conn, s = _ctx(tmp_path, monkeypatch, transport)

    code, answer, output = _run(ctx, capsys)

    assert code == 0, answer
    assert answer["ok"] is True and answer["command"] == "sync"
    result = answer["result"]
    assert REPORT_KEYS <= set(result)
    assert result["commit"] == contents["sha"]
    assert result["added"] == ON_LIST
    assert [p["reason"] for p in result["row_problems"]] == ["unreadable_date"]
    assert sorted(r["teacher_id"] for r in result["refused_ids"]) == [
        "gone-missing", "not-a-person", "wrong-years"
    ]
    assert result["eligibility"]["charles-fillmore"] == "qid"

    rows = h.teachers(conn)
    assert sorted(rows) == sorted(ON_LIST)
    assert all(json.loads(r["list_row"])["commit"] == contents["sha"] for r in rows.values())
    assert all(datetime.fromisoformat(r["first_seen"]) == NOW for r in rows.values())

    github = transport.to("api.github.com")
    assert len(github) == 1
    assert github[0].method == "GET"
    assert github[0].url.path == _expected_path(s)
    assert _auth_ok(github[0], h.token())
    assert all(r.method == "GET" for r in transport.requests)

    # The token is in no output and in no file the run wrote.
    assert h.token() not in output
    assert _files_holding(tmp_path, h.token(), skip=tmp_path / "secrets.env") == []


def test_f31_portraits_sync_without_github_token_exits_1_naming_the_variable(
    tmp_path, monkeypatch, capsys
):
    transport = h.Transport(github=h.contents_response(h.main_csv()))
    ctx, conn, _ = _ctx(tmp_path, monkeypatch, transport, with_token=False)

    code, answer, _ = _run(ctx, capsys)

    assert code == 1
    assert answer["ok"] is False
    assert "GITHUB_TOKEN" in answer["error"]["message"]
    assert transport.count == 0  # nothing was sent
    assert h.teachers(conn) == {}


@pytest.mark.parametrize("case", ["missing_column", "not_utf8"])
def test_f31_portraits_sync_with_a_broken_file_exits_1_naming_the_reason_and_changes_nothing(
    tmp_path, monkeypatch, capsys, case
):
    from portraits.db.store import open_test_db
    from portraits.teachers.sync import sync_teachers

    # Teachers from an earlier sync.
    conn = open_test_db(tmp_path / "cmd.db")
    seed_client, _, _ = h.make_client(tmp_path, monkeypatch, h.Transport(), name="seed")
    sync_teachers(conn, h.main_csv(), client=seed_client, commit="1" * 40, now=NOW)
    before = h.snapshot(conn)

    if case == "missing_column":
        rows = h.records(h.main_csv())
        col = rows[0].index("dates")
        broken: bytes = h.write_csv([r[:col] + r[col + 1 :] for r in rows]).encode("utf-8")
    else:
        broken = h.main_csv().encode("utf-8").replace("Coué".encode(), b"Cou\xe9")
    s = h.settings()
    owner, repo = h.pipeline_repo(s)
    transport = h.Transport(github=h.contents_response(broken, owner=owner, repo=repo))
    ctx, conn, _ = _ctx(tmp_path, monkeypatch, transport, conn=conn)

    code, answer, _ = _run(ctx, capsys)

    assert code == 1
    assert answer["ok"] is False
    assert case in json.dumps(answer["error"])
    assert h.snapshot(conn) == before
    assert transport.to("www.wikidata.org") == []  # stopped before any search


def test_f31_portraits_sync_when_github_refuses_exits_1_without_the_token_and_changes_nothing(
    tmp_path, monkeypatch, capsys
):
    transport = h.Transport(
        github=(401, {"message": "Bad credentials",
                      "documentation_url": "https://docs.github.com/rest"})
    )
    ctx, conn, _ = _ctx(tmp_path, monkeypatch, transport)
    before = h.snapshot(conn)

    code, answer, output = _run(ctx, capsys)

    assert code == 1
    assert answer["ok"] is False
    assert h.token() not in output
    assert h.snapshot(conn) == before
    assert transport.to("www.wikidata.org") == []
