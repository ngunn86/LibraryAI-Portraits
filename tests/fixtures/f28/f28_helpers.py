"""Helpers for F-28's acceptance tests: F-23's stub world (read-only, by file path) with the
model servers answered over HTTP, the owner's examples recognised by their pixel size, survey
reports built from a world, and readers for the trial's files and tables.

Nothing here is product code and nothing is recorded (see this folder's README).

Why the model servers are answered over HTTP rather than by F-17's `stub_model_client`: the
side-by-side (AC-07) sends the same inputs to the local server and to the cloud, and the trial's
sub-budgets ($27, $3, $10) are kept by F-17's own client, which books each cloud call's cost and
refuses a call past its cap (`CapReached`) and serves a repeated request from the step cache. So
the tests give the product F-17's real client (`make_model_client`) over an HTTP port that
answers the local endpoint (`models.local.endpoint`, llama-server's shape) and OpenRouter
(`https://openrouter.ai/...`, with `usage.cost`), and passes everything else (the sources'
previews and originals, ComfyUI) to the world's own port.

Names taken from other cards, each named here once:
- F-23's world (`tests/fixtures/f23/world.py`): `build`, `TeacherSpec`, `PhotoSpec`,
  `CopySpec`, `draft_answer`, `image_size`, `forget_fakes`, `WorldUpscaler`, `WorldMatter`,
  `World.copies` / `.sizes` / `.events` / `.of` / `.ctx` / `.clock` / `.store` / `.server`.
- F-51 (`portraits.config`): `load_settings(overrides=...)`, `read_env(path)`.
- F-17 (`portraits.models.client.make_model_client`); F-38 (`portraits.pipeline.survey`'s
  `FOUND_FIELDS`); F-56 (`portraits.restore.upscale.StubUpscaler`).
- The prototype's example fixtures (`prototype/fixtures/<id>.json` face boxes and
  `<id>.cutout.png` cut-outs), read in place.
"""

from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
F23_WORLD = REPO / "tests" / "fixtures" / "f23" / "world.py"
DESIGN = REPO / "design" / "portraits"
PROTO_FIXTURES = REPO / "prototype" / "fixtures"
EXAMPLES = ("charles-fillmore", "emilie-cady", "ernest-holmes")
ORIGINAL_FILES = {
    "charles-fillmore": "charles-fillmore.jpg",
    "emilie-cady": "emilie-cady.jpg",
    "ernest-holmes": "ernest-holmes.webp",
}
LOCAL_SECONDS = 3.0  # each local model call moves the fake clock this much
CLOUD_SECONDS = 2.0
OTHER_TABLES = (
    "teachers", "runs", "photographs", "candidates", "portraits", "files", "portrait_events",
    "library_decisions", "requests", "changes", "packages", "jobs",
)
CONTACT = "portraits-tests@example.org"


def fake_openrouter_key() -> str:
    """A fake OpenRouter key, built at run time (no secret-shaped literal in the repo)."""
    return "-".join(["f28", "fake", "openrouter", "key", "t5k8"])


def load_world():
    """F-23's world module, loaded by file path under the name its fake sources expect."""
    name = "f23_world"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, F23_WORLD)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


W = load_world()


# --- the owner's examples -------------------------------------------------------------------


def _example_facts() -> dict[str, dict]:
    out = {}
    for name in EXAMPLES:
        with Image.open(DESIGN / "originals" / ORIGINAL_FILES[name]) as im:
            w, h = im.size
        box = json.loads((PROTO_FIXTURES / f"{name}.json").read_text())["face"]["box"]
        with Image.open(PROTO_FIXTURES / f"{name}.cutout.png") as im:
            cut = np.asarray(im.convert("L"), np.float32) / 255
        out[name] = {"h": h, "w": w, "box": [float(v) for v in box], "cutout": cut}
    return out


EXAMPLE_FACTS = _example_facts()


