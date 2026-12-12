"""F-19 builder's unit tests: the one client's multipart upload, only at ComfyUI (ruling)."""

from __future__ import annotations

import httpx
import pytest

from portraits.config import Env, load_settings
from portraits.net.client import (
    HostNotAllowedError,
    HttpStatusError,
    NoRecordingError,
    make_http_client,
)

COMFY = "http://127.0.0.1:8188"


class _Clock:
    def __init__(self):
        self.t = 0.0

    def sleep(self, s):
        self.t += max(s, 0)

    def monotonic(self):
        return self.t

    def time(self):
        return 1_800_000_000.0 + self.t

    def now(self):  # pragma: no cover - unused here
        raise NotImplementedError


def _client(tmp_path, respond, **kw):
    settings = load_settings(overrides={"models.comfyui.endpoint": COMFY})
    return make_http_client(
        settings,
        Env.for_tests(),
        transport=httpx.MockTransport(respond),
        clock=_Clock(),
        cache_dir=tmp_path / "c",
        **kw,
    )


def test_f19_post_file_sends_one_multipart_request_with_the_user_agent(tmp_path):
    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(200, json={"name": "a.png", "subfolder": "", "type": "input"})

    client = _client(tmp_path, respond)
    data = b"\x89PNG-not-really"
    answer = client.post_file(
        f"{COMFY}/upload/image", {"image": ("a.png", data, "image/png")}, {"overwrite": "true"}
    )
    assert answer == {"name": "a.png", "subfolder": "", "type": "input"}
    assert len(seen) == 1
    req = seen[0]
    assert req.method == "POST"
    assert req.headers["content-type"].startswith("multipart/form-data; boundary=")
    assert "NexusPortraits" in req.headers["user-agent"]
    body = req.content
    assert b'name="image"; filename="a.png"' in body
    assert data in body
    assert b'name="overwrite"' in body


def test_f19_post_file_raises_on_an_http_error_and_is_not_retried(tmp_path):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(500, json={"error": "x"})

    client = _client(tmp_path, respond)
    with pytest.raises(HttpStatusError) as err:
        client.post_file(f"{COMFY}/upload/image", {"image": ("a.png", b"x", "image/png")})
    assert err.value.status == 500
    assert len(calls) == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8080/upload/image",  # the local model server: loopback, wrong port
        "http://127.0.0.1:9999/upload/image",  # loopback, no endpoint at all
        "https://commons.wikimedia.org/w/api.php",  # allowlisted for GETs, never for uploads
        "https://api.github.com/upload",
        "https://example.org/upload/image",
    ],
)
def test_f19_post_file_is_refused_before_sending_anywhere_but_comfyui(tmp_path, url):
    calls = []

    def respond(request):  # pragma: no cover - must not be reached
        calls.append(request)
        return httpx.Response(200, json={})

    client = _client(tmp_path, respond)
    with pytest.raises(HostNotAllowedError):
        client.post_file(url, {"image": ("a.png", b"x", "image/png")})
    assert calls == []


def test_f19_post_file_in_replay_mode_records_nothing_and_sends_nothing(tmp_path):
    calls = []

    def respond(request):  # pragma: no cover - must not be reached
        calls.append(request)
        return httpx.Response(200, json={})

    client = _client(tmp_path, respond, mode="replay", fixture_dir=tmp_path / "fx")
    with pytest.raises(NoRecordingError):
        client.post_file(f"{COMFY}/upload/image", {"image": ("a.png", b"x", "image/png")})
    assert calls == []
