"""Batch D5's test helpers: pictures made in code, model stand-ins, a spy on publishing, and the
worlds (F-11's, F-23's through F-45's and F-48's helpers, all read-only).

Nothing here is product code, and nothing is recorded: see this folder's README. Loaded by D5's
regression tests by file path, under the module name `d5_helpers`.

- `f11()`, `f45()`, `f48()`, `f23()`: the earlier cards' helpers, loaded under the names they
  expect (`f11_world`, `f45_helpers`, `f48_helpers`, `f23_world`).
- Pictures: `gradient(w, h)` (an RGB uint8 picture with no two equal columns or rows),
  `jpeg_with_orientation(rgb, orientation)` (a JPEG whose EXIF orientation tag is set),
  `png(a)`, `rgba_png(w, h, alpha)`, `png16(w, h, value)` (a 16-bit grey PNG, mode `I;16`),
  `bmp(a)`, `gif(a)`, `webp(a)`, `C3_JP2` (C3's `tiny.jp2`, read in place).
- `force_unclear(monkeypatch)`: F-42's pair comparison (`portraits.imaging.same_photo._compare`)
  answers "unclear" for every pair, so `group_by_photograph` asks its resolver about each pair.
- `SamePhotoModels(inner)`: answers the `same_photo` step "different" (kept in `.same`) and
  hands every other step to `inner`.
- `CostModels(ctx, inner, costs)`: hands each request to `inner`; for a step in `costs` it books
  that many dollars as a cloud call does (F-17's `record_spend`, with the request's `run_id`,
  `teacher_id` and budget) and returns the answer with `cost_usd` set and `backend` `cloud`.
- `spy_publish(monkeypatch)`: wraps F-24's `publish_portrait` wherever the pipeline modules hold
  it; each call is kept as `{"draft": <the Draft>, "row": <the new portraits row, as a dict,
  read right after publishing>}`.
- `f11_rig(tmp_path, monkeypatch, overrides=None)`: F-11's world (fake sources, the image server,
  F-06's real client, the stub model client answering `same_photo`, an in-memory database with
  one teacher), as `(ctx, server, stub, teacher)`.
- `request_world(tmp_path, monkeypatch, teachers)`: F-23's stub world with F-45's fake sources
  (`fetch_by_id` from `f45_helpers.LINKS`), the models `SamePhotoModels(NoteModels(stub))`, and
  `ctx.run_id` set to F-23's `RUN_ID` (as the run sets it on the context it hands a job).
- `make_copy(world, key)`: F-11's `Copy` of the F-23 world's copy `key`, built by hand.
"""

from __future__ import annotations

import dataclasses
import importlib
import importlib.util
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
F11_WORLD = REPO / "tests" / "fixtures" / "f11" / "world.py"
F45_HELPERS = REPO / "tests" / "fixtures" / "f45" / "f45_helpers.py"
F48_HELPERS = REPO / "tests" / "fixtures" / "f48" / "f48_helpers.py"
C3_JP2 = REPO / "tests" / "fixtures" / "c3" / "tiny.jp2"

TID = "charles-fillmore"
SAME_PHOTO_ANSWER = {
    "verdict": "different",
    "evidence": ["D5 stub: two different sittings"],
    "differences_that_survive_copying": ["D5 stub: a different pose"],
}


def load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def f11():
    return load("f11_world", F11_WORLD)


def f45():
    return load("f45_helpers", F45_HELPERS)


def f48():
    return load("f48_helpers", F48_HELPERS)


def f23():
    return f45().f23()


# --- pictures ------------------------------------------------------------------------------


def gradient(w: int, h: int) -> np.ndarray:
    """RGB uint8, h x w: red rises left to right, green top to bottom (no two equal columns
    or rows), so a turned picture can't pass for the upright one."""
    x = np.linspace(20, 235, w, dtype=np.float32)[None, :].repeat(h, 0)
    y = np.linspace(30, 225, h, dtype=np.float32)[:, None].repeat(w, 1)
    return np.dstack([x, y, np.full((h, w), 90, np.float32)]).round().astype(np.uint8)


def _save(im: Image.Image, fmt: str, **kw: Any) -> bytes:
    buf = io.BytesIO()
    im.save(buf, fmt, **kw)
    return buf.getvalue()