def example_for_size(hw) -> str | None:
    h, w = int(hw[0]), int(hw[1])
    for k in (1, 2, 4):
        for name, f in EXAMPLE_FACTS.items():
            if h == f["h"] * k and w == f["w"] * k:
                return name
    return None


class ExampleAwareMatter:
    """The world's matter, but an example's own cut-out (the prototype's) for an example."""

    def __init__(self, world) -> None:
        self.world = world
        self.inner = W.WorldMatter(world)

    def matte(self, rgb):
        a = np.asarray(rgb)
        name = example_for_size(a.shape[:2])
        if name is None:
            return self.inner.matte(rgb)
        self.world.events.append(("matte", name))
        h, w = a.shape[:2]
        out = cv2.resize(EXAMPLE_FACTS[name]["cutout"], (w, h), interpolation=cv2.INTER_LINEAR)
        return np.clip(out, 0, 1).astype(np.float32)


# --- the model servers ----------------------------------------------------------------------


def _images(body: dict) -> list[bytes]:
    out = []
    for message in body.get("messages", []):
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if part.get("type") == "image_url":
                url = part["image_url"]["url"]
                out.append(base64.b64decode(url.split(",", 1)[1]))
    return out


def _text(body: dict) -> str:
    parts = []
    for message in body.get("messages", []):
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            parts += [p.get("text", "") for p in content if p.get("type") == "text"]
    return "\n".join(parts)


def png_bytes(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgb), "RGB").save(buf, "PNG")
    return buf.getvalue()


