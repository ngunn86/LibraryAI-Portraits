"""Batch B2a, Neon 2.1: the outbound client's allowlist can't be bypassed (SRC-01, RUN-10).

Shapes this file fixes (the rest stays as F-06's tests fix it):

- **No proxy from the environment** (part 1): `HttpClient` never routes a request through a
  proxy named in `HTTPS_PROXY`, `https_proxy` or `ALL_PROXY` (httpx's `trust_env=False` for every
  client it makes). Tested without a transport, so httpx's own network transport runs: a request
  to an allowed source host never reaches a stand-in proxy on loopback. (Under the test guard the
  direct connection is then refused; the test only asserts the proxy saw nothing.)
- **Credentials and backslashes** (part 3): a URL with a user name or password (`user:pass@`,
  `user@`, `:pass@`) or a backslash in it is refused with `HostNotAllowedError` before anything
  leaves, by `get`, `get_json` and `post_json`. The error for a URL with credentials names the
  URL's host (as F-06 fixes for every refusal).
- **Ports** (part 3): an external host is reached only on https's own port: an explicit port
  other than 443 is refused with `HostNotAllowedError` naming the host; an explicit `:443` is
  allowed.
- **Redirects** (part 2): a redirect from an external host to a loopback address (the local model
  endpoint or ComfyUI, both on the allowlist for direct calls) is refused with
  `HostNotAllowedError`, and the loopback address is never requested. A redirect to a URL the
  checks above refuse (credentials, an odd port) is refused the same way.

Responses come from F-06's recording `httpx.MockTransport` helpers, imported read-only.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

from portraits.net.client import HostNotAllowedError, make_http_client

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


b = _load("b2a_helpers", FIXTURES / "b2a" / "b2a_helpers.py")
h = b.load_f06_helpers()


def _ok(request: httpx.Request) -> httpx.Response:
    return h.json_response({"ok": True, "url": str(request.url)})


def _client(tmp_path, monkeypatch, respond=_ok):
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    clock = h.FakeClock()
    rec = h.Recorder(respond, clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )
    return client, rec, settings


def _nothing_cached(tmp_path) -> bool:
    cache = tmp_path / "cache"
    return not cache.exists() or not any(p.is_file() for p in cache.rglob("*"))


# --- part 1: proxies from the environment ---------------------------------------------------


@pytest.mark.loopback
@pytest.mark.parametrize("variable", ["HTTPS_PROXY", "https_proxy", "ALL_PROXY"])
def test_b2a_a_proxy_named_in_the_environment_is_never_used(tmp_path, monkeypatch, variable):
    """Neon 2.1 part 1: `trust_env=True` sent every non-loopback request to whatever proxy the
    environment named, a host off the allowlist."""
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    with b.StandInProxy() as proxy:
        monkeypatch.setenv(variable, f"http://127.0.0.1:{proxy.port}")
        client = make_http_client(settings, env, clock=h.FakeClock(), cache_dir=tmp_path / "c")
        url = "https://www.wikidata.org/wiki/Special:EntityData/Q1.json"
        try:
            with pytest.raises(Exception) as caught:  # the guard refuses the direct connection
                h.run_with_limit(lambda: client.get(url))
        finally:
            client.close()
        assert proxy.connections == 0, f"the request went through the proxy: {proxy.lines}"
    assert not isinstance(caught.value, HostNotAllowedError), caught.value


# --- part 3: credentials, backslashes and ports --------------------------------------------

WITH_CREDENTIALS = {
    "https://user:pass@www.wikidata.org/w/api.php?action=wbgetentities&ids=Q1": "www.wikidata.org",
    "https://user@commons.wikimedia.org/w/api.php?action=query": "commons.wikimedia.org",
    "https://:pass@www.loc.gov/photos/?q=fillmore&fo=json": "www.loc.gov",
}

WITH_BACKSLASHES = [
    # urlsplit and httpx both read the host as www.wikidata.org, and send "evil.example\" as
    # credentials; a WHATWG reader takes the backslash as a slash and the host as evil.example
    "https://evil.example\\@www.wikidata.org/w/api.php",
    "https://evil.example\\@api.github.com/repos/x/y/contents/z",
    "https://www.loc.gov\\@commons.wikimedia.org/w/api.php",
]

ODD_PORTS = {
    "https://www.loc.gov:8443/photos/?q=fillmore": "www.loc.gov",
    "https://www.wikidata.org:80/w/api.php": "www.wikidata.org",
    "https://api.github.com:444/repos/x/y/contents/z": "api.github.com",
    "https://upload.wikimedia.org:8080/wikipedia/commons/a/ab/F.jpg": "upload.wikimedia.org",
}


@pytest.mark.parametrize("url", list(WITH_CREDENTIALS), ids=["user-pass", "user", "pass"])
def test_b2a_a_url_carrying_credentials_is_refused_before_leaving(tmp_path, monkeypatch, url):
    """Neon 2.1 part 3: a URL with userinfo passed the allowlist and was sent, credentials and
    all."""
    client, rec, _ = _client(tmp_path, monkeypatch)
    for call in (client.get, client.get_json, lambda u: client.post_json(u, {"x": 1})):
        with pytest.raises(HostNotAllowedError) as caught:
            call(url)
        assert WITH_CREDENTIALS[url] in str(caught.value), str(caught.value)
    assert rec.count == 0, rec.urls
    assert _nothing_cached(tmp_path)


@pytest.mark.parametrize("url", WITH_BACKSLASHES, ids=["wikidata", "github", "commons"])
def test_b2a_a_url_with_a_backslash_is_refused_before_leaving(tmp_path, monkeypatch, url):
    """Neon 2.1 part 3: parsers disagree on a backslash in the authority (urlsplit vs httpx vs
    WHATWG), so such a URL is refused outright."""
    client, rec, _ = _client(tmp_path, monkeypatch)
    for call in (client.get, client.get_json, lambda u: client.post_json(u, {"x": 1})):
        with pytest.raises(HostNotAllowedError):
            call(url)
    assert rec.count == 0, rec.urls
    assert _nothing_cached(tmp_path)


@pytest.mark.parametrize("url", list(ODD_PORTS), ids=["loc-8443", "wikidata-80", "github-444",
                                                      "upload-8080"])
def test_b2a_an_external_host_on_a_port_other_than_443_is_refused(tmp_path, monkeypatch, url):
    """Neon 2.1 part 3: external https hosts were allowed on any port."""
    client, rec, _ = _client(tmp_path, monkeypatch)
    for call in (client.get, client.get_json, lambda u: client.post_json(u, {"x": 1})):
        with pytest.raises(HostNotAllowedError) as caught:
            call(url)
        assert ODD_PORTS[url] in str(caught.value), str(caught.value)
    assert rec.count == 0, rec.urls


def test_b2a_an_explicit_port_443_is_still_allowed(tmp_path, monkeypatch):
    """Neon 2.1 part 3 (the other side): https's own port, written out, is fine."""
    client, rec, _ = _client(tmp_path, monkeypatch)
    resp = client.get("https://www.loc.gov:443/photos/?q=fillmore&fo=json")
    assert resp.status == 200
    assert rec.count == 1
    assert rec.requests[0].url.host == "www.loc.gov"


