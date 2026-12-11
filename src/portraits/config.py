"""The tool's settings (committed, checked at start-up) and its secrets file (IN-10, IN-11)."""

from __future__ import annotations

import copy
import hashlib
import ipaddress
import json
import os
import re
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

from portraits import __version__


class ConfigError(Exception):
    """A setting, variable or file that stops start-up; the message names it, never a secret."""


# --- the recipe (STY-05) --------------------------------------------------------------------

RECIPE_VERSION = "0.5.0"

# recipe 0.5.0: prototype/recipe.py's SETTINGS and BOX_LANDMARKS, copied value for value
_RECIPE: dict[str, Any] = {
    "size_px": 1000,
    "eye_mouth_frac": 0.221,
    "eye_y_frac": 0.449,
    "face_centre_x_frac": 0.50,
    "min_face_px": 90,
    "edge_blur_cells": 0.30,
    "edge_blur_color": 0.08,
    "screen_peak_log": 1.6,
    "screen_min_cyc_px": 0.08,
    "screen_min_peaks": 2,
    "notch_sigma_bins": 2.0,
    "descreen_blur_cells": 0.6,
    "white_from_face_p98": 0.02,
    "black_k": 0.2,
    "gamma": 1.8,
    "tone_blur_cells": 0.05,
    "sharpen_amount": 0.6,
    "sharpen_radius_cells": 1.0,
    "enhance_blend": 0.5,
    "enhance_min_align": 0.90,
    "enhance_max_drift_cells": 0.7,
    "drift_box_inset": 0.15,
    "key_lo": 0.15,
    "key_hi": 0.45,
    "dots_across": 110,
    "grid_angle_deg": 45,
    "supersample": 4,
    "mask_smooth_px": 9,
    "body_smooth_px": 28,
    "body_blend_px": 120,
    "outline_gap_px": 2,
    "outline_width_px": 6,
    "bw_edge": "black",
    "small_px": 500,
    "box_landmarks": {
        "eye_dx": 0.22,
        "eye_y": 0.39,
        "nose_y": 0.58,
        "mouth_dx": 0.19,
        "mouth_y": 0.74,
    },
}

# version -> recipe_hash of its block; a recipe change needs a new version and a new line here
RECIPE_HASHES: dict[str, str] = {
    "0.5.0": "b502a5ffc77416873b802567a34cd8e2fde670ae5b87d0ffeb4e82c2a5cf7334",
}