def _image(a: np.ndarray) -> Image.Image:
    a = np.ascontiguousarray(a)
    return Image.fromarray(a, "L" if a.ndim == 2 else "RGB")


def jpeg_with_orientation(rgb: np.ndarray, orientation: int = 6) -> bytes:
    """A JPEG of `rgb` as stored, with EXIF orientation `orientation` (6: shown turned 90
    degrees clockwise, so a w x h picture displays h wide and w tall)."""
    exif = Image.Exif()
    exif[0x0112] = orientation
    return _save(_image(rgb), "JPEG", quality=95, exif=exif.tobytes())


def png(a: np.ndarray) -> bytes:
    return _save(_image(a), "PNG")


def rgba_png(w: int, h: int, alpha: int, rgb: tuple[int, int, int] = (0, 0, 0)) -> bytes:
    a = np.zeros((h, w, 4), np.uint8)
    a[..., :3] = rgb
    a[..., 3] = alpha
    return _save(Image.fromarray(a, "RGBA"), "PNG")


def png16(w: int, h: int, value: int) -> bytes:
    """A 16-bit grey PNG (Pillow mode `I;16`), every pixel `value` (0..65535)."""
    im = Image.fromarray(np.full((h, w), value, np.uint16))
    assert im.mode == "I;16", im.mode
    return _save(im, "PNG")


def bmp(a: np.ndarray) -> bytes:
    return _save(_image(a), "BMP")


def gif(a: np.ndarray) -> bytes:
    return _save(_image(a), "GIF")


def webp(a: np.ndarray) -> bytes:
    return _save(_image(a), "WEBP", lossless=True)


def as_rgb(a: np.ndarray) -> np.ndarray:
    """A decoded preview (grey H x W or RGB H x W x 3) as RGB, for comparing values."""
    a = np.asarray(a)
    return np.repeat(a[..., None], 3, axis=2) if a.ndim == 2 else a[..., :3]


# --- model stand-ins -----------------------------------------------------------------------


def force_unclear(monkeypatch: Any) -> None:
    """Every pair F-42 compares is "unclear", so the resolver (and so `same_photo`) is asked."""
    import portraits.imaging.same_photo as sp

    def unclear(fp_a, fp_b, feats_a, feats_b, settings):
        return sp.Comparison("unclear", 20, (fp_a ^ fp_b).bit_count())

    monkeypatch.setattr(sp, "_compare", unclear)


