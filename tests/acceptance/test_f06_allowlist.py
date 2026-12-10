"""F-06 acceptance tests: the outbound client's host allowlist (SRC-01, SRC-10, AC-06).

Shapes these tests fix (with tests/acceptance/test_f06_requests.py and test_f06_record_replay.py):
- `portraits.net.client.make_http_client(settings, env, *, mode="live", fixture_dir=None,
  transport=None, clock=None, cache_dir=None) -> HttpClient`, as the card fixes it. `settings`
  comes from F-51's `portraits.config.load_settings(...)`, `env` from F-51's `read_env(path)`.
  When `transport` is given (an `httpx.MockTransport`), every request that passes the client's
  checks goes through it; without one, the client uses httpx's own network transport.
- `HttpClient.get(url, *, headers=None) -> Response` with `.url` (str), `.status` (int),
  `.headers` (a mapping; looked up here without regard to case) and `.body` (bytes);
  `get_json(url)` returns the parsed JSON body; `post_json(url, body, *, headers=None)` sends
  `body` as JSON and returns the answer's parsed JSON body.
- The errors `HostNotAllowedError`, `NoRecordingError`, `TooManyRedirectsError`, importable from
  `portraits.net.client`. A refused host's error message contains the host name.
- The allowlist is checked before anything leaves the process: a refused URL never reaches the
  transport, and without a transport it raises `HostNotAllowedError` (not a connection error).
  Hosts compare without regard to case; the host is the URL's real host (so
  `https://www.wikidata.org@example.com/` is `example.com`).
- Loopback is allowed only at the local model endpoint's own host and port, from settings
  (the key the helpers write is `models.local.endpoint`; see tests/fixtures/f06/f06_helpers.py,
  the one place that names F-51's settings keys).
- `openrouter.ai` is allowed only while `models.cloud.enabled` is on (and the key is present).
- The library's API host comes from `library.api_base`.
- `clock`: any object with `sleep(seconds)` and `monotonic()`, `time()` and `now()` (an aware
  UTC datetime); the client reads time and waits only through it, never through `time.sleep`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

from portraits.net.client import HostNotAllowedError, make_http_client


def _helpers():
    name = "f06_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / "fixtures" / "f06" / "f06_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()

SOURCE_HOSTS = [
    "www.wikidata.org",
    "commons.wikimedia.org",
    "upload.wikimedia.org",
    "www.loc.gov",
    "loc.gov",
    "tile.loc.gov",
    "id.loc.gov",
    "api.wellcomecollection.org",
    "iiif.wellcomecollection.org",
    "api.github.com",
]


def _ok(request: httpx.Request) -> httpx.Response:
    return h.json_response({"ok": True, "url": str(request.url)})


def test_f06_a_request_to_a_host_outside_the_allowlist_fails_before_leaving_the_process(
    tmp_path, monkeypatch
):
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    clock = h.FakeClock()
    rec = h.Recorder(_ok, clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )

    cases = {
        "https://example.com/": "example.com",
        "https://www.wikidata.org.example.com/w/api.php": "www.wikidata.org.example.com",
        "https://www.wikidata.org@example.com/x": "example.com",
        "https://archive.org/details/anything": "archive.org",
        "https://api.dp.la/v2/items": "api.dp.la",
    }
    for url, host in cases.items():
        with pytest.raises(HostNotAllowedError) as caught:
            client.get(url)
        assert host in str(caught.value), (url, str(caught.value))
    with pytest.raises(HostNotAllowedError):
        client.get_json("https://example.com/data.json")
    with pytest.raises(HostNotAllowedError):
        client.post_json("https://example.com/upload", {"x": 1})

    # Nothing reached the transport, and nothing was cached for the refused URLs.
    assert rec.count == 0
    cache = tmp_path / "cache"
    assert not cache.exists() or not any(p.is_file() for p in cache.rglob("*"))


def test_f06_a_refused_host_raises_before_any_connection_without_a_transport(tmp_path, monkeypatch):
    # No transport: a real httpx client underneath. The offline guard would turn any attempt to
    # connect (or look up the name) into a connection error; the client must refuse first.
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    client = make_http_client(settings, env, clock=h.FakeClock(), cache_dir=tmp_path / "cache")
    with pytest.raises(HostNotAllowedError) as caught:
        client.get("https://example.com/")
    assert "example.com" in str(caught.value)


def test_f06_every_adopted_source_host_and_github_are_allowed(tmp_path, monkeypatch):
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    clock = h.FakeClock()
    rec = h.Recorder(_ok, clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )
    for host in SOURCE_HOSTS:
        resp = client.get(f"https://{host}/f06-allowed-check?host={host}")
        assert resp.status == 200, host
    # Host names compare without regard to case.
    assert client.get("https://WWW.Wikidata.ORG/f06-case-check").status == 200
    assert rec.count == len(SOURCE_HOSTS) + 1


def test_f06_the_library_api_host_comes_from_settings(tmp_path, monkeypatch):
    settings, env = h.make_env_and_settings(
        tmp_path, monkeypatch, library_api="https://library.example.org/api"
    )
    clock = h.FakeClock()
    rec = h.Recorder(_ok, clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )
    assert client.get("https://library.example.org/api/portraits/outbox").status == 200
    with pytest.raises(HostNotAllowedError) as caught:
        client.get("https://other.example.org/api/portraits/outbox")
    assert "other.example.org" in str(caught.value)
    assert rec.urls == ["https://library.example.org/api/portraits/outbox"]


def test_f06_openrouter_is_refused_while_the_cloud_fallback_is_off(tmp_path, monkeypatch):
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)  # cloud off: the default
    clock = h.FakeClock()
    rec = h.Recorder(_ok, clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )
    with pytest.raises(HostNotAllowedError) as caught:
        client.post_json("https://openrouter.ai/api/v1/chat/completions", {"model": "m"})
    assert "openrouter.ai" in str(caught.value)
    with pytest.raises(HostNotAllowedError):
        client.get("https://openrouter.ai/api/v1/models")
    assert rec.count == 0


def test_f06_openrouter_is_allowed_while_the_cloud_fallback_is_on(tmp_path, monkeypatch):
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch, cloud=True)
    clock = h.FakeClock()
    rec = h.Recorder(_ok, clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )
    answer = client.post_json("https://openrouter.ai/api/v1/chat/completions", {"model": "m"})
    assert answer["ok"] is True
    assert rec.count == 1


@pytest.mark.loopback
def test_f06_loopback_is_allowed_only_at_the_local_model_endpoints_host_and_port(
    tmp_path, monkeypatch
):
    with h.StandInModelServer() as server:
        base = f"http://127.0.0.1:{server.port}/v1"
        settings, env = h.make_env_and_settings(tmp_path, monkeypatch, model_endpoint=base)
        client = make_http_client(settings, env, clock=h.FakeClock(), cache_dir=tmp_path / "cache")

        models = client.get_json(f"{base}/models")
        assert models["data"][0]["id"] == "stand-in-model"
        answer = client.post_json(f"{base}/chat/completions", {"model": "stand-in-model"})
        assert answer["choices"][0]["message"]["content"] == '{"ok": true}'
        assert [s[0] for s in server.seen] == ["GET", "POST"]

        other = server.port + 1 if server.port < 65535 else server.port - 1
        for url in (f"http://127.0.0.1:{other}/v1/models", "http://127.0.0.1/v1/models"):
            with pytest.raises(HostNotAllowedError) as caught:
                client.get(url)
            assert "127.0.0.1" in str(caught.value)
        assert len(server.seen) == 2


@pytest.mark.loopback
def test_f06_loopback_is_refused_when_settings_name_no_endpoint_there(tmp_path, monkeypatch):
    with h.StandInModelServer() as server:
        settings, env = h.make_env_and_settings(tmp_path, monkeypatch)  # the install's endpoint
        client = make_http_client(settings, env, clock=h.FakeClock(), cache_dir=tmp_path / "cache")
        with pytest.raises(HostNotAllowedError):
            client.get(f"http://127.0.0.1:{server.port}/v1/models")
        assert server.seen == []