def _plain(value: Any) -> Any:
    """A (read-only) block as plain dicts and lists."""
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def recipe_hash(recipe: Mapping) -> str:
    """SHA-256 (hex) of the recipe block as canonical JSON."""
    text = json.dumps(_plain(recipe), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- the committed settings (IN-10) ---------------------------------------------------------

# SRC-01's hosts the client may reach besides the library, openrouter.ai and loopback
SOURCE_HOSTS = frozenset(
    {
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
)

# model ids: proposed default; set at install / checked by `portraits doctor`
_LOCAL_MODEL = "qwen3.8-27b"
_ALTERNATE = "gemma-4-31b"
_EDIT_MODEL = "qwen-image-edit-2511"
_HAIKU = "anthropic/claude-haiku-5.5"
_SONNET = "anthropic/claude-sonnet-5.5"
_IMAGE_MODEL = "google/gemini-3-pro-image"

_COMMITTED: dict[str, Any] = {
    "recipe": _RECIPE,
    "user_agent": {"name": "NexusPortraits"},
    "paths": {
        "db": "/fast/db/portraits/portraits.db",
        "archive_root": "/archive/portraits",
        "work_dir": "/scratch/portraits-work",
        "models_dir": "/fast/models/portraits",
        "yunet_file": "models/face_detection_yunet_2023mar.onnx",
        "env_file": "/etc/portraits/env",
        "busy_dir": "/run/workstation/busy.d",
        "call_marker": "/run/workstation/call-on",
    },
    "sources": {
        "allowed_hosts": sorted(SOURCE_HOSTS),
        # SRC-09: LoC JSON 20/min (one every 3 s), LoC media 150/min, Wikimedia and Wellcome serial
        "pacing": {
            "wikimedia": {"min_interval_s": 0.0, "max_in_flight": 1},
            "loc": {"min_interval_s": 3.0, "max_in_flight": 1},
            "loc_media": {"min_interval_s": 0.4, "max_in_flight": 1},
            "wellcome": {"min_interval_s": 0.0, "max_in_flight": 1},
        },
        "library_pipeline": {"owner": "ngunn86", "repo": "library-pipeline"},
    },
    "library": {
        # host: proposed default; set at install / checked by `portraits doctor`
        "api_base": "https://library.newthoughtnexus.net",
        "poll_page_size": 100,
    },
    "models": {
        # ports 8080 and 8188: proposed default; set at install / checked by `portraits doctor`
        "local": {"endpoint": "http://127.0.0.1:8080/v1", "model": _LOCAL_MODEL},
        "comfyui": {"endpoint": "http://127.0.0.1:8188"},
        "retries": 2,
        "steps": {
            "precheck": {"route": "local", "cloud_model": _HAIKU},
            "same_photo": {"route": "local", "cloud_model": _SONNET},
            "draft_check": {"route": "local", "cloud_model": _SONNET, "alternate": _ALTERNATE},
            "note_kind": {"route": "local", "cloud_model": _HAIKU},
            "enhance": {"route": "local"},
        },
        "cloud": {
            "enabled": False,
            "endpoint": "https://openrouter.ai/api/v1",
            "image_model": _IMAGE_MODEL,
            # the most one call may cost, for the caps' check before each call (RUN-04);
            # proposed default; set at install / checked by `portraits doctor`
            "prices": {
                _HAIKU: {"max_usd_per_call": 0.02},
                _SONNET: {"max_usd_per_call": 0.10},
                _IMAGE_MODEL: {"max_usd_per_call": 0.30},
            },
        },
        # model lines, for PIP-09's family rule; Real-ESRGAN and BiRefNet have none
        "families": {
            _LOCAL_MODEL: "qwen",
            _EDIT_MODEL: "qwen",
            _ALTERNATE: "gemma",
            _IMAGE_MODEL: "gemini",
            _HAIKU: "claude",
            _SONNET: "claude",
        },
    },
    "restore": {
        # the two ONNX file names: proposed default; set at install / checked by `portraits doctor`
        "upscaler": {
            "file": "/fast/models/portraits/realesr-general-x4v3.onnx",
            "sha256": None,
            "scale": 4,
            "tile_px": 256,
            "tile_overlap_px": 16,
            "upscale_input_max_px": 1000,
        },
        "matte": {
            "file": "/fast/models/portraits/BiRefNet-portrait-epoch_150.onnx",
            "sha256": None,
            "matte_input_px": 1024,
            "mean": [0.485, 0.456, 0.406],
            "std": [0.229, 0.224, 0.225],
            "output_is_logits": True,
        },
        "providers": ["CPUExecutionProvider"],
        # onnxruntime's CPU threads per session (proposed default), not every core (RUN-15)
        "cpu_threads": 4,
        # stand-in models in tests may load with no SHA-256; never in the local file (Neon 3.3)
        "allow_unchecked_models": False,
        # photo scratches: thin lines at most this wide and at least this long (F-56's clean_up)
        "cleanup": {"scratch_max_width_px": 3, "scratch_min_length_px": 15},
        "edit_fallback": {
            "enabled": True,
            "model": _EDIT_MODEL,
            # the pre-check's damage as a number (none 0, light 1, heavy 2); at or above: edit first
            "damage_threshold": 2,
            "time_limit_s": 600.0,
        },
    },
    "budgets": {
        "first_pass": 100.0,
        "night": 10.0,
        "month": 30.0,
        "teacher_run": 2.0,
        "trial": 27.0,
        "trial_examples": 3.0,
        "side_by_side": 10.0,
    },
    # max_wait_minutes: proposed default; set at install / checked by `portraits doctor`
    "worker_card": {"max_minutes_per_night": 240, "max_wait_minutes": 120},
    "schedule": {"hour": 1, "research_full_teachers": True, "search_interval_days": 30},
    "delivery": {"after_nightly": True},
    "check_page_rgb": [28, 30, 38],
    "preview_px": 1600,
    "max_working_px": 2000,
    "max_model_image_px": 1600,
    "max_decode_megapixels": 100.0,
    "min_spread_years": 10,
    "max_candidates_per_teacher": 24,
    "allowed_media": ["photograph", "engraving", "drawing", "painting", "other"],
}

# the only keys the workstation's local settings file may set (never the recipe or a budget)
_LOCAL_EXACT = frozenset(
    {
        "restore.upscaler.file",
        "restore.upscaler.sha256",
        "restore.matte.file",
        "restore.matte.sha256",
        "restore.providers",
        "restore.edit_fallback.enabled",  # off at install until ComfyUI is in (ruling)
        "models.local.endpoint",
        "models.comfyui.endpoint",
        "models.cloud.endpoint",
        "models.cloud.enabled",
        "library.api_base",
    }
)
_LOCAL_PREFIXES = ("paths.",)

# blocks whose keys are model ids (they may hold dots), set whole rather than key by key
_OPEN_BLOCKS = frozenset({"models.cloud.prices", "models.families"})

DEFAULT_ENV_FILE = Path("/etc/portraits/env")
DEFAULT_LOCAL_FILE = Path("/etc/portraits/local.toml")


# --- the Settings object --------------------------------------------------------------------


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(v) for v in value)
    return value


class Settings:
    """Frozen settings: `value("dotted.name")`, `recipe`, `as_dict()`."""

    __slots__ = ("_data",)

    def __init__(self, data: Mapping) -> None:
        object.__setattr__(self, "_data", _freeze(data))

    def __setattr__(self, name: str, value: Any) -> None:
        raise TypeError("Settings are frozen")

    def value(self, name: str) -> Any:
        node: Any = self._data
        for part in name.split("."):
            if not isinstance(node, Mapping) or part not in node:
                raise KeyError(name)
            node = node[part]
        return node

    @property
    def recipe(self) -> Mapping:
        return self._data["recipe"]

    def as_dict(self) -> dict:
        return _plain(self._data)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Settings) and self.as_dict() == other.as_dict()

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"Settings(recipe {RECIPE_VERSION})"


