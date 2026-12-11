"""F-51 acceptance tests, part 1: the committed settings, the local settings file, the checks
at start-up, the recipe hash and the paths (IN-10, STY-05, PIP-09's family rule at start-up).

Shapes these tests fix (all in `src/portraits/config.py`; where the card is silent, the plainest
name was picked and is fixed here):

- `RECIPE_VERSION = "0.5.0"`.
- `ConfigError(Exception)`: every refusal below raises it; its message names the setting (its
  dotted name), the variable or the file at fault, and never a secret's value.
- `Settings`: one frozen object, the type of both `SETTINGS` (the committed values) and what
  `load_settings()` returns.
    - `settings.value(name: str)` returns the value at a dotted name (`"models.cloud.enabled"`,
      `"recipe.gamma"`, `"preview_px"`); a block's name (`"models.steps"`) returns a read-only
      mapping. An unknown name raises `KeyError`. Keys that hold dots themselves (model ids in
      `models.cloud.prices`, `models.families`) are reached by indexing the block's mapping.
    - `settings.recipe` is the recipe block, a read-only mapping: the prototype's `SETTINGS`
      under their own names, plus `box_landmarks` (the prototype's `BOX_LANDMARKS`, a nested
      mapping with `eye_dx`, `eye_y`, `nose_y`, `mouth_dx`, `mouth_y`).
    - `settings.as_dict()` returns a plain nested `dict` copy; changing it changes nothing.
    - Assigning into any block raises `TypeError`. Sequences may come back as tuples or lists.
- `load_settings(overrides=None, local_file=None) -> Settings`, in this order:
    1. the committed `SETTINGS`;
    2. the local settings file: `local_file`, else `$PORTRAITS_LOCAL_SETTINGS`, else
       `/etc/portraits/local.toml`; TOML tables map onto dotted names (`[models.cloud]`
       `enabled = true` is `models.cloud.enabled`); a missing file changes nothing. Only these
       keys may be set there: anything under `paths.`, `restore.upscaler.file`,
       `restore.upscaler.sha256`, `restore.matte.file`, `restore.matte.sha256`,
       `restore.providers`, `models.local.endpoint`, `models.comfyui.endpoint`,
       `models.cloud.endpoint`, `models.cloud.enabled` and `library.api_base`. Any other key
       (a recipe value, a budget, …) raises `ConfigError` naming the key;
    3. `LIBRARY_API_URL` from the secrets file (read with `read_env()`'s defaults, see part 2)
       replaces `library.api_base`;
    4. `overrides`: a flat dict of dotted name → value (any key; an unknown name raises
       `ConfigError` naming it);
    5. the checks: every value's type and presence (`None` where a value is required is
       missing); `sources.allowed_hosts` holds only SRC-01's hosts; every model endpoint
       (`models.local.endpoint`, `models.comfyui.endpoint`) is on loopback; each
       `models.steps.<step>.route` is `local` or `cloud`; the recipe block's `recipe_hash` equals
       `RECIPE_HASHES[RECIPE_VERSION]` (else `ConfigError` naming `RECIPE_VERSION`); the family
       rule (below); and with `models.cloud.enabled` on, `OPENROUTER_API_KEY` must be in the
       secrets file (else `ConfigError` naming the variable).
- `recipe_hash(recipe: Mapping) -> str`: lower-case hex SHA-256 of
  `json.dumps(recipe, sort_keys=True, separators=(",", ":"), ensure_ascii=False)` encoded as
  UTF-8, the recipe block as plain dicts. `RECIPE_HASHES`: dict of version → hash.
- `paths(settings, environ=None) -> Paths` (`environ` defaults to `os.environ`), with `db`,
  `archive_root` and `work_dir` as `pathlib.Path`; `PORTRAITS_DB`, `PORTRAITS_ARCHIVE` and
  `PORTRAITS_WORK` in `environ` win over `paths.db`, `paths.archive_root` and `paths.work_dir`.
- `user_agent(settings, env) -> str`: see part 2.

The settings' names (values given where the card or the spec fixes them):
- `recipe.*` (above);
- `user_agent.name` (non-empty);
- `paths.db` `/fast/db/portraits/portraits.db`, `paths.archive_root` `/archive/portraits`,
  `paths.work_dir` `/scratch/portraits-work`, `paths.models_dir` `/fast/models/portraits`,
  `paths.env_file` `/etc/portraits/env`, `paths.busy_dir` `/run/workstation/busy.d`,
  `paths.call_marker` `/run/workstation/call-on`, `paths.yunet_file`;
- `sources.allowed_hosts`: exactly SRC-01's nine source hosts and `api.github.com` (the
  library's host, `openrouter.ai` and loopback are added by the client from the other settings);
  `sources.pacing.<name>` for `wikimedia`, `loc`, `loc_media` and `wellcome`, each with
  `min_interval_s` (number ≥ 0) and `max_in_flight` (int ≥ 1): `loc` 3 s, `wikimedia` and
  `wellcome` one at a time; `sources.library_pipeline.owner` and `.repo` (`library-pipeline`);
- `library.api_base` (an `https://` address), `library.poll_page_size` (int > 0);
- `models.local.endpoint` (`http://127.0.0.1:<port>/v1`), `models.local.model` (Qwen3.8-27B),
  `models.comfyui.endpoint` (loopback), `models.retries` (int ≥ 0);
  `models.steps.<step>.route` for `precheck`, `same_photo`, `draft_check`, `note_kind` and
  `enhance`, all `local`; `models.steps.<step>.cloud_model` for the four check steps;
  `models.steps.draft_check.alternate` (Gemma 4 31B); `models.cloud.enabled` (`False`),
  `models.cloud.endpoint`, `models.cloud.image_model` (`google/gemini-3-pro-image`),
  `models.cloud.prices` (model id → mapping with `max_usd_per_call`, a number > 0, for every
  cloud model named); `models.families` (model id → family, for every model id named in the
  settings; families are model lines: `qwen` for Qwen3.8-27B and Qwen-Image-Edit, `gemma`,
  `gemini`, `claude`; an id missing from it raises `ConfigError`);
- `restore.upscaler.file` and `restore.matte.file` (`.onnx` files under
  `/fast/models/portraits/`), `.sha256` on each (`None` or 64 hex characters);
  `restore.upscaler.scale`, `.tile_px`, `.tile_overlap_px`, `.upscale_input_max_px`;
  `restore.matte.matte_input_px`, `.mean` and `.std` (3 numbers each), `.output_is_logits`
  (bool); `restore.providers` (includes `CPUExecutionProvider`);
  `restore.cleanup.scratch_max_width_px` and `.scratch_min_length_px`;
  `restore.edit_fallback.enabled` (`True`), `.model` (Qwen-Image-Edit-2511),
  `.damage_threshold` (number), `.time_limit_s` (number > 0);
- `budgets.first_pass` 100, `budgets.night` 10, `budgets.month` 30, `budgets.teacher_run` 2,
  `budgets.trial` 27, `budgets.trial_examples` 3, `budgets.side_by_side` 10 (dollars);
  `worker_card.max_minutes_per_night` 240, `worker_card.max_wait_minutes` (int > 0);
- `schedule.hour` (0–23), `schedule.research_full_teachers` (`True`),
  `schedule.search_interval_days` (int > 0), `delivery.after_nightly` (`True`);
- top-level limits: `check_page_rgb` [28, 30, 38], `preview_px` 1600, `max_working_px` 2000,
  `max_model_image_px` 1600, `max_decode_megapixels` (number > 0), `min_spread_years` 10,
  `max_candidates_per_teacher` 24, `allowed_media` (non-empty sequence of strings).

The family rule (PIP-09): while the edit fallback is enabled, `models.steps.draft_check.alternate`
must be of another family than `restore.edit_fallback.model`, and while the cloud is enabled,
of another family than `models.cloud.image_model`; while the cloud is enabled, each
`models.steps.<step>.cloud_model` must also be of another family than `models.cloud.image_model`.
Otherwise `ConfigError` names both model ids. Real-ESRGAN and BiRefNet have no family.
"""

