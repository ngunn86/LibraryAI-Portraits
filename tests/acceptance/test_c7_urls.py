"""Batch C7 regression tests: start-up URL checks agree with the outbound client (Gemini Neon's
round 2 audit, R2-13 part 1; SRC-01, IN-10).

Shapes these tests fix (through `portraits.config.load_settings()`, which raises `ConfigError`):

- Every endpoint setting is checked at start-up by the same rules `net/client.py` applies when it
  sends (the triage's accepted fix: one URL check in `net/client.py`, used by `config.py`):
  - a backslash or a control character anywhere in the URL is refused;
  - a user name or password (`user:pass@`, `user@`, `:pass@`) is refused, the loopback endpoints
    included, and no message ever shows the password;
  - a malformed port (out of range, or not a number) is refused;
  - an https address (`models.cloud.endpoint`, `library.api_base`) is reached only on port 443:
    any other explicit port is refused; an explicit `:443` still loads.
- `library.api_base` refuses a loopback host (`127.0.0.1`, `127.0.0.2`, `localhost`, `[::1]`),
  whether it comes from overrides or from `LIBRARY_API_URL` in the secrets file.
- Each `ConfigError` names the setting (`models.cloud.endpoint`, `models.local.endpoint`,
  `models.comfyui.endpoint`, `library.api_base`; or `LIBRARY_API_URL` when the value came from
  the secrets file), as F-51 and B1C fix.
"""

from __future__ import annotations

import pytest

from portraits.config import ConfigError, load_settings


def _password() -> str:
    return "".join(["c7", "Pw", "4q8z"])


def _refused(name: str, url: str) -> str:
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={name: url})
    message = str(caught.value)
    assert name in message, message
    return message


# --- non-443 ports on the https addresses ---------------------------------------------------


@pytest.mark.parametrize(
    ("name", "url"),
    [
        ("models.cloud.endpoint", "https://openrouter.ai:8443/api/v1"),
        ("models.cloud.endpoint", "https://openrouter.ai:80/api/v1"),
        ("library.api_base", "https://library.example.org:8443/api"),
    ],
)
def test_c7_an_https_address_on_a_port_other_than_443_is_refused(name, url):
    """Neon R2-13 part 1: the client reaches outside hosts only on 443, so start-up refuses
    `https://openrouter.ai:8443/api/v1` instead of loading it and failing at the first call."""
    _refused(name, url)


@pytest.mark.parametrize(
    ("name", "url"),
    [
        ("models.cloud.endpoint", "https://openrouter.ai:443/api/v1"),
        ("library.api_base", "https://library.example.org:443/api"),
    ],
)
def test_c7_an_explicit_port_443_still_loads(name, url):
    """Neon R2-13 part 1: the client allows an explicit `:443`, so start-up does too."""
    assert load_settings(overrides={name: url}).value(name) == url


# --- malformed ports ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "url"),
    [
        ("models.local.endpoint", "http://127.0.0.1:99999/v1"),
        ("models.comfyui.endpoint", "http://127.0.0.1:99999"),
        ("models.local.endpoint", "http://127.0.0.1:80a/v1"),
        ("models.cloud.endpoint", "https://openrouter.ai:99999/api/v1"),
        ("library.api_base", "https://library.example.org:port/api"),
    ],
)
def test_c7_a_malformed_port_is_refused_at_start_up(name, url):
    """Neon R2-13 part 1: `http://127.0.0.1:99999/v1` passed `urlsplit` (which reads the port
    only when asked) and failed later in the client."""
    _refused(name, url)


# --- backslashes and control characters -----------------------------------------------------


@pytest.mark.parametrize(
    ("name", "url"),
    [
        ("models.cloud.endpoint", "https://openrouter.ai/api\\v1"),
        ("library.api_base", "https://library.example.org/api\\v1"),
        ("models.local.endpoint", "http://127.0.0.1:8080/v1\\x"),
        ("models.comfyui.endpoint", "http://127.0.0.1:8188/\\x"),
        ("models.cloud.endpoint", "https://openrouter.ai/api/v1\t"),
        ("library.api_base", "https://library.example.org/a\x00pi"),
    ],
)
def test_c7_a_backslash_or_control_character_in_an_endpoint_is_refused(name, url):
    """Neon R2-13 part 1: the client refuses any URL with a backslash or a control character,
    so start-up refuses it too."""
    assert "\\" in url or any(ord(c) < 32 for c in url)
    _refused(name, url)


# --- credentials ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "template"),
    [
        ("models.local.endpoint", "http://portraits:{pw}@127.0.0.1:8080/v1"),
        ("models.local.endpoint", "http://:{pw}@127.0.0.1:8080/v1"),
        ("models.comfyui.endpoint", "http://portraits:{pw}@127.0.0.1:8188"),
        ("models.comfyui.endpoint", "http://{pw}@localhost:8188"),
    ],
)
def test_c7_credentials_in_a_loopback_endpoint_are_refused_without_showing_them(name, template):
    """Neon R2-13 part 1: the loopback endpoints were checked only for their host, so a user
    name or password in them loaded (the client refuses such a URL when it sends)."""
    message = _refused(name, template.format(pw=_password()))
    assert _password() not in message


# --- loopback library.api_base ----------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1:8080",
        "https://127.0.0.1/api",
        "https://127.0.0.2/api",
        "https://localhost/api",
        "https://[::1]/api",
    ],
)
def test_c7_a_loopback_library_api_base_is_refused(url):
    """Neon R2-13 part 1: `library.api_base` on loopback passed both checks, and could reach a
    local model server that shares its port."""
    _refused("library.api_base", url)


def test_c7_a_loopback_library_api_url_in_the_secrets_file_is_refused(tmp_path, monkeypatch):
    """Neon R2-13 part 1: `LIBRARY_API_URL=https://127.0.0.1:8080` in the secrets file is
    refused at start-up, the error naming the variable or the setting."""
    env = tmp_path / "env"
    env.write_text("LIBRARY_API_URL=https://127.0.0.1:8080\n", encoding="utf-8")
    env.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env))
    with pytest.raises(ConfigError) as caught:
        load_settings()
    message = str(caught.value)
    assert "library.api_base" in message or "LIBRARY_API_URL" in message


def test_c7_the_committed_endpoints_still_load():
    """Neon R2-13 part 1: the stricter checks still pass the committed settings."""
    s = load_settings()
    assert s.value("models.cloud.endpoint") == "https://openrouter.ai/api/v1"
    assert s.value("models.local.endpoint") == "http://127.0.0.1:8080/v1"
    assert s.value("models.comfyui.endpoint") == "http://127.0.0.1:8188"
