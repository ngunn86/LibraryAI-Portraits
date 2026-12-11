"""B1D builder's unit tests: CLI errors are scrubbed with the secrets file `load_settings` uses."""

from __future__ import annotations

from portraits.cli.__main__ import _scrub


def _fake(name: str) -> str:
    return "-".join(["b1d", "unit", name.lower().replace("_", ""), "value", "3r6t"])


def _secrets_file(path):
    path.write_text(f"GITHUB_TOKEN={_fake('GITHUB_TOKEN')}\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def test_b1d_unit_scrub_reads_the_secrets_file_the_local_settings_name(tmp_path, monkeypatch):
    env_file = _secrets_file(tmp_path / "custom-env")
    local = tmp_path / "local.toml"
    local.write_text(f'[paths]\nenv_file = "{env_file}"\n', encoding="utf-8")
    monkeypatch.delenv("PORTRAITS_ENV_FILE", raising=False)
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(local))
    out = _scrub(f"refused: {_fake('GITHUB_TOKEN')}")
    assert _fake("GITHUB_TOKEN") not in out
    assert out.startswith("refused: ")


def test_b1d_unit_scrub_falls_back_to_the_env_variable_when_settings_are_broken(
    tmp_path, monkeypatch
):
    env_file = _secrets_file(tmp_path / "env")
    local = tmp_path / "local.toml"
    local.write_text("[paths\nnot toml", encoding="utf-8")
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(local))
    assert _fake("GITHUB_TOKEN") not in _scrub(f"refused: {_fake('GITHUB_TOKEN')}")
