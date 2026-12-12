"""Batch B1C regression tests, part 1: the secrets file (Gemini Neon's audit, finding 1.4;
IN-10, IN-11, RUN-13).

Shapes these tests fix (all in `src/portraits/config.py`, as F-51 left them):

- `read_env(path)` refuses a secrets file whose permission bits are not within `0o640`
  (`stat.S_IMODE(mode) & ~0o640` non-zero): group-writable (`0660`), executable by anyone
  (`0740`, `0750`, `0650`), setuid, setgid or sticky are all refused with `ConfigError` naming the
  file's path and never its contents, and the file is left as it was. `0640`, `0600`, `0440`
  and `0400` are read.
- `load_settings()` finds the secrets file at `$PORTRAITS_ENV_FILE` when that is set (non-empty),
  else at the setting `paths.env_file` as it stands after the local settings file (so a local
  `[paths] env_file = ...` moves it); `/etc/portraits/env` is only that setting's committed value.
- A secrets file or a local settings file that isn't valid UTF-8 raises `ConfigError` naming the
  file, never a bare `UnicodeDecodeError`, and the message holds no value from the file.

The conftest points `PORTRAITS_ENV_FILE` at a missing file in each test's folder; tests that need
`paths.env_file` to be used remove that variable with `monkeypatch.delenv`.
"""

from __future__ import annotations

import stat
from pathlib import Path

import pytest

from portraits.config import ConfigError, load_settings, read_env


def _fake(name: str) -> str:
    """A fake secret value, built at run time."""
    return "-".join(["b1c", "fake", name.lower().replace("_", ""), "value", "4k8w"])


def _write(path: Path, text: str, mode: int = 0o640) -> Path:
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def _env_file(path: Path, api_url: str, mode: int = 0o640) -> Path:
    return _write(
        path,
        f"OPENROUTER_API_KEY={_fake('OPENROUTER_API_KEY')}\n"
        f"GITHUB_TOKEN={_fake('GITHUB_TOKEN')}\n"
        "USER_AGENT_CONTACT=portraits-bot@example.org\n"
        f"LIBRARY_API_URL={api_url}\n",
        mode,
    )


def _local_toml(path: Path, env_file: Path) -> Path:
    path.write_text(f'[paths]\nenv_file = "{env_file}"\n', encoding="utf-8")
    return path


def _assert_no_fake_values(text: str) -> None:
    for name in ("OPENROUTER_API_KEY", "GITHUB_TOKEN"):
        assert _fake(name) not in text


# --- 1.4 part 1: the mode must be within 0o640 ---------------------------------------------


@pytest.mark.parametrize(
    "mode",
    [0o660, 0o670, 0o650, 0o740, 0o750, 0o700, 0o2640, 0o4640, 0o1640],
    ids=lambda m: f"{m:o}",
)
def test_b1c_a_secrets_file_with_mode_bits_beyond_640_is_refused(tmp_path, mode):
    """Neon 1.4 (part 1): group-write, execute and the special bits are refused, not only
    other users' bits; the file is left unread-into and unchanged."""
    file = _env_file(tmp_path / "env", "https://library.example.org/api", mode)
    if stat.S_IMODE(file.stat().st_mode) != mode:
        pytest.skip(f"this filesystem won't hold mode {mode:o}")
    before = file.read_bytes()
    with pytest.raises(ConfigError) as caught:
        read_env(file)
    message = str(caught.value)
    assert str(file) in message
    _assert_no_fake_values(message)
    assert file.read_bytes() == before
    assert stat.S_IMODE(file.stat().st_mode) == mode


def test_b1c_a_group_writable_secrets_file_stops_start_up(tmp_path, monkeypatch):
    """Neon 1.4 (part 1): a `0660` secrets file stops `load_settings()`."""
    file = _env_file(tmp_path / "env", "https://library.example.org/api", 0o660)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(file))
    with pytest.raises(ConfigError) as caught:
        load_settings()
    assert str(file) in str(caught.value)
    _assert_no_fake_values(str(caught.value))


