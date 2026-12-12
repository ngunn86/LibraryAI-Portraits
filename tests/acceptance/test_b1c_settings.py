"""Batch B1C regression tests, part 2: start-up checks on the two outside addresses and the
family rule's missing pairs (Gemini Neon's audit, finding 1.5, and 4.4's config side; IN-10,
SRC-01, PIP-09).

Shapes these tests fix (all in `src/portraits/config.py`, through `load_settings()`):

- `models.cloud.endpoint` is parsed (`urllib.parse.urlsplit`): scheme `https`, host exactly
  `openrouter.ai`, no user name or password. Anything else raises `ConfigError` naming
  `models.cloud.endpoint`; it's checked whether or not the cloud is switched on, and from the
  local settings file as from overrides.
- `library.api_base` (from the committed value, the local settings file, `LIBRARY_API_URL` in
  the secrets file or overrides) is parsed the same way: scheme `https`, a non-empty host, no user
  name or password. Else `ConfigError` naming `library.api_base` (or, when the value came from
  the secrets file, `LIBRARY_API_URL`). No error message ever holds a password from a URL.
- The family rule (PIP-09) gains, while `models.cloud.enabled` and
  `restore.edit_fallback.enabled` are both on: `models.steps.draft_check.cloud_model` must be of
  another family than `restore.edit_fallback.model`, whatever the step's route (the cloud model
  is the fallback of a local check, and the check itself when routed to the cloud). The message
  names both models. Other steps' cloud models are not paired with the edit model (they don't
  check drafts).
- While the cloud is on and `draft_check` runs locally, a `models.local.model` of the cloud image
  model's family is allowed only when the alternate rescues it (is of another family); otherwise
  `ConfigError` naming the image model. (With today's pairs the alternate is already checked
  against the image model, so those two tests guard the behaviour through the fix.)

Model ids invented here (`b1c/qwen-check`, `gemini-local-b1c`) are given a family and, for a
cloud model, a price, by overriding `models.families` and `models.cloud.prices` whole.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from portraits.config import SETTINGS, ConfigError, load_settings


def _write(path: Path, text: str, mode: int = 0o640) -> Path:
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def _cloud_key(tmp_path: Path, monkeypatch, extra: str = "") -> Path:
    """A secrets file holding a fake OpenRouter key, pointed at by PORTRAITS_ENV_FILE."""
    fake = "-".join(["b1c", "test", "openrouter", "key"])
    env = _write(tmp_path / "env", f"OPENROUTER_API_KEY={fake}\n{extra}")
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env))
    return env


def _password() -> str:
    return "".join(["b1c", "Pw", "9x7r"])


QWEN_CLOUD = "b1c/qwen-check"
GEMINI_LOCAL = "gemini-local-b1c"


def _with_models() -> dict:
    """Overrides adding a qwen-family cloud model (with a price) and a gemini-family local one."""
    families = dict(SETTINGS.value("models.families"))
    families[QWEN_CLOUD] = "qwen"
    families[GEMINI_LOCAL] = "gemini"
    prices = {k: dict(v) for k, v in SETTINGS.value("models.cloud.prices").items()}
    prices[QWEN_CLOUD] = {"max_usd_per_call": 0.05}
    return {"models.families": families, "models.cloud.prices": prices}


# --- 1.5 part 1: models.cloud.endpoint -----------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        "https://example.com/v1",  # another host
        "https://",  # no host
        "https://openrouter.ai.example.com/api/v1",  # a look-alike host
        "https://api.openrouter.ai.evil.example/api/v1",
        "http://openrouter.ai/api/v1",  # not https
    ],
)
def test_b1c_cloud_endpoint_must_be_https_on_openrouter_ai(bad):
    """Neon 1.5 (part 1): `models.cloud.endpoint` must be https with host `openrouter.ai`."""
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"models.cloud.endpoint": bad})
    assert "models.cloud.endpoint" in str(caught.value)


def test_b1c_cloud_endpoint_with_credentials_is_refused_without_showing_them():
    """Neon 1.5 (part 1): credentials in `models.cloud.endpoint` are refused and never echoed."""
    url = f"https://portraits:{_password()}@openrouter.ai/api/v1"
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"models.cloud.endpoint": url})
    assert "models.cloud.endpoint" in str(caught.value)
    assert _password() not in str(caught.value)


def test_b1c_cloud_endpoint_from_the_local_settings_file_is_host_checked(tmp_path):
    """Neon 1.5 (part 1): the local settings file may set the endpoint, only to openrouter.ai."""
    local = tmp_path / "local.toml"
    local.write_text('[models.cloud]\nendpoint = "https://example.com/v1"\n', encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load_settings(local_file=local)
    assert "models.cloud.endpoint" in str(caught.value)

    local.write_text(
        '[models.cloud]\nendpoint = "https://openrouter.ai/api/v1/"\n', encoding="utf-8"
    )
    s = load_settings(local_file=local)
    assert s.value("models.cloud.endpoint") == "https://openrouter.ai/api/v1/"


def test_b1c_the_committed_cloud_endpoint_loads():
    """Neon 1.5 (part 1): the default endpoint still passes."""
    assert load_settings().value("models.cloud.endpoint") == "https://openrouter.ai/api/v1"


# --- 1.5 part 1: library.api_base ----------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        "https://",  # no host
        "https:///api",  # no host, a path
        "http://library.example.org",  # not https
    ],
)
def test_b1c_library_api_base_must_be_https_with_a_host(bad):
    """Neon 1.5 (part 1): `library.api_base` needs scheme https and a host."""
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"library.api_base": bad})
    assert "library.api_base" in str(caught.value)


def test_b1c_library_api_base_with_credentials_is_refused_without_showing_them():
    """Neon 1.5 (part 1): `https://user:pass@host` is refused and the password never shown."""
    url = f"https://portraits:{_password()}@library.example.org/api"
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"library.api_base": url})
    assert "library.api_base" in str(caught.value)
    assert _password() not in str(caught.value)


def test_b1c_library_api_url_with_credentials_from_the_secrets_file_is_refused(
    tmp_path, monkeypatch
):
    """Neon 1.5 (part 1): the same check holds for `LIBRARY_API_URL` from the secrets file."""
    env = _write(
        tmp_path / "env",
        f"LIBRARY_API_URL=https://portraits:{_password()}@library.example.org/api\n",
    )
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env))
    with pytest.raises(ConfigError) as caught:
        load_settings()
    message = str(caught.value)
    assert "library.api_base" in message or "LIBRARY_API_URL" in message
    assert _password() not in message


def test_b1c_a_plain_library_api_base_loads():
    """Neon 1.5 (part 1): an ordinary https address with a path still passes."""
    s = load_settings(overrides={"library.api_base": "https://library.example.org/api"})
    assert s.value("library.api_base") == "https://library.example.org/api"


# --- 1.5 part 2 / 4.4: draft_check.cloud_model against the edit model ----------------------


@pytest.mark.parametrize("route", ["local", "cloud"])
def test_b1c_family_rule_draft_check_cloud_model_of_the_edit_models_family_is_refused(
    tmp_path, monkeypatch, route
):
    """Neon 1.5 (part 2) and 4.4 (config side): with the cloud and the edit fallback both on,
    a draft-check cloud model of the edit model's family is refused at start-up, naming both."""
    _cloud_key(tmp_path, monkeypatch)
    edit_model = SETTINGS.value("restore.edit_fallback.model")
    overrides = {
        **_with_models(),
        "models.cloud.enabled": True,
        "restore.edit_fallback.enabled": True,
        "models.steps.draft_check.route": route,
        "models.steps.draft_check.cloud_model": QWEN_CLOUD,
    }
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides=overrides)
    message = str(caught.value)
    assert QWEN_CLOUD in message
    assert edit_model in message
    assert "draft_check" in message