# --- part 2: redirects ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "endpoint,path",
    [("models.local.endpoint", "/models"), ("models.comfyui.endpoint", "/history")],
    ids=["llama-server", "comfyui"],
)
def test_b2a_a_redirect_from_an_external_host_to_loopback_is_refused(
    tmp_path, monkeypatch, endpoint, path
):
    """Neon 2.1 part 2: a 302 from an allowed external host to the local model server or
    ComfyUI passed, because both are on the allowlist for direct calls."""
    where: dict[str, str] = {}

    def respond(request):
        if request.url.host == "commons.wikimedia.org":
            return httpx.Response(302, headers={"location": where["target"]})
        return h.json_response({"reached": str(request.url)})

    client, rec, settings = _client(tmp_path, monkeypatch, respond)
    where["target"] = settings.value(endpoint).rstrip("/") + path
    assert where["target"].startswith("http://127.0.0.1:"), where["target"]
    with pytest.raises(HostNotAllowedError):
        client.get("https://commons.wikimedia.org/w/api.php?action=query&titles=File:A.jpg")
    assert rec.urls == [
        "https://commons.wikimedia.org/w/api.php?action=query&titles=File:A.jpg"
    ], rec.urls
    assert _nothing_cached(tmp_path)


@pytest.mark.parametrize(
    "location",
    [
        "https://user:pass@upload.wikimedia.org/wikipedia/commons/a/ab/F.jpg",
        "https://evil.example\\@upload.wikimedia.org/wikipedia/commons/a/ab/F.jpg",
        "https://upload.wikimedia.org:8443/wikipedia/commons/a/ab/F.jpg",
    ],
    ids=["credentials", "backslash", "odd-port"],
)
def test_b2a_a_redirect_to_a_url_the_checks_refuse_is_refused(tmp_path, monkeypatch, location):
    """Neon 2.1 parts 2 and 3: redirect targets get the same URL checks as first requests."""

    def respond(request):
        if request.url.host == "commons.wikimedia.org":
            return httpx.Response(302, headers={"location": location})
        return h.json_response({"reached": str(request.url)})

    client, rec, _ = _client(tmp_path, monkeypatch, respond)
    with pytest.raises(HostNotAllowedError):
        client.get("https://commons.wikimedia.org/w/index.php?title=Special:FilePath/F.jpg")
    assert rec.count == 1, rec.urls