from __future__ import annotations

import hashlib
import importlib.util
import ipaddress
import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from portraits import __version__
from portraits.config import (
    RECIPE_HASHES,
    RECIPE_VERSION,
    SETTINGS,
    ConfigError,
    load_settings,
    paths,
    recipe_hash,
)

REPO = Path(__file__).resolve().parents[2]

SOURCE_HOSTS = {
    "www.wikidata.org",
    "commons.wikimedia.org",
    "upload.wikimedia.org",
    "thumb.wikimedia.org",
    "www.loc.gov",
    "loc.gov",
    "tile.loc.gov",
    "id.loc.gov",
    "api.wellcomecollection.org",
    "iiif.wellcomecollection.org",
    "api.github.com",
}

STEPS = ["precheck", "same_photo", "draft_check", "note_kind", "enhance"]
CHECK_STEPS = ["precheck", "same_photo", "draft_check", "note_kind"]


# --- helpers -------------------------------------------------------------------------------


def _plain(value):
    """A read-only block or sequence as plain dicts and lists, for comparing."""
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _prototype():
    """`prototype/recipe.py`, read in place (never copied or changed)."""
    name = "f51_prototype_recipe"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "prototype" / "recipe.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _prototype_block() -> dict:
    proto = _prototype()
    block = dict(proto.SETTINGS)
    block["box_landmarks"] = dict(proto.BOX_LANDMARKS)
    return block