def test_b1c_family_rule_draft_check_cloud_model_pairing_needs_both_switches(
    tmp_path, monkeypatch
):
    """Neon 1.5 (part 2): the pair applies only while the cloud and the edit fallback are on."""
    _cloud_key(tmp_path, monkeypatch)
    base = {**_with_models(), "models.steps.draft_check.cloud_model": QWEN_CLOUD}
    s = load_settings(
        overrides={**base, "models.cloud.enabled": True, "restore.edit_fallback.enabled": False}
    )
    assert s.value("models.steps.draft_check.cloud_model") == QWEN_CLOUD
    s = load_settings(
        overrides={**base, "models.cloud.enabled": False, "restore.edit_fallback.enabled": True}
    )
    assert s.value("models.steps.draft_check.cloud_model") == QWEN_CLOUD


def test_b1c_family_rule_other_steps_cloud_models_are_not_paired_with_the_edit_model(
    tmp_path, monkeypatch
):
    """Neon 1.5 (part 2): only the draft check checks drafts; the pre-check's cloud model may be
    of the edit model's family."""
    _cloud_key(tmp_path, monkeypatch)
    s = load_settings(
        overrides={
            **_with_models(),
            "models.cloud.enabled": True,
            "restore.edit_fallback.enabled": True,
            "models.steps.precheck.cloud_model": QWEN_CLOUD,
        }
    )
    assert s.value("models.steps.precheck.cloud_model") == QWEN_CLOUD


# --- 1.5 part 2: models.local.model against the cloud image model --------------------------


def test_b1c_family_rule_local_model_of_the_image_models_family_is_fine_when_the_alternate_rescues(
    tmp_path, monkeypatch
):
    """Neon 1.5 (part 2): a local check model of the cloud image model's family loads when the
    alternate (Gemma) is of another family."""
    _cloud_key(tmp_path, monkeypatch)
    s = load_settings(
        overrides={
            **_with_models(),
            "models.cloud.enabled": True,
            "models.local.model": GEMINI_LOCAL,
        }
    )
    assert s.value("models.local.model") == GEMINI_LOCAL


def test_b1c_family_rule_local_model_of_the_image_models_family_without_rescue_is_refused(
    tmp_path, monkeypatch
):
    """Neon 1.5 (part 2): when the alternate is of the image model's family too, nothing can
    check a cloud-made draft: refused, naming the image model."""
    _cloud_key(tmp_path, monkeypatch)
    image_model = SETTINGS.value("models.cloud.image_model")
    with pytest.raises(ConfigError) as caught:
        load_settings(
            overrides={
                **_with_models(),
                "models.cloud.enabled": True,
                "models.local.model": GEMINI_LOCAL,
                "models.steps.draft_check.alternate": GEMINI_LOCAL,
            }
        )
    assert image_model in str(caught.value)
