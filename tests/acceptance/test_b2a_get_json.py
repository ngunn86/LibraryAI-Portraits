"""Batch B2a, Neon 2.9 (CAPTCHA part): `get_json` on a 200 CAPTCHA page raises a clean error
(SRC-09).

Shapes this file fixes:

- When a source still answers with an HTML CAPTCHA page (status 200, `text/html`, "captcha" in
  the body; F-06's `tests/fixtures/f06/captcha.html`) after the client's retries,
  `HttpClient.get_json` raises `portraits.net.client.HttpStatusError` (or a subclass of it), with
  `.url` the URL asked for and `.status` the answer's status; never `json.JSONDecodeError` (or
  any other `ValueError`) from parsing the page.
- `get` itself is unchanged: it still returns the last answer after its retries (F-06).
- Nothing is cached for the page: asking again reaches the transport again.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

from portraits.net.client import HttpStatusError, make_http_client

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CAPTCHA = (FIXTURES / "f06" / "captcha.html").read_bytes()
URL = "https://www.loc.gov/item/2004672085/?fo=json"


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


def _captcha(request: httpx.Request) -> httpx.Response:
    headers = {"content-type": "text/html; charset=utf-8"}
    return httpx.Response(200, headers=headers, content=CAPTCHA)


def test_b2a_get_json_on_a_lasting_captcha_page_raises_http_status_error(tmp_path, monkeypatch):
    """Neon 2.9 (CAPTCHA): after its retries `get_json` fell through to `resp.json()` and raised
    an opaque JSONDecodeError."""
    assert b"captcha" in CAPTCHA.lower()
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    clock = h.FakeClock()
    rec = h.Recorder(_captcha, clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )

    with pytest.raises(Exception) as caught:
        client.get_json(URL)
    err = caught.value
    assert isinstance(err, HttpStatusError), repr(err)
    assert not isinstance(err, ValueError), repr(err)
    assert err.url == URL
    assert err.status == 200
    tries = rec.count
    assert tries >= 2, "the CAPTCHA page wasn't retried"

    # `get` still hands back the last answer, and nothing was cached.
    resp = client.get(URL)
    assert resp.status == 200
    assert rec.count > tries
