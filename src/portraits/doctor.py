"""`portraits doctor`: the install's health, checked spending and writing nothing (RUN-12)."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import stat
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import portraits
from portraits.config import SECRET_NAMES, ConfigError, read_env

# the sources' cheapest reads: one small answer each, nothing stored (SRC-01's hosts)
SOURCE_URLS = {
    "network.wikidata": "https://www.wikidata.org/w/api.php?action=query&format=json&meta=siteinfo",
    "network.commons": (
        "https://commons.wikimedia.org/w/api.php?action=query&format=json&meta=siteinfo"
    ),
    "network.loc": "https://www.loc.gov/photos/?c=1&fo=json",
    "network.wellcome": "https://api.wellcomecollection.org/catalogue/v2/images?pageSize=1",
}

ENDPOINTS = (  # (setting, loopback): checked as config.py and the clients check them
    ("models.local.endpoint", True),
    ("models.comfyui.endpoint", True),
    ("library.api_base", False),
    ("models.cloud.endpoint", False),
)


@dataclass
class DoctorCheck:
    name: str
    ok: bool
    detail: str


@dataclass
class DoctorReport:
    status: str
    checks: list[DoctorCheck] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    version: str = portraits.__version__
    commit: str | None = None


class _Fail(Exception):
    """A check found a problem; the message is the check's detail."""


