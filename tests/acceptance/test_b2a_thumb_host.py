"""Batch B2a, Neon 2.2 (host part): `thumb.wikimedia.org` joins the allowlist (SRC-01, PIP-21).

Wikimedia plans to serve `imageinfo.thumburl` from `thumb.wikimedia.org` (Phabricator T427465,
T431719; triage 2026-12-10); `upload.wikimedia.org` stays. Shapes this file fixes:

- The committed settings' `sources.allowed_hosts` holds `thumb.wikimedia.org` beside
  `upload.wikimedia.org`, and `load_settings()` accepts it (it's one of SRC-01's hosts in
  `portraits.config`).
- `HttpClient` reaches it over https, as the `wikimedia` source: it shares the `wikimedia` pacing
  rule (`sources.pacing.wikimedia`) and its successful GETs are cached like Commons'.
- The registered Commons source (`portraits.sources.registry.load_sources()`, name `"commons"`)
  lists it among its `hosts`, with `www.wikidata.org`, `commons.wikimedia.org` and
  `upload.wikimedia.org`.

The spec and the workstation hand-off are the conductor's, not tested here.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

from portraits.net.client import HostNotAllowedError, make_http_client

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
THUMB = ("https://thumb.wikimedia.org/wikipedia/commons/thumb/3/3c/Charles_Fillmore_1920.jpg/"
         "1280px-Charles_Fillmore_1920.jpg")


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


def _jpeg(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"\xff\xd8f\xff\xd9")


def test_b2a_thumb_wikimedia_org_is_in_the_committed_allowed_hosts():
    """Neon 2.2 (host): the committed allowlist lacked `thumb.wikimedia.org`."""
    from portraits.config import load_settings

    hosts = set(load_settings().value("sources.allowed_hosts"))
    assert "thumb.wikimedia.org" in hosts
    assert "upload.wikimedia.org" in hosts


def test_b2a_the_client_fetches_a_thumb_wikimedia_org_preview_and_caches_it(
    tmp_path, monkeypatch
):
    """Neon 2.2 (host): every real Commons preview on the new host failed with
    HostNotAllowedError; it's a Wikimedia host, cached like Commons."""
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    clock = h.FakeClock()
    rec = h.Recorder(_jpeg, clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )
    first = client.get(THUMB)
    assert first.status == 200
    assert first.body == b"\xff\xd8f\xff\xd9"
    again = client.get(THUMB)
    assert again.body == first.body
    assert rec.count == 1, "a Wikimedia preview wasn't served from the cache"
    # https only, as every external host
    with pytest.raises(HostNotAllowedError):
        client.get(THUMB.replace("https://", "http://"))
    assert rec.count == 1


def test_b2a_thumb_wikimedia_org_shares_the_wikimedia_pacing(tmp_path, monkeypatch):
    """Neon 2.2 (host): the new host is paced as part of the `wikimedia` source, not alone."""
    from portraits.config import load_settings, read_env

    env_file = tmp_path / "secrets.env"
    env_file.write_text(f"USER_AGENT_CONTACT={h.CONTACT}\n", encoding="utf-8")
    env_file.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    settings = load_settings(overrides={"sources.pacing.wikimedia.min_interval_s": 5.0})
    env = read_env(env_file)

    clock = h.FakeClock()
    rec = h.Recorder(lambda r: h.json_response({"ok": True}), clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )
    client.get("https://commons.wikimedia.org/w/api.php?action=query&titles=File:A.jpg")
    client.get(THUMB)
    assert rec.count == 2
    assert rec.times[1] - rec.times[0] >= 5 - 1e-6, rec.times


def test_b2a_the_registered_commons_source_lists_thumb_wikimedia_org():
    """Neon 2.2 (host): `registered/commons.py` listed only `upload.wikimedia.org`."""
    from portraits.sources.registry import load_sources

    commons = next(s for s in load_sources() if s.name == "commons")
    assert {
        "www.wikidata.org",
        "commons.wikimedia.org",
        "upload.wikimedia.org",
        "thumb.wikimedia.org",
    } <= set(commons.hosts)