class ModelServer:
    """Answers the model client's POSTs. `calls` keeps one dict per request, in order:
    `backend` (`local` or `cloud`), `step` (the JSON schema's name, or `enhance` for an image
    call), `key` (the copy or example the first image shows, by its size), `keys` (every
    image's), `note` (for `note_kind`: the note, the text's first line), `model`, `cost`,
    `marker` (the text of `busy.d/portraits` at the time, or None).

    Answers, by step, unless overridden:
    - `precheck`: a pass, with the copy's own face box (the world's) or the example's (the
      prototype's), merged with the copy's `CopySpec.precheck`;
    - `draft_check`: F-23's `draft_answer()` (every criterion passes);
    - `same_photo`: `same` when both previews are copies of one photograph, else `different`;
    - `note_kind`: `restoration`;
    - `enhance` (an image call): the first image enlarged 2x (cubic), an aligned copy.
    Overrides: `answers[(backend, step, key)] = dict` (key: the copy key, the example's id, the
    note text, or a frozenset of two copy keys for `same_photo`), then
    `step_answers[(backend, step)] = dict` for every input of that step."""

    def __init__(self, world) -> None:
        self.world = world
        self.calls: list[dict] = []
        self.answers: dict = {}
        self.step_answers: dict = {}

    def key_for_size(self, hw) -> str | None:
        return self.world.key_for_size(hw) or example_for_size(hw)

    def _marker(self) -> str | None:
        path = Path(self.world.ctx.settings.value("paths.busy_dir")) / "portraits"
        try:
            return path.read_text().strip()
        except OSError:
            return None

    def __call__(self, url: str, body: dict, headers: dict) -> dict:
        backend = "cloud" if url.startswith("https://openrouter.ai/") else "local"
        images = _images(body)
        keys = [self.key_for_size(W.image_size(i)) for i in images]
        key = keys[0] if keys else None
        is_image = "modalities" in body
        step = "enhance" if is_image else body["response_format"]["json_schema"]["name"]
        note = None
        if step == "note_kind":
            note = _text(body).split("\n", 1)[0].strip()
            key = note
        model = body.get("model")
        cost = 0.0
        if backend == "cloud":
            table = self.world.ctx.settings.value("models.cloud.prices")
            cost = float(table[model]["max_usd_per_call"])
        self.calls.append({"backend": backend, "step": step, "key": key, "keys": keys,
                           "note": note, "model": model, "cost": cost,
                           "marker": self._marker()})
        self.world.clock.advance(CLOUD_SECONDS if backend == "cloud" else LOCAL_SECONDS)
        if is_image:
            with Image.open(io.BytesIO(images[0])) as im:
                a = np.asarray(im.convert("RGB"))
            big = cv2.resize(a, (a.shape[1] * 2, a.shape[0] * 2), interpolation=cv2.INTER_CUBIC)
            url_png = "data:image/png;base64," + base64.b64encode(png_bytes(big)).decode()
            message = {"role": "assistant", "content": "",
                       "images": [{"type": "image_url", "image_url": {"url": url_png}}]}
            return {"choices": [{"message": message}], "usage": {"cost": cost}}
        lookup = frozenset(keys) if step == "same_photo" else key
        answer = self.answers.get((backend, step, lookup))
        if answer is None:
            answer = self.step_answers.get((backend, step))
        if answer is None:
            answer = self._default(step, key, keys)
        out = {"choices": [{"message": {"role": "assistant", "content": json.dumps(answer)}}]}
        if backend == "cloud":
            out["usage"] = {"cost": cost}
        return out

    def _default(self, step: str, key, keys) -> dict:
        if step == "precheck":
            return self.precheck_answer(key)
        if step == "draft_check":
            return W.draft_answer()
        if step == "same_photo":
            photos = {self.world.copies[k].photo if k in self.world.copies else k for k in keys}
            verdict = "same" if len(photos) == 1 else "different"
            return {"verdict": verdict, "evidence": ["F-28 stand-in"],
                    "differences_that_survive_copying": []}
        if step == "note_kind":
            return {"kind": "restoration", "summary": "F-28 stand-in"}
        raise AssertionError(f"F-28 model server: no answer for step {step}")

    def precheck_answer(self, key) -> dict:
        if key in EXAMPLE_FACTS:
            f = EXAMPLE_FACTS[key]
            box = [f["box"][0] / f["w"], f["box"][1] / f["h"],
                   f["box"][2] / f["w"], f["box"][3] / f["h"]]
            extra = {}
        elif key in self.world.copies:
            c = self.world.copies[key]
            box = c.spec.face_frac or [c.box[0] / c.w, c.box[1] / c.h,
                                       c.box[2] / c.w, c.box[3] / c.h]
            extra = dict(c.spec.precheck)
        else:
            raise AssertionError(f"F-28 model server: a pre-check of an unknown picture ({key})")
        answer = {
            "one_person": True, "face_fully_visible": True,
            "face_box": [round(float(v), 4) for v in box],
            "caption_text": None, "caption_names": None, "damage": "light",
            "medium": "photograph", "printed_dot_pattern": False, "estimated_age": 45,
            "age_range": [40, 50], "verdict": "pass", "reasons": [],
        }
        answer.update(extra)
        return answer

    # -- reading what was asked ----------------------------------------------------------------

    def of(self, backend: str | None = None, step: str | None = None) -> list[dict]:
        return [c for c in self.calls
                if (backend is None or c["backend"] == backend)
                and (step is None or c["step"] == step)]


class ModelHttp:
    """The world's HTTP port, with the two model servers' POSTs answered by a `ModelServer`."""

    def __init__(self, inner, server: ModelServer, local_endpoint: str) -> None:
        self._inner = inner
        self._server = server
        self._local = local_endpoint.rstrip("/") + "/"

    def post_json(self, url, body, *, headers=None, **kw):
        if url.startswith(self._local) or url.startswith("https://openrouter.ai/"):
            return self._server(url, json.loads(json.dumps(body)), dict(headers or {}))
        return self._inner.post_json(url, body, headers=headers, **kw)

    def __getattr__(self, name):
        return getattr(self._inner, name)


# --- the world for a trial ------------------------------------------------------------------


def _path_overrides(tmp_path: Path) -> dict:
    """The paths F-23's `build` sets, so a second `load_settings` keeps them."""
    return {
        "paths.db": str(tmp_path / "db" / "portraits.db"),
        "paths.archive_root": str(tmp_path / "archive"),
        "paths.work_dir": str(tmp_path / "work"),
        "paths.models_dir": str(tmp_path / "models"),
        "paths.busy_dir": str(tmp_path / "run" / "busy.d"),
        "paths.call_marker": str(tmp_path / "run" / "call-on"),
        "models.comfyui.endpoint": W.COMFY,
    }