class SamePhotoModels:
    """`same_photo` answered "different" (each request kept in `.same`); the rest to `inner`."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.same: list[Any] = []

    def call_json(self, request: Any) -> Any:
        if request.step == "same_photo":
            from portraits.models.client import ModelAnswer

            self.same.append(request)
            return ModelAnswer(parsed=json.loads(json.dumps(SAME_PHOTO_ANSWER)),
                               raw_text=json.dumps(SAME_PHOTO_ANSWER), backend="stub",
                               model="stub")
        return self.inner.call_json(request)

    def call_image(self, request: Any) -> Any:
        return self.inner.call_image(request)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


class CostModels:
    """Each request to `inner`; a step in `costs` is booked and priced as a cloud call."""

    def __init__(self, ctx: Any, inner: Any, costs: dict[str, float]) -> None:
        self.ctx = ctx
        self.inner = inner
        self.costs = dict(costs)
        self.booked: list[tuple[str, float]] = []

    def _priced(self, request: Any, answer: Any) -> Any:
        cost = self.costs.get(request.step)
        if cost is None:
            return answer
        from portraits.models.ledger import record_spend

        record_spend(self.ctx.db, run_id=request.run_id, teacher_id=request.teacher_id,
                     step=request.step, model="d5-cloud-stub", dollars=cost, estimated=False,
                     budget=request.budget, at=self.ctx.clock.now())
        self.booked.append((request.step, cost))
        return dataclasses.replace(answer, cost_usd=cost, backend="cloud")

    def call_json(self, request: Any) -> Any:
        return self._priced(request, self.inner.call_json(request))

    def call_image(self, request: Any) -> Any:
        return self._priced(request, self.inner.call_image(request))

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


# --- publishing ----------------------------------------------------------------------------

PIPELINE_MODULES = ("portraits.pipeline.portrait", "portraits.pipeline.teacher",
                    "portraits.pipeline.requests")


def spy_publish(monkeypatch: Any) -> list[dict]:
    portrait_mod = importlib.import_module("portraits.pipeline.portrait")
    real = portrait_mod.publish_portrait
    calls: list[dict] = []

    def publish(ctx, draft, *args, **kwargs):
        out = real(ctx, draft, *args, **kwargs)
        row = ctx.db.execute("SELECT * FROM portraits WHERE portrait_id = ?",
                             (out.portrait_id,)).fetchone()
        calls.append({"draft": draft, "row": dict(row), "portrait_id": out.portrait_id})
        return out

    for name in PIPELINE_MODULES:
        module = importlib.import_module(name)
        if getattr(module, "publish_portrait", None) is real:
            monkeypatch.setattr(module, "publish_portrait", publish)
    return calls


# --- F-11's world ----------------------------------------------------------------------------


def f11_rig(tmp_path: Path, monkeypatch: Any, overrides: dict | None = None):
    """F-11's world for one test: `(ctx, server, stub, teacher)`; see the module docstring."""
    from portraits.config import Env, load_settings
    from portraits.context import FakeClock, make_test_ctx
    from portraits.db.store import open_test_db
    from portraits.files import temp_archive_store
    from portraits.models.stub import stub_model_client
    from portraits.net.client import make_http_client

    w = f11()
    w.reset()
    w.register_fakes(monkeypatch, tmp_path / "fake_sources", ["commons", "loc", "wellcome"])
    server = w.ImageServer()
    settings = load_settings(overrides or {})
    http = make_http_client(settings, Env.for_tests(), mode="live", transport=server,
                            clock=FakeClock(), cache_dir=tmp_path / "work" / "http-cache")
    stub = stub_model_client({"same_photo": [json.loads(json.dumps(SAME_PHOTO_ANSWER))]})
    db = open_test_db()
    teacher = SimpleNamespace(
        teacher_id=TID, name="Charles Fillmore", aliases=["Charles Sherlock Fillmore"],
        born=1854, died=1948, wikidata_qid="Q9900001101", lcnaf_id="n99900101",
        key_works=["Christian Healing"], notes=None,
    )
    db.execute(
        "INSERT INTO teachers (teacher_id, name, aliases, born, died, wikidata_qid, lcnaf_id,"
        " key_works) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (TID, teacher.name, json.dumps(teacher.aliases), teacher.born, teacher.died,
         teacher.wikidata_qid, teacher.lcnaf_id, json.dumps(teacher.key_works)),
    )
    db.commit()
    store = temp_archive_store(tmp_path)
    ctx = make_test_ctx(settings=settings, http=http, store=store, models=stub, db=db)
    return ctx, server, stub, teacher


def forget_f11() -> None:
    if "f11_world" in sys.modules:
        w = sys.modules["f11_world"]
        w.reset()
        w.forget_fakes()


# --- F-23's world, with F-45's sources --------------------------------------------------------


def request_world(tmp_path: Path, monkeypatch: Any, teachers: list) -> Any:
    W = f23()
    H = f45()
    world = W.build(tmp_path, monkeypatch, teachers)
    world.ctx.models = SamePhotoModels(H.NoteModels(world.models))
    H.install_sources(monkeypatch, tmp_path / "f45_sources", ["commons", "loc", "wellcome"])
    world.ctx.run_id = W.RUN_ID
    return world


def make_copy(world: Any, key: str) -> Any:
    from portraits.sources.candidates import Copy

    W = f23()
    c = world.copies[key]
    tier = W.LICENCES[c.spec.licence][2]
    return Copy(
        candidate_id=c.candidate_id, teacher_id=c.teacher_id, source=c.spec.source,
        source_id=c.source_id, matched_by=c.spec.matched_by, licence_tier=tier,
        width=c.w, height=c.h, file_url=c.file_url, preview_url=c.preview_url,
        preview_sha256=W.sha(c.preview), image=np.ascontiguousarray(c.rgb),
        best_known=c.spec.matched_by == "wikidata_p18",
    )


def forget_fakes() -> None:
    if "f45_helpers" in sys.modules:
        sys.modules["f45_helpers"].forget_fakes()
    if "f23_world" in sys.modules:
        sys.modules["f23_world"].forget_fakes()