SETTINGS = Settings(_COMMITTED)


# --- the secrets file (IN-11) ---------------------------------------------------------------

SECRET_NAMES = ("GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY")
ENV_NAMES = (*SECRET_NAMES, "USER_AGENT_CONTACT", "LIBRARY_API_URL")
PLACEHOLDER_CONTACT = "portraits-tests@example.invalid"


class Env:
    """The secrets file's variables; its repr and str name what's present, never a value."""

    __slots__ = ("_values",)

    def __init__(self, values: Mapping[str, str] | None = None) -> None:
        kept = {k: v for k, v in (values or {}).items() if k in ENV_NAMES and v}
        object.__setattr__(self, "_values", MappingProxyType(kept))

    def __setattr__(self, name: str, value: Any) -> None:
        raise TypeError("Env is frozen")

    @classmethod
    def for_tests(cls, **values: str) -> Env:
        return cls({"USER_AGENT_CONTACT": PLACEHOLDER_CONTACT, **values})

    def get(self, name: str) -> str | None:
        return self._values.get(name)

    def has(self, name: str) -> bool:
        return name in self._values

    def require(self, name: str) -> str:
        if name not in self._values:
            raise ConfigError(f"{name} is missing from the secrets file")
        return self._values[name]

    def __repr__(self) -> str:
        present = [n for n in ENV_NAMES if n in self._values]
        return f"Env(present={present})"

    __str__ = __repr__


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def read_env(path: Path | None = None, environ: Mapping | None = None) -> Env:
    """Read the secrets file (systemd EnvironmentFile form); refuse one open to other users."""
    if path is None:
        environ = os.environ if environ is None else environ
        path = Path(environ.get("PORTRAITS_ENV_FILE") or DEFAULT_ENV_FILE)
    path = Path(path)
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        return Env()
    except OSError as e:
        raise ConfigError(f"the secrets file {path} can't be read ({e.strerror})") from None
    # RUN-13: owner read-write, group read, nothing else (no execute, no special bits)
    if stat.S_IMODE(mode) & ~0o640:
        raise ConfigError(
            f"the secrets file {path} has mode {stat.S_IMODE(mode):o}; "
            "it must be 640 or tighter"
        )
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        # the error's text would quote bytes of the file; say only where
        raise ConfigError(f"the secrets file {path} is not valid UTF-8") from None
    except OSError as e:
        raise ConfigError(f"the secrets file {path} can't be read ({e.strerror})") from None
    values: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line[0] in "#;":
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ConfigError(f"the secrets file {path}: line {number} is not KEY=value")
        values[key] = _unquote(value.strip())
    return Env(values)