def _expected_hash(block: Mapping) -> str:
    text = json.dumps(_plain(block), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_loopback_url(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _write(path: Path, text: str, mode: int = 0o640) -> Path:
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def _openrouter_env(tmp_path: Path, monkeypatch) -> str:
    """A secrets file holding a fake OpenRouter key, pointed at by PORTRAITS_ENV_FILE."""
    fake = "-".join(["f51", "test", "openrouter", "key"])
    env = _write(tmp_path / "env", f"OPENROUTER_API_KEY={fake}\n")
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env))
    return fake


# --- the recipe block ----------------------------------------------------------------------


def test_f51_recipe_settings_equal_recipe_0_5_0_values_in_the_prototype():
    proto = _prototype()
    assert RECIPE_VERSION == "0.5.0"
    assert proto.RECIPE_VERSION == RECIPE_VERSION
    assert _plain(SETTINGS.recipe) == _prototype_block()
    # named in the card: the 0.5.0 drift inset and the box landmarks
    assert SETTINGS.value("recipe.drift_box_inset") == pytest.approx(0.15)
    assert _plain(SETTINGS.value("recipe.box_landmarks")) == dict(proto.BOX_LANDMARKS)
    assert SETTINGS.value("recipe.box_landmarks.eye_y") == pytest.approx(0.39)
    assert _plain(load_settings().recipe) == _prototype_block()


def test_f51_settings_are_frozen():
    before = SETTINGS.as_dict()
    with pytest.raises(TypeError):
        SETTINGS.recipe["gamma"] = 2.5  # type: ignore[index]
    with pytest.raises(TypeError):
        SETTINGS.value("models.steps")["precheck"] = {"route": "cloud"}  # type: ignore[index]
    with pytest.raises(TypeError):
        SETTINGS.value("models.cloud")["enabled"] = True  # type: ignore[index]
    copy = SETTINGS.as_dict()
    copy["recipe"]["gamma"] = 2.5
    copy["models"]["cloud"]["enabled"] = True
    assert SETTINGS.as_dict() == before
    assert SETTINGS.value("recipe.gamma") == pytest.approx(1.8)
    assert SETTINGS.value("models.cloud.enabled") is False


def test_f51_unknown_setting_name_raises_key_error():
    with pytest.raises(KeyError):
        SETTINGS.value("recipe.no_such_value")
    with pytest.raises(KeyError):
        SETTINGS.value("no_such_block.value")


