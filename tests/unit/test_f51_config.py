"""F-51 builder's unit tests: edge cases of config.py beyond the acceptance tests."""

from __future__ import annotations

import pytest

from portraits.config import SETTINGS, ConfigError, load_settings, read_env


def test_f51_unit_a_malformed_secrets_line_names_the_line_not_its_text(tmp_path):
    file = tmp_path / "env"
    file.write_text("GITHUB_TOKEN\n", encoding="utf-8")
    file.chmod(0o600)
    with pytest.raises(ConfigError) as caught:
        read_env(file)
    assert "line 1" in str(caught.value)
    assert "GITHUB_TOKEN" not in str(caught.value)


def test_f51_unit_unknown_variables_in_the_secrets_file_are_ignored(tmp_path):
    file = tmp_path / "env"
    file.write_text("OTHER=1\n; a comment\nUSER_AGENT_CONTACT='a@example.org'\n", "utf-8")
    file.chmod(0o640)
    env = read_env(file)
    assert env.get("OTHER") is None
    assert env.get("USER_AGENT_CONTACT") == "a@example.org"


def test_f51_unit_a_model_without_a_family_is_refused_naming_it():
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"models.steps.draft_check.alternate": "some-new-model"})
    assert "some-new-model" in str(caught.value)


def test_f51_unit_an_unknown_path_key_in_the_local_file_is_refused(tmp_path):
    local = tmp_path / "local.toml"
    local.write_text('[paths]\nno_such_path = "/x"\n', encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load_settings(local_file=local)
    assert "paths.no_such_path" in str(caught.value)


def test_f51_unit_a_whole_open_block_can_be_overridden():
    families = dict(SETTINGS.value("models.families"))
    families["some-new-model"] = "mistral"
    s = load_settings(
        overrides={
            "models.families": families,
            "models.steps.draft_check.alternate": "some-new-model",
        }
    )
    assert s.value("models.families")["some-new-model"] == "mistral"


def test_f51_unit_settings_attributes_cannot_be_set():
    with pytest.raises(TypeError):
        SETTINGS.anything = 1  # type: ignore[attr-defined]


def test_f51_unit_the_local_file_may_switch_the_edit_fallback_off_but_not_set_a_budget(tmp_path):
    local = tmp_path / "local.toml"
    local.write_text("[restore.edit_fallback]\nenabled = false\n", encoding="utf-8")
    s = load_settings(local_file=local)
    assert s.value("restore.edit_fallback.enabled") is False
    assert SETTINGS.value("restore.edit_fallback.enabled") is True
    local.write_text("[worker_card]\nmax_minutes_per_night = 300\n", encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load_settings(local_file=local)
    assert "worker_card.max_minutes_per_night" in str(caught.value)


def test_f51_unit_the_loopback_error_shows_only_scheme_host_and_port():
    url = "http://user:" + "pw" + "@10.0.0.5:8080/v1?x=1"
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"models.local.endpoint": url})
    message = str(caught.value)
    assert "http://10.0.0.5:8080" in message
    assert "user" not in message and "/v1" not in message