def configure(world, tmp_path: Path, monkeypatch, *, cloud: bool = False, overrides=None,
              price=None):
    """(Re)load the world's settings with the test's paths, `cloud`, `overrides` and `price`
    (see `prices`), and give it a fresh F-17 client (as a restart with new settings would)."""
    from portraits.config import load_settings, read_env
    from portraits.models.client import make_model_client

    ov = {**_path_overrides(tmp_path), **(overrides or {})}
    if price is not None:
        ov["models.cloud.prices"] = prices(world.ctx.settings, **price)
    env_file = tmp_path / "secrets.env"
    lines = [f"USER_AGENT_CONTACT={CONTACT}"]
    if cloud:
        lines.append(f"OPENROUTER_API_KEY={fake_openrouter_key()}")
        ov["models.cloud.enabled"] = True
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    env_file.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    world.ctx.settings = load_settings(overrides=ov)
    world.ctx.env = read_env(env_file)
    world.ctx.models = make_model_client(world.ctx)


def trial_world(tmp_path: Path, monkeypatch, teachers, *, cloud: bool = False, overrides=None,
                price=None):
    """F-23's world for `teachers`, with F-17's real client over the model servers.

    With `cloud`, the secrets file holds a fake OpenRouter key and `models.cloud.enabled` is on.
    `overrides` are more settings (budgets, prices). The marker folder `run/busy.d/` exists.
    Returns the world, with `.mserver` (the `ModelServer`) and `.busy` (the marker folder)."""
    world = W.build(tmp_path, monkeypatch, list(teachers))

    import portraits.restore.matte as matte_mod

    monkeypatch.setattr(matte_mod, "Matter", lambda *a, **k: ExampleAwareMatter(world))

    busy = tmp_path / "run" / "busy.d"
    busy.mkdir(parents=True, exist_ok=True)
    server = ModelServer(world)
    world.ctx.http = ModelHttp(world.ctx.http, server,
                               world.ctx.settings.value("models.local.endpoint"))
    world.mserver = server
    world.busy = busy
    configure(world, tmp_path, monkeypatch, cloud=cloud, overrides=overrides, price=price)
    return world


def prices(settings, **per_kind: float) -> dict:
    """`models.cloud.prices` with each kind's `max_usd_per_call` set: `image`, `check` (every
    check model). The model server bills each call at its price, so a cap is reached exactly."""
    s = settings
    image = s.value("models.cloud.image_model")
    out = {}
    for model in s.value("models.cloud.prices"):
        kind = "image" if model == image else "check"
        out[model] = {"max_usd_per_call": float(per_kind.get(kind, 0.01))}
    return out


def add_survey_run(db, report: dict) -> int:
    """A `runs` row of kind `survey` holding `report`, as F-38 keeps it."""
    cur = db.execute(
        "INSERT INTO runs (kind, started, ended, counts, report) VALUES ('survey', ?, ?, '{}', ?)",
        ("2026-12-08T04:00:00.000000Z", "2026-12-08T04:10:00.000000Z", json.dumps(report)),
    )
    db.commit()
    return cur.lastrowid


def teacher(teacher_id: str, *photos, born=1850, died=1930):
    """A `TeacherSpec` whose photographs are `(key, {copy spec fields})` or a `PhotoSpec`."""
    specs = []
    for p in photos:
        if isinstance(p, W.PhotoSpec):
            specs.append(p)
        else:
            key, fields = p
            size = fields.pop("size", None)
            specs.append(W.PhotoSpec(key, [W.CopySpec(key, **fields)], size=size))
    name = teacher_id.replace("-", " ").title()
    return W.TeacherSpec(teacher_id, name, born, died, photos=specs)


