"""Batch C7 regression tests: the outbound client's pacer, redirects and cache (Gemini Neon's
round 2 audit, R2-13 part 2 and R2-14 parts 2-4; SRC-09, IN-11, RUN-10).

Shapes these tests fix (the rest stays as F-06's and B2A's tests fix it):

- **Pacer** (R2-13 part 2): when the clock's `sleep` raises while a request waits for its turn
  (a `KeyboardInterrupt` or any other exception, during the LoC 3 s pacing or a `Retry-After`
  push-back), the exception reaches the caller, that request is never sent, and the source's
  slot is released: the next request to the source goes out (it doesn't hang).
- **Redirects** (R2-14 part 2): on a redirect to another host, every request header the client
  drops from stored responses (`authorization`, `proxy-authorization`, `cookie`, `set-cookie`,
  `www-authenticate`, any case) is left off the request to the new host.
- **Cache** (R2-14 part 3): a cached GET's stored file (under `cache_dir`) holds no value of a
  secret-bearing request header the caller sent (`Authorization`, `Cookie`), whether the answer
  echoes it in its body or in a header, as record mode already scrubs. The answer is still
  cached (a second GET is served without a request).
- **Concurrent cache writes** (R2-14 part 4): two fetches of the same URL that write its cache
  file at the same time both succeed; the file left is whole JSON and serves the next GET, and
  no temporary file is left beside it. The test makes the collision deterministic by running
  the second fetch to its end inside the first one's rename (`os.replace`, which `Path.replace`
  also calls; `os.rename` too).

Responses come from F-06's recording `httpx.MockTransport` helpers, imported read-only.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading
from pathlib import Path

import httpx
import pytest

from portraits.net.client import make_http_client

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _load("f06_helpers", FIXTURES / "f06" / "f06_helpers.py")

LOC_URL = "https://www.loc.gov/pictures/item/2004672078/?fo=json"
COMMONS_URL = "https://commons.wikimedia.org/w/api.php?action=query&titles=File:C7.jpg"


def _ok(request: httpx.Request) -> httpx.Response:
    return h.json_response({"ok": True, "url": str(request.url)})


def _client(tmp_path, monkeypatch, respond=_ok, clock=None):
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    clock = clock or h.FakeClock()
    rec = h.Recorder(respond, clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )
    return client, rec, clock


def _token(name: str) -> str:
    return "-".join(["c7", "test", name, "token", "7h2k"])


# --- R2-13 part 2: the pacer releases its slot ----------------------------------------------


class _InterruptingClock(h.FakeClock):
    """A fake clock whose first wait raises `error`; later waits pass as usual."""

    def __init__(self, error: BaseException):
        super().__init__()
        self._error = error
        self.raised = False

    def sleep(self, seconds: float) -> None:
        if seconds > 0 and not self.raised:
            self.raised = True
            raise self._error
        super().sleep(seconds)


@pytest.mark.parametrize(
    "error", [KeyboardInterrupt(), RuntimeError("signal")], ids=["KeyboardInterrupt", "error"]
)
def test_c7_an_interrupted_pacing_wait_releases_the_source_s_slot(tmp_path, monkeypatch, error):
    """Neon R2-13 part 2: `_Pacer.acquire` took the slot, then `clock.sleep` raised before
    `_send`'s `try ... finally`, so the `loc` slot (max_in_flight 1) leaked and every later LoC
    request hung."""
    clock = _InterruptingClock(error)
    client, rec, _ = _client(tmp_path, monkeypatch, clock=clock)
    try:
        h.run_with_limit(lambda: client.get(LOC_URL), 5.0)  # starts the 3 s pacing interval
        assert rec.count == 1
        with pytest.raises(type(error)):
            h.run_with_limit(lambda: client.get(LOC_URL + "&sp=2"), 5.0)
        assert clock.raised
        assert rec.count == 1, "the interrupted request was sent"
        resp = h.run_with_limit(lambda: client.get(LOC_URL + "&sp=3"), 5.0)
        assert resp.status == 200
        assert rec.count == 2
    finally:
        client.close()


def test_c7_an_interrupted_retry_after_wait_releases_the_slot(tmp_path, monkeypatch):
    """Neon R2-13 part 2: the same leak during a `Retry-After` push-back after a 429."""
    seen = {"n": 0}
    lock = threading.Lock()

    def respond(request: httpx.Request) -> httpx.Response:
        with lock:
            seen["n"] += 1
            first = seen["n"] == 1
        if first:
            return h.json_response({"slow": "down"}, 429, {"retry-after": "30"})
        return _ok(request)

    clock = _InterruptingClock(KeyboardInterrupt())
    client, rec, _ = _client(tmp_path, monkeypatch, respond=respond, clock=clock)
    try:
        with pytest.raises(KeyboardInterrupt):
            h.run_with_limit(lambda: client.get(LOC_URL), 5.0)
        assert rec.count == 1
        resp = h.run_with_limit(lambda: client.get(LOC_URL + "&sp=2"), 5.0)
        assert resp.status == 200
    finally:
        client.close()


# --- R2-14 part 2: every dropped header is stripped on a cross-host redirect ------------------


@pytest.mark.parametrize(
    "name", ["Authorization", "Proxy-Authorization", "Cookie", "Set-Cookie", "WWW-Authenticate"]
)
def test_c7_a_cross_host_redirect_drops_every_credential_header(tmp_path, monkeypatch, name):
    """Neon R2-14 part 2: only `Authorization` was stripped on a redirect to another host, so a
    caller's `Cookie` or `Proxy-Authorization` followed it."""
    target = "https://upload.wikimedia.org/wikipedia/commons/c/c7/C7.jpg"

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == "commons.wikimedia.org":
            return httpx.Response(302, headers={"location": target})
        return _ok(request)

    client, rec, _ = _client(tmp_path, monkeypatch, respond=respond)
    value = _token("redirect")
    try:
        resp = h.run_with_limit(lambda: client.get(COMMONS_URL, headers={name: value}))
    finally:
        client.close()
    assert resp.status == 200
    assert [r.url.host for r in rec.requests] == ["commons.wikimedia.org", "upload.wikimedia.org"]
    assert rec.requests[0].headers.get(name) == value  # sent to the host it was meant for
    second = rec.requests[1]
    assert name.lower() not in {k.lower() for k in second.headers.keys()}
    assert value not in json.dumps(dict(second.headers))