def run_doctor(ctx: Any, *, network: bool = False) -> DoctorReport:
    """Run every check that applies, in order; a problem found is a failed check, never raised.

    Only GETs through `ctx.http` (never cached); never `ctx.models` or `ctx.store`; no file or
    row is written, no missing folder made, no migration applied."""
    s = ctx.settings
    checks: list[DoctorCheck] = []
    refused: set[str] = set()

    def run(name: str, fn: Callable[[], str]) -> None:
        try:
            checks.append(DoctorCheck(name, True, fn()))
        except _Fail as e:
            checks.append(DoctorCheck(name, False, str(e)))
        except Exception as e:  # noqa: BLE001 - doctor reports every problem, never raises
            checks.append(DoctorCheck(name, False, f"{type(e).__name__}: {e}"))

    cloud = bool(_value(s, "models.cloud.enabled", False))
    edit = bool(_value(s, "restore.edit_fallback.enabled", False))

    run("settings", lambda: _settings(s, refused))
    run("secrets_file", lambda: _secrets_file(s))
    names = ["GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "USER_AGENT_CONTACT"]
    if cloud:
        names.append("OPENROUTER_API_KEY")
    for name in names:
        run(f"secret.{name}", lambda name=name: _secret(ctx.env, name))
    folders = {
        "path.db_dir": Path(ctx.paths.db).parent,
        "path.work_dir": Path(ctx.paths.work_dir),
        "path.archive_root": Path(ctx.paths.archive_root),
        "path.busy_dir": Path(s.value("paths.busy_dir")),
    }
    for name, folder in folders.items():
        run(name, lambda folder=folder: _folder(folder))
    run("database", lambda: _database(ctx))
    run("local_model_server", lambda: _local_server(ctx, refused))
    if edit:
        run("comfyui", lambda: _comfyui(ctx, refused))
    run("model.yunet", lambda: _yunet_file(s))
    run("model.upscaler", lambda: _model_file(s, "restore.upscaler"))
    run("model.matte", lambda: _model_file(s, "restore.matte"))
    run("onnxruntime", lambda: _onnxruntime(s))
    run("opencv", lambda: _opencv(s))
    if network:
        for name, url in SOURCE_URLS.items():
            run(name, lambda url=url: _answers(ctx, url))
        run("network.github", lambda: _github(ctx))
        run("network.library", lambda: _library(ctx, refused))
        if cloud:
            run("network.openrouter", lambda: _openrouter(ctx, refused))

    _scrub(checks, ctx.env)
    failed = [c.name for c in checks if not c.ok]
    return DoctorReport(status="failed" if failed else "ok", checks=checks, failed=failed,
                        version=portraits.__version__, commit=_commit())


# --- the checks: each returns its detail, or raises _Fail with it ----------------------------


def _value(settings: Any, name: str, default: Any = None) -> Any:
    try:
        return settings.value(name)
    except KeyError:
        return default


def _settings(settings: Any, refused: set[str]) -> str:
    from portraits.config import RECIPE_VERSION
    from portraits.net.client import HostNotAllowedError, check_endpoint_url

    problems = []
    for name, loopback in ENDPOINTS:
        try:
            check_endpoint_url(str(settings.value(name)), loopback=loopback)
        except HostNotAllowedError as e:
            refused.add(name)
            problems.append(f"{name} is refused: {e}")
    if problems:
        raise _Fail("; ".join(problems))
    return f"the settings loaded (recipe {RECIPE_VERSION}); every endpoint setting passes"


def _secrets_file(settings: Any) -> str:
    path = Path(os.environ.get("PORTRAITS_ENV_FILE") or settings.value("paths.env_file"))
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        raise _Fail(f"the secrets file {path} is missing") from None
    except OSError as e:
        raise _Fail(f"the secrets file {path} can't be read ({e.strerror})") from None
    if not path.is_file():
        raise _Fail(f"the secrets file {path} is not a file")
    try:
        read_env(path)  # refuses a mode looser than 640, an unreadable or malformed file
    except ConfigError as e:
        raise _Fail(str(e)) from None
    return f"the secrets file {path} reads, mode {mode:o}"


def _secret(env: Any, name: str) -> str:
    if not env.has(name):
        raise _Fail(f"{name} is missing from the secrets file")
    return f"{name} is present"


def _folder(folder: Path) -> str:
    # os.access asks the kernel about this account's rights: nothing is written to find out
    if not folder.exists():
        raise _Fail(f"{folder} is missing")
    if not folder.is_dir():
        raise _Fail(f"{folder} is not a folder")
    if not os.access(folder, os.W_OK | os.X_OK):
        raise _Fail(f"{folder} is not writable by this account")
    return f"{folder} exists and is writable"


def _database(ctx: Any) -> str:
    from portraits.db.store import migration_files

    path = Path(ctx.paths.db)
    if not path.is_file():
        raise _Fail(f"no database file at {path}")
    mode = ctx.db.execute("PRAGMA journal_mode").fetchone()[0]
    if str(mode).lower() != "wal":
        raise _Fail(f"the database {path} is in {mode} mode, not WAL")
    try:
        applied = {r[0] for r in ctx.db.execute("SELECT name FROM schema_migrations")}
    except sqlite3.OperationalError:
        applied = set()
    missing = [f.name for f in migration_files() if f.name not in applied]
    if missing:
        raise _Fail(f"the database {path} is missing migrations: {', '.join(missing)}")
    return f"the database {path} opens in WAL with its {len(applied)} migrations current"


def _get(ctx: Any, url: str, headers: dict | None = None) -> Any:
    """One GET, never from the cache or into it; a non-2xx answer fails, naming its status."""
    resp = ctx.http.get(url, headers=headers, cache=False)
    if not 200 <= resp.status < 300:
        raise _Fail(f"{_origin(url)} answered HTTP {resp.status}")
    return resp


def _origin(url: str) -> str:
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _not_asked(refused: set[str], setting: str) -> None:
    if setting in refused:
        raise _Fail(f"not asked: {setting} is refused")


def _local_server(ctx: Any, refused: set[str]) -> str:
    """The local server serves `models.local.model`, and, while the edit fallback is on, the
    alternate draft-check model too (PIP-09, 5.15). A failure names every missing id, the
    local model first."""
    _not_asked(refused, "models.local.endpoint")
    s = ctx.settings
    base = str(s.value("models.local.endpoint")).rstrip("/")
    wanted = [str(s.value("models.local.model"))]
    if _value(s, "restore.edit_fallback.enabled", False):
        alternate = _value(s, "models.steps.draft_check.alternate")
        if alternate and str(alternate) not in wanted:
            wanted.append(str(alternate))
    resp = _get(ctx, f"{base}/models")
    try:
        ids = [str(m.get("id")) for m in resp.json().get("data", []) if isinstance(m, dict)]
    except (ValueError, AttributeError):
        raise _Fail(f"the local model server at {base} gave no model list") from None
    missing = [m for m in wanted if m not in ids]
    if missing:
        served = ", ".join(ids) or "none"
        raise _Fail(f"the local model server at {base} doesn't serve {', '.join(missing)}"
                    f" (it serves: {served})")
    return f"the local model server at {base} serves {', '.join(wanted)}"


def _comfyui(ctx: Any, refused: set[str]) -> str:
    _not_asked(refused, "models.comfyui.endpoint")
    base = str(ctx.settings.value("models.comfyui.endpoint")).rstrip("/")
    _get(ctx, f"{base}/system_stats")
    return f"ComfyUI answers at {base}"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _yunet_file(settings: Any) -> str:
    from portraits.imaging.yunet import YUNET_SHA256, default_model_path

    path = default_model_path(settings)
    if not path.is_file():
        raise _Fail(f"model file not found: {path} (paths.yunet_file)")
    if _sha256(path) != YUNET_SHA256:
        raise _Fail(f"model file {path} doesn't have YuNet's SHA-256")
    return f"{path} has YuNet's SHA-256"


def _model_file(settings: Any, prefix: str) -> str:
    from portraits.restore.upscale import ModelChecksumError, ModelMissingError, check_model_file

    path = settings.value(f"{prefix}.file")
    try:
        # never unchecked here: a stand-in allowance is for tests, not an install
        check_model_file(path, settings.value(f"{prefix}.sha256"), setting=f"{prefix}.sha256",
                         allow_unchecked=False)
    except (ModelMissingError, ModelChecksumError) as e:
        raise _Fail(str(e)) from None
    return f"{path} has the SHA-256 in {prefix}.sha256"


def _onnxruntime(settings: Any) -> str:
    import onnxruntime as ort

    available = list(ort.get_available_providers())
    threads = int(settings.value("restore.cpu_threads"))
    cpus = os.cpu_count() or 1
    if threads > cpus:
        raise _Fail(f"restore.cpu_threads is {threads}, but this machine has {cpus} CPUs")
    wanted = [p for p in settings.value("restore.providers") if p not in available]
    note = f"; not available, so the CPU is used: {', '.join(wanted)}" if wanted else ""
    return (f"onnxruntime {ort.__version__} loads; providers: {', '.join(available)}{note};"
            f" restore.cpu_threads {threads} of {cpus} CPUs")


def _opencv(settings: Any) -> str:
    import cv2

    from portraits.imaging.yunet import default_model_path

    path = default_model_path(settings)
    if not path.is_file():
        raise _Fail(f"cv2.FaceDetectorYN has no model to load: {path} is missing")
    cv2.FaceDetectorYN.create(str(path), "", (320, 320))
    return f"OpenCV {cv2.__version__}: cv2.FaceDetectorYN loads YuNet"


def _answers(ctx: Any, url: str) -> str:
    _get(ctx, url)
    return f"{_origin(url)} answers"


def _github(ctx: Any) -> str:
    from portraits.teachers.github import authors_url

    token = ctx.env.get("GITHUB_TOKEN")
    if not token:
        raise _Fail("not asked: GITHUB_TOKEN is missing from the secrets file")
    url = authors_url(ctx.settings)
    _get(ctx, url, {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28"})
    return "GitHub answers with the teacher list"


def _library(ctx: Any, refused: set[str]) -> str:
    from portraits.delivery.outbox import OUTBOX_PATH, stored_cursor

    _not_asked(refused, "library.api_base")
    key = ctx.env.get("LIBRARY_PORTRAITS_KEY")
    if not key:
        raise _Fail("not asked: LIBRARY_PORTRAITS_KEY is missing from the secrets file")
    base = str(ctx.settings.value("library.api_base")).rstrip("/")
    query: dict[str, Any] = {"limit": 1}
    after = stored_cursor(ctx.db)
    if after:
        query["after"] = after
    headers = {"Authorization": f"Bearer {key}"}
    # a read only: the answer is looked at for its status, never applied or stored
    resp = ctx.http.get(f"{base}{OUTBOX_PATH}?{urlencode(query)}", headers=headers, cache=False)
    if resp.status == 410 and after:
        # the stored cursor is older than the library keeps (OUT-16): ask once from the start,
        # leaving the stored cursor for the next poll to handle (5.15)
        resp = ctx.http.get(f"{base}{OUTBOX_PATH}?{urlencode({'limit': 1})}", headers=headers,
                            cache=False)
    if resp.status == 401:
        raise _Fail(f"the library's outbox at {base} answered HTTP 401: the portraits key was"
                    " refused")
    if not 200 <= resp.status < 300:
        raise _Fail(f"the library's outbox at {base} answered HTTP {resp.status}")
    return f"the library's outbox at {base} answers"


def _openrouter(ctx: Any, refused: set[str]) -> str:
    _not_asked(refused, "models.cloud.endpoint")
    base = str(ctx.settings.value("models.cloud.endpoint")).rstrip("/")
    _get(ctx, f"{base}/models")
    return f"OpenRouter answers at {base}"


# --- the rest -------------------------------------------------------------------------------


def _scrub(checks: list[DoctorCheck], env: Any) -> None:
    """Mask any secret a detail might quote (an error's text, say): never a value (IN-11)."""
    values = [v for v in (env.get(n) for n in SECRET_NAMES) if v]
    for check in checks:
        for value in sorted(values, key=len, reverse=True):
            check.detail = check.detail.replace(value, "[secret]")


def _commit() -> str | None:
    """The checkout's git commit, or None (an install that isn't a checkout, or no git)."""
    here = Path(portraits.__file__).resolve().parent
    try:
        done = subprocess.run(["git", "-C", str(here), "rev-parse", "HEAD"], capture_output=True,
                              text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    commit = done.stdout.strip()
    return commit if done.returncode == 0 and commit else None