def user_agent(settings: Settings, env: Env) -> str:
    """The User-Agent every request carries (SRC-09); refused without a contact."""
    contact = env.get("USER_AGENT_CONTACT")
    if not contact:
        raise ConfigError("USER_AGENT_CONTACT is missing from the secrets file")
    return f"{settings.value('user_agent.name')}/{__version__} ({contact})"


# --- the paths ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Paths:
    db: Path
    archive_root: Path
    work_dir: Path


def paths(settings: Settings, environ: Mapping | None = None) -> Paths:
    """The three main paths, each overridable by PORTRAITS_DB, PORTRAITS_ARCHIVE, PORTRAITS_WORK."""
    environ = os.environ if environ is None else environ

    def pick(var: str, name: str) -> Path:
        return Path(environ.get(var) or settings.value(name))

    return Paths(
        db=pick("PORTRAITS_DB", "paths.db"),
        archive_root=pick("PORTRAITS_ARCHIVE", "paths.archive_root"),
        work_dir=pick("PORTRAITS_WORK", "paths.work_dir"),
    )


# --- loading and checking -------------------------------------------------------------------


def _set(data: dict, name: str, value: Any, where: str) -> None:
    """Set a dotted name that exists in the committed settings."""
    parts = name.split(".")
    node: Any = data
    for part in parts[:-1]:
        if not isinstance(node, dict) or part not in node:
            raise ConfigError(f"{where}: unknown setting {name}")
        node = node[part]
    if not isinstance(node, dict) or parts[-1] not in node:
        raise ConfigError(f"{where}: unknown setting {name}")
    node[parts[-1]] = copy.deepcopy(_plain(value))