@pytest.mark.parametrize("mode", [0o640, 0o600, 0o440, 0o400], ids=lambda m: f"{m:o}")
def test_b1c_a_secrets_file_within_640_is_read(tmp_path, mode):
    """Neon 1.4 (part 1): modes within 0o640 still read (the fix tightens, never refuses these)."""
    env = read_env(_env_file(tmp_path / "env", "https://library.example.org/api", mode))
    assert env.get("GITHUB_TOKEN") == _fake("GITHUB_TOKEN")


# --- 1.4 part 2: paths.env_file is used ----------------------------------------------------


def test_b1c_paths_env_file_from_the_local_settings_file_is_where_secrets_are_read(
    tmp_path, monkeypatch
):
    """Neon 1.4 (part 2): with `PORTRAITS_ENV_FILE` unset, `load_settings()` reads the secrets
    file named by `paths.env_file` (set in the local settings file)."""
    monkeypatch.delenv("PORTRAITS_ENV_FILE", raising=False)
    env = _env_file(tmp_path / "moved-env", "https://library-b1c.example.org/api")
    local = _local_toml(tmp_path / "local.toml", env)
    s = load_settings(local_file=local)
    assert s.value("paths.env_file") == str(env)
    # LIBRARY_API_URL came from that file
    assert s.value("library.api_base") == "https://library-b1c.example.org/api"
    # and so did the OpenRouter key: the cloud can be switched on
    s = load_settings(overrides={"models.cloud.enabled": True}, local_file=local)
    assert s.value("models.cloud.enabled") is True


def test_b1c_paths_env_file_with_a_loose_mode_stops_start_up(tmp_path, monkeypatch):
    """Neon 1.4 (part 2): the file at `paths.env_file` gets the same mode check."""
    monkeypatch.delenv("PORTRAITS_ENV_FILE", raising=False)
    env = _env_file(tmp_path / "moved-env", "https://library-b1c.example.org/api", 0o644)
    local = _local_toml(tmp_path / "local.toml", env)
    with pytest.raises(ConfigError) as caught:
        load_settings(local_file=local)
    assert str(env) in str(caught.value)
    _assert_no_fake_values(str(caught.value))


def test_b1c_portraits_env_file_wins_over_paths_env_file(tmp_path, monkeypatch):
    """Neon 1.4 (part 2): `$PORTRAITS_ENV_FILE`, when set, still wins over `paths.env_file`."""
    from_var = _env_file(tmp_path / "var-env", "https://from-variable.example.org/api")
    from_setting = _env_file(tmp_path / "setting-env", "https://from-setting.example.org/api")
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(from_var))
    local = _local_toml(tmp_path / "local.toml", from_setting)
    s = load_settings(local_file=local)
    assert s.value("library.api_base") == "https://from-variable.example.org/api"


# --- 1.4 part 3: a file that isn't UTF-8 is a ConfigError ----------------------------------


def test_b1c_a_secrets_file_that_is_not_utf8_raises_config_error(tmp_path, monkeypatch):
    """Neon 1.4 (part 3): invalid UTF-8 in the secrets file is a `ConfigError` naming the file
    (from `read_env` and from `load_settings`), with no value from the file in the message."""
    file = tmp_path / "env"
    file.write_bytes(
        b"GITHUB_TOKEN=" + _fake("GITHUB_TOKEN").encode("ascii") + b"\xff\xfe\n"
        b"USER_AGENT_CONTACT=portraits-bot@example.org\n"
    )
    file.chmod(0o640)
    with pytest.raises(ConfigError) as caught:
        read_env(file)
    assert str(file) in str(caught.value)
    _assert_no_fake_values(str(caught.value))

    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(file))
    with pytest.raises(ConfigError) as caught:
        load_settings()
    assert str(file) in str(caught.value)
    _assert_no_fake_values(str(caught.value))


def test_b1c_a_local_settings_file_that_is_not_utf8_raises_config_error(tmp_path):
    """Neon 1.4 (part 3): invalid UTF-8 in the local settings file is a `ConfigError` naming it."""
    local = tmp_path / "local.toml"
    local.write_bytes(b'[models.local]\nendpoint = "http://127.0.0.1:18080/v1\xff"\n')
    with pytest.raises(ConfigError) as caught:
        load_settings(local_file=local)
    assert str(local) in str(caught.value)
