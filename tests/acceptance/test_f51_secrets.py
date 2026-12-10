"""F-51 acceptance tests, part 2: the secrets file and the User-Agent (IN-11, IN-10, SRC-09).

Shapes these tests fix (all in `src/portraits/config.py`; where the card is silent, the plainest
name was picked and is fixed here):

- `read_env(path=None, environ=None) -> Env`. `environ` (default `os.environ`) is only where
  `PORTRAITS_ENV_FILE` is looked up when `path` is `None`; without it the file is
  `/etc/portraits/env`. The variables themselves come from the file alone, never from `environ`.
  The file is systemd `EnvironmentFile` form: `KEY=value` lines, blank lines and `#` comment
  lines are skipped, and a value wrapped in double quotes loses its quotes.
    - A file with any of mode `0o007` set (readable, writable or executable by other users) is
      refused with `ConfigError` naming the file's path, never its contents.
    - A missing file gives an `Env` with no variables at all.
- `Env`: the five names it reads are `GITHUB_TOKEN`, `LIBRARY_PORTRAITS_KEY`,
  `OPENROUTER_API_KEY` (the secrets), `USER_AGENT_CONTACT` and `LIBRARY_API_URL` (not secrets).
    - `env.get(name) -> str | None`, `env.has(name) -> bool`;
    - `env.require(name) -> str`, which raises `ConfigError` naming the variable when it's
      missing (how a command that needs a secret says which);
    - `repr(env)` and `str(env)` name the secrets that are present and never show a value;
    - `Env.for_tests(**values) -> Env`: an `Env` holding `USER_AGENT_CONTACT` =
      `PLACEHOLDER_CONTACT` (unless given) plus the given values, for tests (F-04's
      `make_test_ctx` uses it).
- `PLACEHOLDER_CONTACT`: a non-empty string, the tests' contact.
- `user_agent(settings, env) -> str`: `"<user_agent.name>/<portraits.__version__> (<contact>)"`,
  the contact from `env`'s `USER_AGENT_CONTACT`; without it, `ConfigError` naming
  `USER_AGENT_CONTACT` (so, outside tests, no call to a source can be made without it).
- `load_settings()` reads the secrets file through `read_env()`'s defaults (part 1).

No log line, error message, `repr` or `str` ever holds a secret's value.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from portraits import __version__
from portraits.config import (
    PLACEHOLDER_CONTACT,
    SETTINGS,
    ConfigError,
    Env,
    load_settings,
    read_env,
    user_agent,
)

SECRETS = ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY")


def _fake(name: str) -> str:
    """A fake secret value, built at run time."""
    return "-".join(["f51", "fake", name.lower().replace("_", ""), "value", "7q3z"])


def _write(path: Path, text: str, mode: int = 0o640) -> Path:
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def _full_file(tmp_path: Path, mode: int = 0o640) -> Path:
    return _write(
        tmp_path / "env",
        "# the portraits tool's secrets\n"
        "\n"
        f"GITHUB_TOKEN={_fake('GITHUB_TOKEN')}\n"
        f'LIBRARY_PORTRAITS_KEY="{_fake("LIBRARY_PORTRAITS_KEY")}"\n'
        f"OPENROUTER_API_KEY={_fake('OPENROUTER_API_KEY')}\n"
        "# a comment line\n"
        "USER_AGENT_CONTACT=portraits-bot@example.org\n"
        "LIBRARY_API_URL=https://library.example.org/api\n",
        mode,
    )


def _assert_no_fake_values(text: str) -> None:
    for name in SECRETS:
        assert _fake(name) not in text


# --- reading the file ----------------------------------------------------------------------


def test_f51_the_secrets_file_is_read(tmp_path):
    env = read_env(_full_file(tmp_path))
    for name in SECRETS:
        assert env.has(name)
        assert env.get(name) == _fake(name)
        assert env.require(name) == _fake(name)
    assert env.get("USER_AGENT_CONTACT") == "portraits-bot@example.org"
    assert env.get("LIBRARY_API_URL") == "https://library.example.org/api"


def test_f51_the_secrets_file_is_found_through_portraits_env_file(tmp_path):
    file = _full_file(tmp_path)
    env = read_env(environ={"PORTRAITS_ENV_FILE": str(file)})
    assert env.get("GITHUB_TOKEN") == _fake("GITHUB_TOKEN")


def test_f51_the_variables_come_from_the_file_not_the_process_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", _fake("GITHUB_TOKEN"))
    env = read_env(tmp_path / "missing-env", environ={"GITHUB_TOKEN": _fake("GITHUB_TOKEN")})
    assert not env.has("GITHUB_TOKEN")


def test_f51_library_api_url_overrides_library_api_base(tmp_path, monkeypatch):
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(_full_file(tmp_path)))
    assert load_settings().value("library.api_base") == "https://library.example.org/api"
    assert SETTINGS.value("library.api_base") != "https://library.example.org/api"


# --- missing secrets -----------------------------------------------------------------------


def test_f51_a_missing_secret_is_reported_by_name_only_and_no_value_leaks(
    tmp_path, monkeypatch, caplog, capsys
):
    caplog.set_level(logging.DEBUG)
    file = _write(
        tmp_path / "env",
        f"OPENROUTER_API_KEY={_fake('OPENROUTER_API_KEY')}\n"
        f"LIBRARY_PORTRAITS_KEY={_fake('LIBRARY_PORTRAITS_KEY')}\n",
    )
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(file))

    env = read_env(file)
    with pytest.raises(ConfigError) as caught:
        env.require("GITHUB_TOKEN")
    message = str(caught.value)
    assert "GITHUB_TOKEN" in message
    _assert_no_fake_values(message)

    # repr and str say which secrets are present, never their values
    for shown in (repr(env), str(env)):
        assert "OPENROUTER_API_KEY" in shown
        assert "LIBRARY_PORTRAITS_KEY" in shown
        _assert_no_fake_values(shown)

    # an Env holding every fake secret shows none of them either
    (tmp_path / "full").mkdir()
    full = read_env(_full_file(tmp_path / "full"))
    for shown in (repr(full), str(full), f"{full}", f"{full!r}"):
        for name in SECRETS:
            assert name in shown
        _assert_no_fake_values(shown)

    # start-up with the cloud on, and the settings themselves, log no value
    s = load_settings(overrides={"models.cloud.enabled": True})
    assert s.value("models.cloud.enabled") is True
    _assert_no_fake_values(repr(s) + str(s) + str(s.as_dict()))

    out = capsys.readouterr()
    _assert_no_fake_values(caplog.text + out.out + out.err)


def test_f51_a_missing_secrets_file_gives_an_env_with_no_secrets(tmp_path):
    env = read_env(tmp_path / "no-such-env")
    for name in (*SECRETS, "USER_AGENT_CONTACT", "LIBRARY_API_URL"):
        assert not env.has(name)
        assert env.get(name) is None
    for name in SECRETS:
        with pytest.raises(ConfigError) as caught:
            env.require(name)
        assert name in str(caught.value)
    assert not (tmp_path / "no-such-env").exists()


# --- the file's permissions ----------------------------------------------------------------


@pytest.mark.parametrize("mode", [0o644, 0o642, 0o641, 0o604, 0o666])
def test_f51_a_secrets_file_readable_by_other_users_is_refused(tmp_path, mode, caplog):
    caplog.set_level(logging.DEBUG)
    file = _full_file(tmp_path, mode)
    before = file.read_bytes()
    with pytest.raises(ConfigError) as caught:
        read_env(file)
    message = str(caught.value)
    assert str(file) in message
    _assert_no_fake_values(message + caplog.text)
    assert "portraits-bot@example.org" not in message
    # the file is left as it was: not rewritten, not re-moded
    assert file.read_bytes() == before
    assert file.stat().st_mode & 0o777 == mode


def test_f51_a_secrets_file_readable_by_other_users_stops_start_up(tmp_path, monkeypatch):
    file = _full_file(tmp_path, 0o644)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(file))
    with pytest.raises(ConfigError) as caught:
        load_settings()
    assert str(file) in str(caught.value)
    _assert_no_fake_values(str(caught.value))


@pytest.mark.parametrize("mode", [0o640, 0o600, 0o400])
def test_f51_a_secrets_file_closed_to_other_users_is_read(tmp_path, mode):
    env = read_env(_full_file(tmp_path, mode))
    assert env.get("GITHUB_TOKEN") == _fake("GITHUB_TOKEN")


# --- the User-Agent ------------------------------------------------------------------------


def test_f51_user_agent_contact_fills_the_user_agent(tmp_path):
    env = read_env(_full_file(tmp_path))
    ua = user_agent(SETTINGS, env)
    name = SETTINGS.value("user_agent.name")
    assert ua.startswith(f"{name}/{__version__}")
    assert "portraits-bot@example.org" in ua
    _assert_no_fake_values(ua)


def test_f51_without_user_agent_contact_tests_use_a_placeholder():
    assert PLACEHOLDER_CONTACT
    env = Env.for_tests()
    assert env.get("USER_AGENT_CONTACT") == PLACEHOLDER_CONTACT
    for name in SECRETS:
        assert not env.has(name)
    ua = user_agent(SETTINGS, env)
    assert PLACEHOLDER_CONTACT in ua
    assert ua.startswith(f"{SETTINGS.value('user_agent.name')}/{__version__}")
    # values a test gives are held beside the placeholder
    key = _fake("GITHUB_TOKEN")
    with_key = Env.for_tests(GITHUB_TOKEN=key)
    assert with_key.get("GITHUB_TOKEN") == key
    assert with_key.get("USER_AGENT_CONTACT") == PLACEHOLDER_CONTACT
    _assert_no_fake_values(repr(with_key) + str(with_key))


def test_f51_outside_tests_a_missing_user_agent_contact_refuses_the_calls(tmp_path):
    file = _write(tmp_path / "env", f"GITHUB_TOKEN={_fake('GITHUB_TOKEN')}\n")
    env = read_env(file)
    with pytest.raises(ConfigError) as caught:
        user_agent(SETTINGS, env)
    assert "USER_AGENT_CONTACT" in str(caught.value)
    _assert_no_fake_values(str(caught.value))
    with pytest.raises(ConfigError):
        user_agent(SETTINGS, read_env(tmp_path / "no-such-env"))