def _flatten(table: Mapping, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in table.items():
        name = f"{prefix}{key}"
        if isinstance(value, Mapping) and name not in _OPEN_BLOCKS:
            out.update(_flatten(value, name + "."))
        else:
            out[name] = value
    return out


def _local_file(local_file: Path | None) -> Path:
    if local_file is not None:
        return Path(local_file)
    return Path(os.environ.get("PORTRAITS_LOCAL_SETTINGS") or DEFAULT_LOCAL_FILE)


def _apply_local(data: dict, file: Path) -> None:
    try:
        table = tomllib.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return
    except UnicodeDecodeError:
        raise ConfigError(f"the local settings file {file} is not valid UTF-8") from None
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"the local settings file {file} can't be read: {e}") from None
    for name, value in _flatten(table).items():
        if name not in _LOCAL_EXACT and not name.startswith(_LOCAL_PREFIXES):
            raise ConfigError(f"the local settings file {file} may not set {name}")
        _set(data, name, value, f"the local settings file {file}")


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_types(value: Any, committed: Any, name: str) -> None:
    """Each value has its committed value's type; None where a value is required is missing."""
    if value is None:
        if committed is None:
            return
        raise ConfigError(f"{name} is missing")
    if committed is None:  # optional strings (the SHA-256s)
        ok = isinstance(value, str)
    elif isinstance(committed, bool):
        ok = isinstance(value, bool)
    elif isinstance(committed, int):
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif isinstance(committed, float):
        ok = _is_number(value)
    elif isinstance(committed, str):
        ok = isinstance(value, str) and value != ""
    elif isinstance(committed, (list, tuple)):
        ok = isinstance(value, (list, tuple))
    elif isinstance(committed, Mapping):
        if not isinstance(value, Mapping):
            raise ConfigError(f"{name} must be a table")
        if name in _OPEN_BLOCKS:
            return
        for key, sub in committed.items():
            if key not in value:
                raise ConfigError(f"{name}.{key} is missing")
            _check_types(value[key], sub, f"{name}.{key}")
        return
    else:
        ok = True
    if not ok:
        raise ConfigError(f"{name} has the wrong type ({type(value).__name__})")


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise ConfigError(message)