# --- the other settings --------------------------------------------------------------------


def test_f51_the_other_settings_hold():
    s = load_settings()
    v = s.value

    # models: the local endpoint on loopback, the check model, its cloud fallbacks, the alternate
    assert _is_loopback_url(v("models.local.endpoint"))
    assert v("models.local.endpoint").rstrip("/").endswith("/v1")
    assert "qwen" in v("models.local.model").lower()
    alternate = v("models.steps.draft_check.alternate")
    assert "gemma" in alternate.lower() and "31" in alternate
    for step in STEPS:
        assert v(f"models.steps.{step}.route") == "local"
    assert _is_loopback_url(v("models.comfyui.endpoint"))
    assert isinstance(v("models.retries"), int) and v("models.retries") >= 0
    assert v("models.cloud.enabled") is False
    assert v("models.cloud.image_model") == "google/gemini-3-pro-image"
    prices = v("models.cloud.prices")
    cloud_models = [v(f"models.steps.{step}.cloud_model") for step in CHECK_STEPS]
    cloud_models.append(v("models.cloud.image_model"))
    for model in cloud_models:
        assert isinstance(model, str) and model
        assert prices[model]["max_usd_per_call"] > 0
    families = v("models.families")
    for model in [
        v("models.local.model"),
        alternate,
        v("restore.edit_fallback.model"),
        *cloud_models,
    ]:
        assert families[model]

    # restore
    for name in ("restore.upscaler", "restore.matte"):
        file = v(f"{name}.file")
        assert file.startswith("/fast/models/portraits/") and file.endswith(".onnx")
        sha = v(f"{name}.sha256")
        assert sha is None or re.fullmatch(r"[0-9a-f]{64}", sha)
    assert isinstance(v("restore.upscaler.scale"), int) and v("restore.upscaler.scale") > 1
    assert 0 <= v("restore.upscaler.tile_overlap_px") < v("restore.upscaler.tile_px")
    assert isinstance(v("restore.upscaler.upscale_input_max_px"), int)
    assert v("restore.upscaler.upscale_input_max_px") > 0
    assert (
        isinstance(v("restore.matte.matte_input_px"), int) and v("restore.matte.matte_input_px") > 0
    )
    assert len(v("restore.matte.mean")) == 3 and len(v("restore.matte.std")) == 3
    assert isinstance(v("restore.matte.output_is_logits"), bool)
    assert "CPUExecutionProvider" in list(v("restore.providers"))
    assert v("restore.cleanup.scratch_max_width_px") > 0
    assert v("restore.cleanup.scratch_min_length_px") > 0
    assert v("restore.edit_fallback.enabled") is True
    assert "qwen-image-edit" in v("restore.edit_fallback.model").lower()
    assert isinstance(v("restore.edit_fallback.damage_threshold"), (int, float))
    assert v("restore.edit_fallback.time_limit_s") > 0

    # budgets and the worker card's time
    assert v("budgets.first_pass") == 100
    assert v("budgets.night") == 10
    assert v("budgets.month") == 30
    assert v("budgets.teacher_run") == 2
    assert v("budgets.trial") == 27
    assert v("budgets.trial_examples") == 3
    assert v("budgets.side_by_side") == 10
    assert v("worker_card.max_minutes_per_night") == 240
    assert (
        isinstance(v("worker_card.max_wait_minutes"), int) and v("worker_card.max_wait_minutes") > 0
    )

    # the schedule
    assert isinstance(v("schedule.hour"), int) and 0 <= v("schedule.hour") <= 23
    assert v("schedule.research_full_teachers") is True
    assert v("schedule.search_interval_days") > 0
    assert v("delivery.after_nightly") is True

    # the sources, their pacing and the allowed hosts
    assert set(v("sources.allowed_hosts")) == SOURCE_HOSTS
    pacing = v("sources.pacing")
    for name in ("wikimedia", "loc", "loc_media", "wellcome"):
        assert pacing[name]["min_interval_s"] >= 0
        assert pacing[name]["max_in_flight"] >= 1
    assert pacing["loc"]["min_interval_s"] == pytest.approx(3.0)
    assert pacing["wikimedia"]["max_in_flight"] == 1
    assert pacing["wellcome"]["max_in_flight"] == 1

    # the library's API address and the library-pipeline repo
    assert v("library.api_base").startswith("https://")
    assert v("library.poll_page_size") > 0
    assert v("sources.library_pipeline.repo") == "library-pipeline"
    assert v("sources.library_pipeline.owner")

    # the install's other paths
    assert v("paths.models_dir") == "/fast/models/portraits"
    assert v("paths.env_file") == "/etc/portraits/env"
    assert v("paths.busy_dir") == "/run/workstation/busy.d"
    assert v("paths.call_marker") == "/run/workstation/call-on"
    assert v("paths.yunet_file")
    assert v("user_agent.name")

    # limits
    assert list(v("check_page_rgb")) == [28, 30, 38]
    assert v("max_model_image_px") == 1600
    assert v("preview_px") == 1600
    assert v("max_working_px") == 2000
    assert v("max_decode_megapixels") > 0
    assert v("min_spread_years") == 10
    assert v("max_candidates_per_teacher") == 24
    media = list(v("allowed_media"))
    assert media and all(isinstance(m, str) for m in media)