def survey_report(world, curation: dict | None = None) -> dict:
    """F-38's report (as its `runs` row keeps it) for the world's teachers, built from what the
    world's sources find, with `curation` added when given."""
    import itertools

    from portraits.pipeline.survey import FOUND_FIELDS

    teachers, pairs = [], {}
    for tid, spec in world.teachers.items():
        found = []
        for source in sorted(world.found.get(tid, {})):
            for c in world.found[tid][source]:
                found.append({f: getattr(c, f, None) for f in FOUND_FIELDS})
        teachers.append({"teacher_id": tid, "name": spec.name, "found": found})
        cands = [{"source": f["source"], "source_id": f["source_id"]} for f in found
                 if f["verdict"] in ("tier1", "tier2")]
        if len(cands) >= 2:
            pairs[tid] = [list(p) for p in itertools.combinations(cands, 2)]
    report = {
        "run_id": 1, "sources": ["commons", "loc", "wellcome"], "teachers": teachers,
        "counts": {}, "by_source": {},
        "no_candidate": [t["teacher_id"] for t in teachers if not t["found"]], "pairs": pairs,
    }
    if curation is not None:
        report["curation"] = curation
    return report


def mark(world, key: str, case: str, expected: str | None = None) -> dict:
    c = world.copies[key]
    return {"source": c.spec.source, "source_id": c.source_id, "case": case,
            "expected": expected}


def pair(world, a: str, b: str, expected: str) -> dict:
    ca, cb = world.copies[a], world.copies[b]
    return {"a": {"source": ca.spec.source, "source_id": ca.source_id},
            "b": {"source": cb.spec.source, "source_id": cb.source_id}, "expected": expected}


def label_keys(world, result: dict) -> dict[str, str]:
    """Each result item's label -> its copy key (or the example's id)."""
    by_sid = {c.source_id: k for k, c in world.copies.items()}
    out = {}
    for item in result["items"]:
        if item["is_example"]:
            out[item["label"]] = item["teacher_id"]
        else:
            out[item["label"]] = by_sid[item["source_id"]]
    return out


# --- reading the trial's records ------------------------------------------------------------


def trial_dir(world, trial_run_id) -> Path:
    return world.store.root / "trial" / str(trial_run_id)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def counts(db) -> dict[str, int]:
    return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in OTHER_TABLES}


def archive_files(world) -> list[str]:
    root = world.store.root
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def rows(db, sql: str, params=()) -> list[dict]:
    cur = db.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def spend(db, budget: str | None = None) -> float:
    if budget is None:
        row = db.execute("SELECT COALESCE(SUM(dollars), 0) FROM spend").fetchone()
    else:
        row = db.execute(
            "SELECT COALESCE(SUM(dollars), 0) FROM spend WHERE budget = ?", (budget,)
        ).fetchone()
    return float(row[0])


def budgets_used(db) -> set[str]:
    return {r[0] for r in db.execute("SELECT DISTINCT budget FROM spend")}


def write_marker(path: Path, pid: int) -> Path:
    path.write_text(f"{pid}\n", encoding="utf-8")
    return path


def own_pid() -> str:
    return str(os.getpid())


def run_cli(ctx, capsys, *args: str) -> tuple[int, dict]:
    """`portraits trial <args> --json` in this process with `ctx`: (exit code, the answer)."""
    from portraits.cli.__main__ import main

    capsys.readouterr()
    code = main(["trial", *args, "--json"], ctx_factory=lambda: ctx)
    out = capsys.readouterr().out.strip().splitlines()
    return code, json.loads(out[-1]) if out else {}


def run_cli_captured(ctx, *args: str) -> tuple[int, dict]:
    """As `run_cli`, without pytest's capsys (for a module-scoped fixture)."""
    import contextlib

    from portraits.cli.__main__ import main

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(["trial", *args, "--json"], ctx_factory=lambda: ctx)
    lines = out.getvalue().strip().splitlines()
    return code, json.loads(lines[-1]) if lines else {}


def ns(**kw) -> SimpleNamespace:
    return SimpleNamespace(**kw)
