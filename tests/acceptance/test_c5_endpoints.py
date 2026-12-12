"""Batch C5, regression tests for Gemini Neon's round 2 audit, R2-13 (the model client's part):
`models/client.py`'s start-up checks of its endpoints disagree with `net/client.py` (SRC-01,
IN-10).

Neon R2-13 (1): `ModelClient` reads `models.local.endpoint` and `models.cloud.endpoint` with
`urllib.parse.urlsplit`, so it accepts what `net/client.py`'s allowlist (httpx's parser) refuses:
a backslash, a control character, credentials in the URL, a malformed port, and an OpenRouter
URL on a port other than 443. The accepted fix (triage, C5 after C7): one URL check in
`net/client.py`, used by `models/client.py`. Batch C7 adds that shared check, so these tests read
only `models/client.py`'s public entry point, `make_model_client(ctx)`.

Shapes fixed here (F-17's, unchanged): `make_model_client(ctx)` raises F-51's `ConfigError`
naming the setting (`models.local.endpoint`, or `models.cloud.endpoint` while the cloud is on),
before anything is sent. The settings reach the client through F-17's `SettingsProxy`, so
F-51's own checks (C7's part) don't stop them first. A plain loopback endpoint (`127.0.0.1`,
`localhost`, `[::1]`, any valid port) and `https://openrouter.ai/...` (no port, or 443) still
start.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "c5" / "c5_helpers.py"


def _load():
    name = "c5_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


C = _load()
h = C.h


def _ctx(tmp_path, monkeypatch, changed: dict, *, cloud: bool):
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=cloud)
    proxy = h.SettingsProxy(settings, changed)
    http = h.RecordingHttp(lambda u, b, hd: h.llama_answer(h.GOOD))
    return h.make_ctx(proxy, env, http=http), http


_BAD_LOCAL = [
    pytest.param("http://127.0.0.1:99999/v1", id="port-out-of-range"),
    pytest.param("http://127.0.0.1:80a/v1", id="port-not-a-number"),
    pytest.param("http://user:pw@127.0.0.1:8080/v1", id="credentials"),
    pytest.param("http://example.com\\@127.0.0.1:8080/v1", id="backslash"),
    pytest.param("http://127.0.0.1:8080/v\t1", id="tab"),
    pytest.param("http://127.0.0.1:8080/\x01v1", id="control-character"),
]


@pytest.mark.parametrize("endpoint", _BAD_LOCAL)
def test_c5_a_local_endpoint_net_client_would_refuse_is_refused_at_start_up(
    tmp_path, monkeypatch, endpoint
):
    """Neon R2-13 (1): `models.local.endpoint` passed `urlsplit` with a malformed port,
    credentials, a backslash or a control character; it is refused at start-up as
    `net/client.py` refuses it."""
    from portraits.config import ConfigError
    from portraits.models.client import make_model_client

    ctx, http = _ctx(tmp_path, monkeypatch, {"models.local.endpoint": endpoint}, cloud=False)
    with pytest.raises(ConfigError) as caught:
        make_model_client(ctx)
    assert "models.local.endpoint" in str(caught.value)
    assert http.calls == []


_BAD_CLOUD = [
    pytest.param("https://openrouter.ai:8443/api/v1", id="port-not-443"),
    pytest.param("https://openrouter.ai:99999/api/v1", id="port-out-of-range"),
    pytest.param("https://user:pw@openrouter.ai/api/v1", id="credentials"),
    pytest.param("https://example.com\\@openrouter.ai/api/v1", id="backslash"),
    pytest.param("https://openrouter.ai/api\x01/v1", id="control-character"),
    pytest.param("https://openrouter.ai/api/v\n1", id="newline"),
]


@pytest.mark.parametrize("endpoint", _BAD_CLOUD)
def test_c5_a_cloud_endpoint_net_client_would_refuse_is_refused_at_start_up(
    tmp_path, monkeypatch, endpoint
):
    """Neon R2-13 (1): `models.cloud.endpoint` passed `urlsplit` on port 8443, with credentials,
    a backslash or a control character; with the cloud on, it is refused at start-up as
    `net/client.py` refuses it."""
    from portraits.config import ConfigError
    from portraits.models.client import make_model_client

    ctx, http = _ctx(tmp_path, monkeypatch, {"models.cloud.endpoint": endpoint}, cloud=True)
    with pytest.raises(ConfigError) as caught:
        make_model_client(ctx)
    assert "models.cloud.endpoint" in str(caught.value)
    assert http.calls == []


@pytest.mark.parametrize(
    "changed",
    [
        {"models.local.endpoint": "http://127.0.0.1:18080/v1"},
        {"models.local.endpoint": "http://localhost:8080/v1"},
        {"models.local.endpoint": "http://[::1]:8080/v1"},
        {"models.cloud.endpoint": "https://openrouter.ai/api/v1"},
        {"models.cloud.endpoint": "https://openrouter.ai:443/api/v1"},
    ],
)
def test_c5_plain_endpoints_still_start(tmp_path, monkeypatch, changed):
    """Neon R2-13 (1), the guard: the stricter check still lets a plain loopback endpoint and
    OpenRouter on https (port 443) start."""
    from portraits.models.client import make_model_client

    ctx, _ = _ctx(tmp_path, monkeypatch, changed, cloud=True)
    make_model_client(ctx)