# --- R2-14 part 3: cached GETs scrub header secrets -----------------------------------------


@pytest.mark.parametrize(
    ("name", "make_value"),
    [
        ("Authorization", lambda t: f"Bearer {t}"),
        ("Cookie", lambda t: f"session={t}"),
        ("Cookie", lambda t: t),
    ],
    ids=["authorization", "cookie-pair", "cookie-bare"],
)
def test_c7_a_cached_get_stores_no_header_secret(tmp_path, monkeypatch, name, make_value):
    """Neon R2-14 part 3: `_store` scrubbed only the secrets file's values, not the caller's
    header values, so an answer echoing them was written to the cache as is."""
    token = _token("cache")
    value = make_value(token)

    def respond(request: httpx.Request) -> httpx.Response:
        echoed = request.headers.get(name, "")
        return h.json_response({"echo": echoed}, headers={"x-echo": echoed})

    client, rec, _ = _client(tmp_path, monkeypatch, respond=respond)
    try:
        first = h.run_with_limit(lambda: client.get(COMMONS_URL, headers={name: value}))
        assert token in first.text  # the caller still gets the answer as sent
        files = [p for p in (tmp_path / "cache").rglob("*") if p.is_file()]
        assert files, "the answer was not cached"
        for path in files:
            assert token not in path.read_text(encoding="utf-8", errors="replace"), path.name
        h.run_with_limit(lambda: client.get(COMMONS_URL, headers={name: value}))
        assert rec.count == 1, "the second GET was not served from the cache"
    finally:
        client.close()


# --- R2-14 part 4: concurrent writes of the same cache file ---------------------------------


def test_c7_two_fetches_writing_the_same_cache_file_both_succeed(tmp_path, monkeypatch):
    """Neon R2-14 part 4: `_write_json` used the fixed temp name `<sha>.json.tmp`, so when two
    fetches of one URL wrote at once, the second's rename moved the first's temp file away and
    the first failed with `FileNotFoundError` (or left truncated JSON)."""
    client, rec, _ = _client(tmp_path, monkeypatch)
    cache = tmp_path / "cache"
    real_replace, real_rename = os.replace, os.rename
    state = {"nested": False, "ran": False}
    errors: list[BaseException] = []

    def interleave(dst) -> None:
        if state["nested"] or state["ran"]:
            return
        dst = Path(dst)
        if dst.parent != cache or dst.suffix != ".json":
            return
        state["nested"] = True
        state["ran"] = True
        try:
            # the other fetch runs to its end while this one is about to rename
            h.run_with_limit(lambda: client.get(COMMONS_URL), 5.0)
        except BaseException as e:  # noqa: BLE001 - reported by the assertion below
            errors.append(e)
        finally:
            state["nested"] = False

    def replace(src, dst, *args, **kwargs):
        interleave(dst)
        return real_replace(src, dst, *args, **kwargs)

    def rename(src, dst, *args, **kwargs):
        interleave(dst)
        return real_rename(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(os, "rename", rename)
    try:
        resp = h.run_with_limit(lambda: client.get(COMMONS_URL), 5.0)
    finally:
        monkeypatch.setattr(os, "replace", real_replace)
        monkeypatch.setattr(os, "rename", real_rename)
    try:
        assert state["ran"], "the cache file was never renamed into place"
        assert errors == []
        assert resp.status == 200
        assert rec.count == 2
        files = sorted(p.name for p in cache.rglob("*") if p.is_file())
        assert len(files) == 1 and files[0].endswith(".json"), files
        doc = json.loads((cache / files[0]).read_text(encoding="utf-8"))
        assert doc["status"] == 200
        again = h.run_with_limit(lambda: client.get(COMMONS_URL), 5.0)
        assert again.status == 200
        assert rec.count == 2, "the cache file left could not serve the next GET"
    finally:
        client.close()