def test_f51_settings_hold_no_secret_names_or_keys():
    text = json.dumps(SETTINGS.as_dict(), default=str)
    for name in ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY"):
        assert name not in text
    assert __version__  # the User-Agent's version comes from the package


# --- invalid settings ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "bad"),
    [
        ("preview_px", "big"),  # wrong type
        ("models.cloud.enabled", "yes"),  # wrong type
        ("budgets.night", "ten dollars"),  # wrong type
        ("library.api_base", None),  # missing value
        ("worker_card.max_minutes_per_night", None),  # missing value
        ("models.steps.precheck.route", "remote"),  # not local or cloud
        ("models.local.endpoint", "http://10.0.0.5:8080/v1"),  # not on loopback
        ("models.local.endpoint", "http://example.com:8080/v1"),  # not on loopback
        ("models.comfyui.endpoint", "http://192.168.1.20:8188"),  # not on loopback
    ],
)
def test_f51_an_invalid_setting_raises_config_error_naming_it(name, bad):
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={name: bad})
    assert name in str(caught.value)


def test_f51_an_unknown_source_host_raises_config_error_naming_it():
    hosts = [*SETTINGS.value("sources.allowed_hosts"), "example.com"]
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"sources.allowed_hosts": hosts})
    assert "sources.allowed_hosts" in str(caught.value)
    assert "example.com" in str(caught.value)


def test_f51_an_unknown_override_raises_config_error_naming_it():
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"models.no_such_setting": 1})
    assert "models.no_such_setting" in str(caught.value)


def test_f51_a_valid_override_is_applied_and_checked():
    s = load_settings(overrides={"preview_px": 1200, "models.steps.precheck.route": "local"})
    assert s.value("preview_px") == 1200
    assert SETTINGS.value("preview_px") == 1600


# --- the recipe hash -----------------------------------------------------------------------


def test_f51_changing_a_recipe_value_without_a_new_recipe_version_fails():
    # the committed recipe block hashes to the stored hash of its version (STY-05)
    assert recipe_hash(SETTINGS.recipe) == RECIPE_HASHES[RECIPE_VERSION]
    # and that hash is the canonical-JSON SHA-256 of recipe 0.5.0's values in the prototype
    assert RECIPE_HASHES["0.5.0"] == _expected_hash(_prototype_block())
    assert re.fullmatch(r"[0-9a-f]{64}", RECIPE_HASHES["0.5.0"])

    # any change to a value gives another hash, so the stored one no longer matches
    for key, new in [("gamma", 1.9), ("drift_box_inset", 0.2), ("bw_edge", "white")]:
        block = _prototype_block()
        block[key] = new
        assert recipe_hash(block) != RECIPE_HASHES[RECIPE_VERSION]
    block = _prototype_block()
    block["box_landmarks"]["eye_y"] = 0.40
    assert recipe_hash(block) != RECIPE_HASHES[RECIPE_VERSION]
    # the order of keys doesn't matter
    reordered = dict(reversed(list(_prototype_block().items())))
    assert recipe_hash(reordered) == RECIPE_HASHES[RECIPE_VERSION]

    # start-up refuses a changed recipe under the same version, naming RECIPE_VERSION
    for name, new in [("recipe.gamma", 1.9), ("recipe.box_landmarks.eye_y", 0.40)]:
        with pytest.raises(ConfigError) as caught:
            load_settings(overrides={name: new})
        assert "RECIPE_VERSION" in str(caught.value)


