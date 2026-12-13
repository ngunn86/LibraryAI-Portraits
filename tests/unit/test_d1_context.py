"""D1's own unit tests: edges of `open_ctx`'s read-only settings fallback (Neon 5.1)."""

from __future__ import annotations

import pytest

from portraits.config import ConfigError
from portraits.context import open_ctx


def _install(tmp_path, monkeypatch, *, cloud: bool, mode: int):
    key = "-".join(["d1", "unit", "cloud", "key", "q7"])
    env_file = tmp_path / "secrets.env"
    env_file.write_text(f"USER_AGENT_CONTACT=d1@example.org\nOPENROUTER_API_KEY={key}\n",
                        encoding="utf-8")
    env_file.chmod(mode)
    local = tmp_path / "local.toml"
    local.write_text(f"models.cloud.enabled = {'true' if cloud else 'false'}\n",
                     encoding="utf-8")
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(local))
    return key


def test_d1_cloud_on_and_an_unreadable_secrets_file_names_the_file_not_the_key(
        tmp_path, monkeypatch):
    """With the cloud on, a secrets file open to others (644) is the reported problem, not
    'OPENROUTER_API_KEY is missing' from the empty-secrets fallback."""
    key = _install(tmp_path, monkeypatch, cloud=True, mode=0o644)
    with pytest.raises(ConfigError) as caught:
        open_ctx(read_only=True)
    message = str(caught.value)
    assert "mode 644" in message and "secrets.env" in message
    assert "OPENROUTER_API_KEY" not in message
    assert key not in message


def test_d1_cloud_off_and_an_unreadable_secrets_file_still_opens_read_only(
        tmp_path, monkeypatch):
    """With the cloud off, the read-only context opens with an empty Env (doctor reports it)."""
    _install(tmp_path, monkeypatch, cloud=False, mode=0o644)
    ctx = open_ctx(read_only=True)
    try:
        assert not ctx.env.has("OPENROUTER_API_KEY")
        assert ctx.settings.value("models.cloud.enabled") is False
    finally:
        ctx.close()
