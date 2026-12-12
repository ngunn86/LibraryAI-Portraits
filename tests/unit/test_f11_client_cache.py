"""F-11 ruling: `get(..., cache=False)` neither reads nor writes the client's cache."""

from __future__ import annotations

import httpx

from portraits.config import Env, load_settings
from portraits.context import FakeClock
from portraits.net.client import make_http_client

URL = "https://upload.wikimedia.org/wikipedia/commons/f/f1/x.jpg"


def _client(tmp_path, calls):
    def respond(request):
        calls.append(str(request.url))
        return httpx.Response(200, content=f"body {len(calls)}".encode())

    return make_http_client(
        load_settings(),
        Env.for_tests(),
        transport=httpx.MockTransport(respond),
        clock=FakeClock(),
        cache_dir=tmp_path / "c",
    )


def test_f11_cache_false_neither_reads_nor_writes_the_cache(tmp_path):
    calls = []
    client = _client(tmp_path, calls)
    first = client.get(URL, cache=False)
    assert not (tmp_path / "c").exists()  # nothing written
    cached = client.get(URL)  # fetched and cached
    again = client.get(URL, cache=False)  # not read from the cache
    assert [first.body, cached.body, again.body] == [b"body 1", b"body 2", b"body 3"]
    assert len(calls) == 3
    assert client.get(URL).body == b"body 2"  # the cached answer is still there


def test_f11_the_default_still_caches_source_hosts(tmp_path):
    calls = []
    client = _client(tmp_path, calls)
    client.get(URL)
    client.get(URL)
    assert len(calls) == 1