# --- the family rule (PIP-09) --------------------------------------------------------------


def test_f51_family_rule_alternate_of_the_edit_fallbacks_family_is_refused_naming_both():
    qwen = SETTINGS.value("models.local.model")
    edit_model = SETTINGS.value("restore.edit_fallback.model")
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"models.steps.draft_check.alternate": qwen})
    message = str(caught.value)
    assert qwen in message
    assert edit_model in message


def test_f51_family_rule_applies_only_while_a_generative_edit_model_is_in_use():
    qwen = SETTINGS.value("models.local.model")
    s = load_settings(
        overrides={
            "restore.edit_fallback.enabled": False,
            "models.steps.draft_check.alternate": qwen,
        }
    )
    assert s.value("models.steps.draft_check.alternate") == qwen
    # the defaults (Gemma 4 31B against Qwen-Image-Edit) pass
    assert load_settings().value("restore.edit_fallback.enabled") is True


def test_f51_family_rule_cloud_check_model_of_the_cloud_image_models_family_is_refused(
    tmp_path, monkeypatch
):
    _openrouter_env(tmp_path, monkeypatch)
    image_model = SETTINGS.value("models.cloud.image_model")
    # the defaults load with the cloud switched on and the key present
    assert load_settings(overrides={"models.cloud.enabled": True}).value("models.cloud.enabled")
    with pytest.raises(ConfigError) as caught:
        load_settings(
            overrides={
                "models.cloud.enabled": True,
                "models.steps.draft_check.cloud_model": image_model,
            }
        )
    assert image_model in str(caught.value)
    assert "draft_check" in str(caught.value)


# --- the cloud switch and its key ----------------------------------------------------------


def test_f51_cloud_enabled_without_openrouter_key_raises_config_error_naming_the_variable():
    # conftest points PORTRAITS_ENV_FILE at a missing file: no secrets at all
    with pytest.raises(ConfigError) as caught:
        load_settings(overrides={"models.cloud.enabled": True})
    assert "OPENROUTER_API_KEY" in str(caught.value)


def test_f51_cloud_switched_off_a_missing_openrouter_key_is_fine():
    s = load_settings(overrides={"models.cloud.enabled": False})
    assert s.value("models.cloud.enabled") is False
    assert load_settings().value("models.cloud.enabled") is False


def test_f51_cloud_enabled_with_the_key_loads(tmp_path, monkeypatch):
    _openrouter_env(tmp_path, monkeypatch)
    s = load_settings(overrides={"models.cloud.enabled": True})
    assert s.value("models.cloud.enabled") is True


# --- the paths -----------------------------------------------------------------------------


def test_f51_portraits_db_archive_and_work_override_the_three_paths(tmp_path):
    environ = {
        "PORTRAITS_DB": str(tmp_path / "x" / "p.db"),
        "PORTRAITS_ARCHIVE": str(tmp_path / "arch"),
        "PORTRAITS_WORK": str(tmp_path / "work"),
    }
    p = paths(SETTINGS, environ)
    assert p.db == tmp_path / "x" / "p.db"
    assert p.archive_root == tmp_path / "arch"
    assert p.work_dir == tmp_path / "work"