def _is_loopback_url(url: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return False
    host = parts.hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _origin(url: str) -> str:
    """scheme://host:port only, so an error never shows credentials or a path."""
    parts = urlsplit(url)
    try:
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        port = ""
    return f"{parts.scheme}://{parts.hostname or ''}{port}"


def _check_https_url(url: str, name: str, host: str | None = None) -> None:
    """SRC-01: https, a host (exactly `host` when given), no user name or password.

    The message shows only scheme, host and port, never credentials or a path."""
    try:
        parts = urlsplit(url)
        hostname = parts.hostname or ""
        has_credentials = parts.username is not None or parts.password is not None
        shown = _origin(url)
    except ValueError:
        raise ConfigError(f"{name} is not a valid address") from None
    _need(parts.scheme == "https", f"{name} must be https://, not {shown}")
    _need(hostname != "", f"{name} has no host")
    _need(not has_credentials, f"{name} must not hold a user name or password")
    if host is not None:
        _need(hostname == host, f"{name} must be on {host}, not {shown}")


def _check_values(data: dict, env: Env) -> None:
    s = Settings(data)
    v = s.value

    hosts = list(v("sources.allowed_hosts"))
    unknown = [h for h in hosts if h not in SOURCE_HOSTS]
    _need(not unknown, f"sources.allowed_hosts holds hosts SRC-01 doesn't allow: {unknown}")
    for pname, pace in v("sources.pacing").items():
        name = f"sources.pacing.{pname}"
        _need(v(f"{name}.min_interval_s") >= 0, f"{name}.min_interval_s must be 0 or more")
        _need(pace["max_in_flight"] >= 1, f"{name}.max_in_flight must be 1 or more")

    api_name = "library.api_base"
    if env.get("LIBRARY_API_URL") == v(api_name):
        api_name += " (LIBRARY_API_URL in the secrets file)"
    _check_https_url(v("library.api_base"), api_name)
    _need(v("library.poll_page_size") > 0, "library.poll_page_size must be above 0")

    for name in ("models.local.endpoint", "models.comfyui.endpoint"):
        _need(_is_loopback_url(v(name)), f"{name} must be on loopback, not {_origin(v(name))}")
    _check_https_url(v("models.cloud.endpoint"), "models.cloud.endpoint", host="openrouter.ai")
    _need(v("models.retries") >= 0, "models.retries must be 0 or more")
    for step, block in v("models.steps").items():
        _need(
            block.get("route") in ("local", "cloud"),
            f"models.steps.{step}.route must be local or cloud",
        )

    # every model id named has a family, and every cloud model a price
    named = {
        "models.local.model": v("models.local.model"),
        "models.steps.draft_check.alternate": v("models.steps.draft_check.alternate"),
        "restore.edit_fallback.model": v("restore.edit_fallback.model"),
        "models.cloud.image_model": v("models.cloud.image_model"),
    }
    cloud_models = {"models.cloud.image_model": v("models.cloud.image_model")}
    for step, block in v("models.steps").items():
        if "cloud_model" in block:
            named[f"models.steps.{step}.cloud_model"] = block["cloud_model"]
            cloud_models[f"models.steps.{step}.cloud_model"] = block["cloud_model"]
    families = v("models.families")
    for name, model in named.items():
        _need(
            isinstance(families.get(model), str) and families[model] != "",
            f"models.families has no family for {model} ({name})",
        )
    prices = v("models.cloud.prices")
    for name, model in cloud_models.items():
        price = prices.get(model)
        _need(
            isinstance(price, Mapping)
            and _is_number(price.get("max_usd_per_call"))
            and price["max_usd_per_call"] > 0,
            f"models.cloud.prices has no max_usd_per_call above 0 for {model} ({name})",
        )

    for name in ("restore.upscaler", "restore.matte"):
        _need(v(f"{name}.file").endswith(".onnx"), f"{name}.file must be an .onnx file")
        sha = v(f"{name}.sha256")
        _need(
            sha is None or re.fullmatch(r"[0-9a-f]{64}", sha) is not None,
            f"{name}.sha256 must be 64 hex characters or empty",
        )
    _need(v("restore.upscaler.scale") > 1, "restore.upscaler.scale must be above 1")
    _need(
        0 <= v("restore.upscaler.tile_overlap_px") < v("restore.upscaler.tile_px"),
        "restore.upscaler.tile_overlap_px must be 0 or more and below restore.upscaler.tile_px",
    )
    for name in ("restore.upscaler.upscale_input_max_px", "restore.matte.matte_input_px"):
        _need(v(name) > 0, f"{name} must be above 0")
    for name in ("restore.matte.mean", "restore.matte.std"):
        _need(
            len(v(name)) == 3 and all(_is_number(x) for x in v(name)),
            f"{name} must be 3 numbers",
        )
    providers = v("restore.providers")
    _need(
        len(providers) > 0 and all(isinstance(p, str) and p for p in providers),
        "restore.providers must name at least one provider",
    )
    _need(v("restore.cpu_threads") >= 1, "restore.cpu_threads must be 1 or more")
    for name in ("restore.cleanup.scratch_max_width_px", "restore.cleanup.scratch_min_length_px"):
        _need(v(name) > 0, f"{name} must be above 0")
    _need(v("restore.edit_fallback.time_limit_s") > 0, "restore.edit_fallback.time_limit_s > 0")

    for key, amount in v("budgets").items():
        _need(_is_number(amount) and amount >= 0, f"budgets.{key} must be 0 dollars or more")
    for name in ("worker_card.max_minutes_per_night", "worker_card.max_wait_minutes"):
        _need(v(name) > 0, f"{name} must be above 0")
    _need(0 <= v("schedule.hour") <= 23, "schedule.hour must be 0 to 23")
    _need(v("schedule.search_interval_days") > 0, "schedule.search_interval_days must be above 0")

    rgb = v("check_page_rgb")
    _need(
        len(rgb) == 3 and all(isinstance(c, int) and 0 <= c <= 255 for c in rgb),
        "check_page_rgb must be 3 whole numbers 0 to 255",
    )
    for name in (
        "preview_px",
        "max_working_px",
        "max_model_image_px",
        "max_decode_megapixels",
        "min_spread_years",
        "max_candidates_per_teacher",
    ):
        _need(v(name) > 0, f"{name} must be above 0")
    media = v("allowed_media")
    _need(
        len(media) > 0 and all(isinstance(m, str) and m for m in media),
        "allowed_media must name at least one medium",
    )

    # STY-05: the recipe may change only with a new RECIPE_VERSION
    _need(
        RECIPE_VERSION in RECIPE_HASHES and recipe_hash(s.recipe) == RECIPE_HASHES[RECIPE_VERSION],
        f"the recipe block differs from recipe {RECIPE_VERSION}: a recipe change needs a new "
        "RECIPE_VERSION and its hash in RECIPE_HASHES",
    )

    _check_family_rule(s)

    if v("models.cloud.enabled"):
        _need(
            env.has("OPENROUTER_API_KEY"),
            "models.cloud.enabled is on but OPENROUTER_API_KEY is missing from the secrets file",
        )


def _check_family_rule(s: Settings) -> None:
    """PIP-09: a draft made by a generative model is checked by a model of another family."""
    families = s.value("models.families")
    alternate = s.value("models.steps.draft_check.alternate")
    cloud_on = s.value("models.cloud.enabled")
    image_model = s.value("models.cloud.image_model")

    edit_on = s.value("restore.edit_fallback.enabled")
    edit = s.value("restore.edit_fallback.model")

    pairs: list[tuple[str, str, str, str]] = []
    if edit_on:
        pairs.append(("models.steps.draft_check.alternate", alternate,
                      "restore.edit_fallback.model", edit))
    if cloud_on and edit_on:
        # the draft check's cloud model checks edit-model drafts: as the check itself when routed
        # to the cloud, and as a local check's fallback (Neon 1.5, 4.4)
        pairs.append(("models.steps.draft_check.cloud_model",
                      s.value("models.steps.draft_check.cloud_model"),
                      "restore.edit_fallback.model", edit))
    if cloud_on and s.value("models.steps.draft_check.route") == "local":
        # a local check model of the image model's family hands cloud-made drafts to the
        # alternate, so the alternate must rescue it (Neon 1.5)
        local = s.value("models.local.model")
        _need(
            families[local] != families[image_model] or families[alternate] != families[local],
            f"family rule (PIP-09): models.local.model {local} and "
            f"models.steps.draft_check.alternate {alternate} are both of the same family "
            f"({families[image_model]}) as models.cloud.image_model {image_model}",
        )
    if cloud_on:
        pairs.append(("models.steps.draft_check.alternate", alternate,
                      "models.cloud.image_model", image_model))
        for step, block in s.value("models.steps").items():
            if "cloud_model" in block:
                pairs.append((f"models.steps.{step}.cloud_model", block["cloud_model"],
                              "models.cloud.image_model", image_model))
    for check_name, check_model, gen_name, gen_model in pairs:
        _need(
            families[check_model] != families[gen_model],
            f"family rule (PIP-09): {check_name} {check_model} is of the same family "
            f"({families[gen_model]}) as {gen_name} {gen_model}",
        )


def load_settings(overrides: dict | None = None, local_file: Path | None = None) -> Settings:
    """Committed settings, then the local file, LIBRARY_API_URL and overrides; then the checks."""
    data = copy.deepcopy(_COMMITTED)
    _apply_local(data, _local_file(local_file))
    # IN-11: $PORTRAITS_ENV_FILE, else paths.env_file as the local settings file left it
    env_file = os.environ.get("PORTRAITS_ENV_FILE") or data["paths"]["env_file"]
    _need(isinstance(env_file, str) and env_file != "", "paths.env_file must be a file path")
    env = read_env(Path(env_file))
    if env.has("LIBRARY_API_URL"):
        data["library"]["api_base"] = env.get("LIBRARY_API_URL")
    for name, value in (overrides or {}).items():
        _set(data, name, value, "overrides")
    for key, committed in _COMMITTED.items():
        _check_types(data.get(key), committed, key)
    _check_values(data, env)
    return Settings(data)