def test_f51_without_the_overrides_the_paths_are_the_installs(monkeypatch):
    p = paths(SETTINGS, {})
    assert p.db == Path("/fast/db/portraits/portraits.db")
    assert p.archive_root == Path("/archive/portraits")
    assert p.work_dir == Path("/scratch/portraits-work")
    # one override leaves the other two as installed
    p = paths(SETTINGS, {"PORTRAITS_WORK": "/tmp/f51-work"})
    assert p.work_dir == Path("/tmp/f51-work")
    assert p.db == Path("/fast/db/portraits/portraits.db")
    # with no environ given, the process's environment is read (conftest sets all three)
    monkeypatch.setenv("PORTRAITS_ARCHIVE", "/tmp/f51-archive")
    assert paths(SETTINGS).archive_root == Path("/tmp/f51-archive")


# --- the local settings file ---------------------------------------------------------------


def test_f51_local_settings_file_changes_the_keys_it_may_change(tmp_path):
    local = _write(
        tmp_path / "local.toml",
        "[restore.upscaler]\n"
        'file = "/fast/models/portraits/realesr-general-x4v3.onnx"\n'
        "\n"
        "[library]\n"
        'api_base = "https://library.example.org/api"\n'
        "\n"
        "[paths]\n"
        f'db = "{tmp_path / "local.db"}"\n',
    )
    s = load_settings(local_file=local)
    assert s.value("restore.upscaler.file") == "/fast/models/portraits/realesr-general-x4v3.onnx"
    assert s.value("library.api_base") == "https://library.example.org/api"
    assert paths(s, {}).db == tmp_path / "local.db"
    # everything else is as committed
    assert _plain(s.recipe) == _plain(SETTINGS.recipe)
    assert s.value("budgets.night") == 10
    assert SETTINGS.value("library.api_base") != "https://library.example.org/api"


def test_f51_local_settings_file_is_found_through_portraits_local_settings(tmp_path, monkeypatch):
    local = _write(
        tmp_path / "machine.toml", '[models.local]\nendpoint = "http://127.0.0.1:18080/v1"\n'
    )
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(local))
    assert load_settings().value("models.local.endpoint") == "http://127.0.0.1:18080/v1"


@pytest.mark.parametrize(
    ("toml", "key"),
    [
        ("[recipe]\ngamma = 2.0\n", "recipe.gamma"),
        ("[budgets]\nnight = 50\n", "budgets.night"),
        ("[worker_card]\nmax_minutes_per_night = 600\n", "worker_card.max_minutes_per_night"),
    ],
)
def test_f51_local_settings_file_recipe_value_or_budget_raises_config_error_naming_the_key(
    tmp_path, toml, key
):
    local = _write(tmp_path / "local.toml", toml)
    before = SETTINGS.as_dict()
    with pytest.raises(ConfigError) as caught:
        load_settings(local_file=local)
    assert key in str(caught.value)
    assert SETTINGS.as_dict() == before


def test_f51_local_settings_file_values_are_checked(tmp_path):
    local = _write(
        tmp_path / "local.toml", '[models.comfyui]\nendpoint = "http://example.com:8188"\n'
    )
    with pytest.raises(ConfigError) as caught:
        load_settings(local_file=local)
    assert "models.comfyui.endpoint" in str(caught.value)


def test_f51_local_settings_file_can_switch_the_cloud_on_but_not_without_the_key(
    tmp_path, monkeypatch
):
    local = _write(tmp_path / "local.toml", "[models.cloud]\nenabled = true\n")
    with pytest.raises(ConfigError) as caught:
        load_settings(local_file=local)
    assert "OPENROUTER_API_KEY" in str(caught.value)
    _openrouter_env(tmp_path, monkeypatch)
    assert load_settings(local_file=local).value("models.cloud.enabled") is True


def test_f51_a_missing_local_settings_file_changes_nothing(tmp_path):
    assert load_settings(local_file=tmp_path / "no-such.toml").as_dict() == SETTINGS.as_dict()
    # conftest points PORTRAITS_LOCAL_SETTINGS at a missing file too
    assert load_settings().as_dict() == SETTINGS.as_dict()
