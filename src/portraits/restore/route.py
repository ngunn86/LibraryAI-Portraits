"""The enhance route (PIP-25, PIP-10): the local chain first, the edit fallback next, the cloud
last; every copy aligned and drift-checked (PIP-13), every cut-out BiRefNet's matte (PIP-03)."""

from __future__ import annotations

import base64
import hashlib
import io
import math
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
from PIL import Image

from portraits.db.cache import cache_key, get_cached, put_cached
from portraits.imaging.align import Alignment, EnhancedCopy, align_enhanced, local_drift, to_grey
from portraits.imaging.blend import map_mask_back
from portraits.imaging.checks import LimitResult
from portraits.imaging.crop import crop_transform, working_region
from portraits.imaging.descreen import descreen
from portraits.imaging.io import Picture, decode_image, model_image
from portraits.models.client import ModelAnswerInvalid, ModelRequestRefused, ModelUnavailable
from portraits.models.ledger import TimeBudgetReached, check_time, record_time
from portraits.restore.chain import _grey, _limits_in_frame, _to_region, run_chain
from portraits.restore.cloud_edit import ask_cloud
from portraits.restore.edit_fallback import EditFallbackUnavailable, edit_locally, workflow_tag

ROUTES = ("local_chain", "edit_fallback", "cloud_edit")
DAMAGE = {"none": 0, "light": 1, "heavy": 2}
PROMPT_FILE = Path(__file__).resolve().parents[1] / "models" / "prompts" / "enhance.md"
STEP = "enhance"
# the local chain's steps run by onnxruntime (the rest of the chain is CPU work)
_ONNX_CHAIN_STEPS = ("upscale", "matte", "matte_original")
# time-ledger backends (RUN-15): `local` is the worker card's time; `cpu` isn't counted against it
CARD, CPU = "local", "cpu"
_CPU_PROVIDER = "CPUExecutionProvider"
# the cloud refusing or failing the request: "the cloud can't be used" for this attempt. A
# spend cap (CapReached) isn't one: it propagates, as TimeBudgetReached does, so the run stops
# cleanly (RUN-04, Neon R2-6)
_CLOUD_FAILURES = (ModelUnavailable, ModelRequestRefused, ModelAnswerInvalid)


@dataclass(frozen=True)
class CopyOptions:
    """`attempt` (0 the first draft, 1+ a remake), a library `try_again` `note`, the pre-check's
    `damage` (none, light, heavy), for the trial a `force_route` (one of ROUTES), and on a remake
    the `previous_route` that made the failed draft (one of ROUTES, or None)."""

    attempt: int = 0
    note: str | None = None
    damage: str = "none"
    force_route: str | None = None
    previous_route: str | None = None


@dataclass(frozen=True, eq=False)
class CopyOutcome:
    """The copy made for one original and attempt, and its record (PIP-13). `enhanced` is set
    only when `used`; `enhanced_png` is kept even when not used; `mask` is in the original's
    frame. `tried` says what each earlier route gave; `cached` is a step-cache hit."""

    route: str
    used: bool
    reason: str | None
    enhanced: EnhancedCopy | None
    enhanced_png: bytes | None
    mask: np.ndarray | None
    mask_png: bytes | None
    limits: LimitResult | None
    alignment: float | None
    drift: float | None
    models: dict
    image_family: str | None
    prompt_version: str | None
    note: str | None
    seed: int | None
    attempt: int
    seconds: float
    cost_usd: float
    tried: tuple[str, ...] = ()
    cached: bool = False
    # the copy's full alignment, kept so a cached outcome can rebuild `enhanced`
    _alignment: Alignment | None = field(default=None, repr=False)


# --- the prompt -----------------------------------------------------------------------------


def load_prompt() -> tuple[str, str]:
    """(version, text to send): `enhance.md`'s version from its heading, and its body
    after the first `---` line (the lines above it are notes for the sender)."""
    raw = PROMPT_FILE.read_text(encoding="utf-8")
    heading = raw.splitlines()[0]
    version = next((w for w in heading.split() if w[:1] == "v" and w[1:].isdigit()), "v1")
    body = raw.split("\n---\n", 1)[1] if "\n---\n" in raw else raw
    return version, body.strip()


def prompt_text(note: str | None) -> str:
    """The prompt, with any `try_again` note added after it."""
    _, body = load_prompt()
    if not note:
        return body
    return (
        f"{body}\n\nA reviewer asked for another try, with this note (follow it within the "
        f"rules above): {note.strip()}"
    )


def seed_for(sha256: str, attempt: int) -> int:
    """The edit fallback's seed: fixed for an original and attempt, different per attempt."""
    digest = hashlib.sha256(f"{sha256}:{int(attempt)}".encode()).digest()
    return int.from_bytes(digest[:4], "big")


# --- small helpers --------------------------------------------------------------------------


def _png(a: np.ndarray, mode: str) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(a), mode).save(buf, format="PNG")
    return buf.getvalue()


def _to8(a: np.ndarray) -> np.ndarray:
    return np.clip(np.round(np.asarray(a, np.float32) * 255), 0, 255).astype(np.uint8)


def _decode(data: bytes, settings) -> np.ndarray:
    """An image's bytes as H x W x 3 float32 RGB 0..1."""
    pic = decode_image(data, settings.value("max_decode_megapixels"))
    return pic.rgb.astype(np.float32) / 255


def _mask_files(mask: np.ndarray) -> tuple[np.ndarray, bytes]:
    """The mask as `mask.png` (8-bit grey, white the person) and as read back from it."""
    m8 = _to8(mask)
    return m8.astype(np.float32) / 255, _png(m8, "L")


def _model_name(settings, key: str) -> str:
    """A model file's name, with the start of its SHA-256 when settings give one."""
    name = Path(str(settings.value(f"{key}.file"))).name
    sha = settings.value(f"{key}.sha256")
    return f"{name}@{str(sha)[:12]}" if sha else name


def onnx_on_card(settings) -> bool:
    """Whether onnxruntime (Real-ESRGAN, BiRefNet) is set to the worker card: any provider in
    `restore.providers` other than the CPU's (RUN-15)."""
    return any(str(p) != _CPU_PROVIDER for p in settings.value("restore.providers") or ())


class _Timer:
    """Each step's seconds on `ctx.clock`, written to the time ledger (RUN-15) as its own row:
    `cpu` unless the step ran on the worker card."""

    def __init__(self, ctx, original) -> None:
        self.ctx, self.original = ctx, original
        self.total = 0.0

    def add(
        self, step: str, seconds: float, *, model: str | None = None, backend: str = CPU
    ) -> None:
        seconds = max(float(seconds), 0.0)
        record_time(
            self.ctx.db,
            run_id=self.original.run_id,
            teacher_id=self.original.teacher_id,
            step=f"{STEP}.{step}",
            backend=backend,
            model=model,
            seconds=seconds,
            at=self.ctx.clock.now(),
        )
        self.total += seconds

    @contextmanager
    def step(self, name: str, *, model: str | None = None, backend: str = CPU):
        start = self.ctx.clock.now()
        try:
            yield
        finally:
            seconds = (self.ctx.clock.now() - start).total_seconds()
            self.add(name, seconds, model=model, backend=backend)


@dataclass
class _Prepared:
    """The descreened working region (what copies are aligned to) and the PNG the edit routes
    are sent (PIP-22)."""

    region: object
    descreened: np.ndarray
    cell: float
    box: list[float]
    png: bytes


# --- one make_copy --------------------------------------------------------------------------


class _Run:
    def __init__(self, ctx, original, opts: CopyOptions, upscaler, matter) -> None:
        self.ctx, self.settings = ctx, ctx.settings
        self.original, self.opts = original, opts
        self._upscaler, self._matter = upscaler, matter
        self.timer = _Timer(ctx, original)
        self.cost = 0.0
        self.tried: list[str] = []
        self.skipped = False  # a route was off or unavailable: the outcome isn't cached
        self._prep: _Prepared | None = None
        self.version, _ = load_prompt()
        self.workflow = workflow_tag()  # read now, so an edited workflow changes the keys
        self.matte_name = _model_name(self.settings, "restore.matte")
        self.onnx_backend = CARD if onnx_on_card(self.settings) else CPU

    def need_card(self, what: str) -> None:
        """Before worker-card work: the run's checks (a stop, a call; F-25), then refuse it once
        the run has used its night's time (RUN-15)."""
        # looked up on the type, so a port answering every name (tests' RefusingPort) isn't called
        if callable(getattr(type(self.ctx.models), "checkpoint", None)):
            self.ctx.models.checkpoint()
        run_id = self.original.run_id
        if run_id is None:
            return
        verdict = check_time(self.ctx.db, self.settings, run_id=run_id)
        if verdict.over:
            raise TimeBudgetReached(
                f"run {run_id} has used {verdict.used_s:.0f} s of its {verdict.limit_s:.0f} s "
                f"on the worker card (worker_card.max_minutes_per_night); {what} not run"
            )

    # -- the models, built only when needed ---------------------------------------------------

    def upscaler(self):
        if self._upscaler is None:
            from portraits.restore.upscale import Upscaler

            self._upscaler = Upscaler(self.settings.value("restore.upscaler.file"), self.settings)
        return self._upscaler

    def matter(self):
        if self._matter is None:
            from portraits.restore.matte import Matter

            self._matter = Matter(self.settings.value("restore.matte.file"), self.settings)
        return self._matter

    # -- the outcome --------------------------------------------------------------------------

    def outcome(self, route: str, **kw) -> CopyOutcome:
        base = {
            "route": route,
            "used": False,
            "reason": None,
            "enhanced": None,
            "enhanced_png": None,
            "mask": None,
            "mask_png": None,
            "limits": None,
            "alignment": None,
            "drift": None,
            "models": {},
            "image_family": None,
            "prompt_version": None,
            "note": None,
            "seed": None,
            "attempt": int(self.opts.attempt),
        }
        base.update(kw)
        return CopyOutcome(
            **base, seconds=self.timer.total, cost_usd=self.cost, tried=tuple(self.tried)
        )

    # -- route 1: the local chain -------------------------------------------------------------

    def chain(self) -> CopyOutcome:
        o = self.original
        up_name = _model_name(self.settings, "restore.upscaler")
        if self.onnx_backend == CARD:
            self.need_card("the local chain")
        result = run_chain(
            o.rgb,
            o.face,
            self.settings,
            upscaler=self.upscaler(),
            matter=self.matter(),
            clock=self.ctx.clock,
        )
        for step, seconds in result.seconds.items():
            model = up_name if step == "upscale" else None
            if step in ("matte", "matte_original"):
                model = self.matte_name
            backend = self.onnx_backend if step in _ONNX_CHAIN_STEPS else CPU
            self.timer.add(f"chain.{step}", seconds, model=model, backend=backend)
        with self.timer.step("files"):
            copy = result.copy  # used or not, kept for the record (PIP-13)
            png = _png(_to8(copy.rgb), "RGB") if copy is not None else None
            mask, mask_png = _mask_files(result.mask)
            enhanced = None
            if result.used and copy is not None:
                rgb = np.asarray(Image.open(io.BytesIO(png)), np.float32) / 255
                enhanced = EnhancedCopy(rgb=rgb, alignment=copy.alignment)
        alignment = copy.alignment if copy is not None else None
        return self.outcome(
            "local_chain",
            used=result.used,
            reason=result.reason,
            enhanced=enhanced,
            enhanced_png=png,
            mask=mask,
            mask_png=mask_png,
            limits=result.limits,
            alignment=None if alignment is None else float(alignment.correlation),
            drift=result.drift_cells,
            models={"upscale": up_name, "cutout": self.matte_name},
            _alignment=alignment,
        )

    # -- routes 2 and 3: the generative copies ------------------------------------------------

    def prepared(self) -> _Prepared:
        """The working region (PIP-23), descreened as the chain does, and its model PNG."""
        if self._prep is None:
            o, s = self.original, self.settings
            recipe = s.recipe
            with self.timer.step("region"):
                transform = crop_transform(o.face, s)
                region = working_region(
                    _grey(o.rgb),
                    transform,
                    int(s.value("max_working_px")),
                    size_px=int(recipe["size_px"]),
                )
                cell = (
                    recipe["size_px"]
                    / recipe["dots_across"]
                    / float(transform[0, 0])
                    * region.scale
                )
                b = _to_region(np.reshape(o.face.box, (2, 2)), region)
                box = [b[0, 0], b[0, 1], b[1, 0], b[1, 1]]
            with self.timer.step("descreen"):
                descreened, _ = descreen(np.asarray(region.image, np.float32), cell, recipe)
                descreened = np.asarray(descreened, np.float32)
            with self.timer.step("model_image"):
                g8 = _to8(descreened)
                pic = Picture(rgb=np.dstack([g8, g8, g8]))
                png = model_image(pic, int(s.value("max_model_image_px")))
            self._prep = _Prepared(region, descreened, cell, box, png)
        return self._prep

    def check_copy(
        self, data: bytes, route: str, *, decoded: np.ndarray | None = None, **record
    ) -> CopyOutcome:
        """Align, drift-check and matte a generative copy (PIP-13, PIP-03, PIP-19); `decoded`
        is `data` already read, when the caller has read it."""
        prep, recipe = self.prepared(), self.settings.recipe
        copy = decoded
        if copy is None:
            try:
                with self.timer.step("decode"):
                    copy = _decode(data, self.settings)
            except (OSError, ValueError) as e:
                reason = f"the {route} copy couldn't be read ({type(e).__name__})"
                return self.outcome(route, reason=reason, enhanced_png=bytes(data), **record)
        if self.onnx_backend == CARD:
            self.need_card("BiRefNet")
        with self.timer.step("matte", model=self.matte_name, backend=self.onnx_backend):
            matte = np.clip(np.asarray(self.matter().matte(copy), np.float32), 0, 1)
        with self.timer.step("align"):
            alignment = align_enhanced(prep.descreened, copy, recipe, figure_mask=matte)
        reason, drift = alignment.reason, None
        if not alignment.refused:
            with self.timer.step("drift"):
                drift = local_drift(
                    prep.descreened, to_grey(copy), alignment, prep.box, prep.cell, recipe
                )
            most = recipe["enhance_max_drift_cells"]
            if not math.isfinite(drift) or drift > most:
                reason = (
                    f"local drift {drift:.2f} dot cells is above enhance_max_drift_cells {most}"
                )
        common = {
            "enhanced_png": bytes(data),
            "alignment": float(alignment.correlation),
            "drift": drift,
            "_alignment": alignment,
            **record,
        }
        if reason is not None:
            return self.outcome(route, reason=reason, **common)
        shape = np.asarray(self.original.rgb).shape[:2]
        with self.timer.step("map_back"):
            back = map_mask_back(matte, alignment, prep.region, original_shape=shape)
            mask, mask_png = _mask_files(back)
        with self.timer.step("limits"):
            limits = _limits_in_frame(mask, self.original.face, self.settings)
        if not limits.ok:
            reason = f"the cut-out breaks PIP-19's limits: {', '.join(limits.failed)}"
        return self.outcome(
            route,
            used=limits.ok,
            reason=reason,
            enhanced=EnhancedCopy(rgb=copy, alignment=alignment) if limits.ok else None,
            mask=mask,
            mask_png=mask_png,
            limits=limits,
            **common,
        )

    def edit_fallback(self) -> CopyOutcome | None:
        s = self.settings
        if not s.value("restore.edit_fallback.enabled"):
            self.tried.append("edit_fallback: off (restore.edit_fallback.enabled)")
            self.skipped = True
            return None
        model = s.value("restore.edit_fallback.model")
        seed = seed_for(self.original.sha256, self.opts.attempt)
        # ComfyUI's answer is stored by itself: the same seeded call is never made twice, even
        # when the whole outcome isn't stored (a later route was off or unavailable)
        key = cache_key(
            [self.original.sha256],
            STEP,
            model,
            self.version,
            self.opts.note or None,
            self.opts.attempt,
            route=f"edit_fallback/{self.workflow}/seed:{seed}",
        )
        hit = get_cached(self.ctx.db, key)
        if hit is not None:
            data = base64.b64decode(hit["image"])
        else:
            self.need_card("the edit fallback (ComfyUI)")
            png = self.prepared().png
            start = self.ctx.clock.now()
            try:
                data = edit_locally(self.ctx, png, prompt=prompt_text(self.opts.note), seed=seed)
            except EditFallbackUnavailable as e:
                self.tried.append(f"edit_fallback: {e}")
                self.skipped = True
                return None
            finally:
                seconds = (self.ctx.clock.now() - start).total_seconds()
                self.timer.add("edit_fallback", seconds, model=model, backend=CARD)
        # read before it's stored: a cut-off transfer or an error page is neither used nor
        # stored, and the outcome isn't either, so the next run asks ComfyUI again (Neon R2-4)
        try:
            with self.timer.step("decode"):
                decoded = _decode(data, self.settings)
        except (OSError, ValueError) as e:
            why = f"ComfyUI's copy couldn't be read ({type(e).__name__})"
            self.tried.append(f"edit_fallback: {why}")
            self.skipped = True
            return None
        if hit is None:
            put_cached(self.ctx.db, key, {"image": base64.b64encode(data).decode("ascii")})
        return self.check_copy(
            data,
            "edit_fallback",
            decoded=decoded,
            models={"edit": model, "cutout": self.matte_name},
            image_family=s.value("models.families").get(model),
            prompt_version=self.version,
            note=self.opts.note or None,
            seed=seed,
        )

    def cloud_edit(self) -> CopyOutcome | None:
        s = self.settings
        if not s.value("models.cloud.enabled"):
            self.tried.append("cloud_edit: off (models.cloud.enabled)")
            self.skipped = True
            return None
        model = s.value("models.cloud.image_model")
        o = self.original
        try:
            answer = ask_cloud(
                self.ctx,
                self.prepared().png,
                prompt=prompt_text(self.opts.note),
                attempt=self.opts.attempt,
                prompt_version=self.version,
                note=self.opts.note or None,
                teacher_id=o.teacher_id,
                run_id=o.run_id,
            )
        except _CLOUD_FAILURES as e:
            self.tried.append(f"cloud_edit: {type(e).__name__}: {e}")
            self.skipped = True
            return None
        # the client booked the call's seconds and cost itself; they're counted, not re-booked
        self.timer.total += float(answer.seconds)
        self.cost += float(answer.cost_usd)
        return self.check_copy(
            answer.image,
            "cloud_edit",
            models={"edit": model, "cutout": self.matte_name},
            image_family=s.value("models.families").get(model),
            prompt_version=self.version,
            note=self.opts.note or None,
        )

    # -- the order ----------------------------------------------------------------------------

    def go(self) -> CopyOutcome:
        opts, s = self.opts, self.settings
        if opts.force_route is not None:
            return self.forced(opts.force_route)
        remake = opts.attempt >= 1
        threshold = int(s.value("restore.edit_fallback.damage_threshold"))
        edit_first = remake or bool(opts.note) or DAMAGE[opts.damage] >= threshold
        chain = None
        if not edit_first:
            chain = self.chain()
            if chain.limits is not None and chain.limits.ok:
                return chain
            failed = ", ".join(chain.limits.failed) if chain.limits else "no cut-out"
            self.tried.append(f"local_chain: the cut-out breaks PIP-19's limits ({failed})")
        refused: list[CopyOutcome] = []
        makers = {"edit_fallback": self.edit_fallback, "cloud_edit": self.cloud_edit}
        for name in _next_routes(opts, s):
            out = makers[name]()
            if out is None:
                continue
            if out.used:
                return replace(out, tried=tuple(self.tried))
            self.tried.append(f"{out.route}: {out.reason}")
            refused.append(out)
        if not remake:  # attempt 0: the local chain's result stands
            if chain is None:
                chain = self.chain()
            return replace(
                chain, seconds=self.timer.total, cost_usd=self.cost, tried=tuple(self.tried)
            )
        why = "; ".join(self.tried) or "no route is left"
        if refused:  # a copy was made but refused: keep it and its scores, unused
            last = refused[-1]
            return replace(
                last,
                reason=f"no fresh copy: {why}",
                seconds=self.timer.total,
                cost_usd=self.cost,
                tried=tuple(self.tried),
            )
        return self.outcome("none", reason=f"no fresh copy: {why}")

    def forced(self, route: str) -> CopyOutcome:
        """The trial's forced route: only that route, its result as it comes."""
        if route not in ROUTES:
            raise ValueError(f"force_route must be one of {ROUTES}, not {route!r}")
        if route == "local_chain":
            return self.chain()
        out = self.edit_fallback() if route == "edit_fallback" else self.cloud_edit()
        if out is None:
            return self.outcome("none", reason=f"no fresh copy: {'; '.join(self.tried)}")
        return replace(out, seconds=self.timer.total, cost_usd=self.cost)


def _previous(opts: CopyOptions) -> str | None:
    """The route that made the failed draft; it counts only on a remake."""
    return opts.previous_route if opts.attempt >= 1 else None


def _next_routes(opts: CopyOptions, settings) -> tuple[str, ...]:
    """The generative routes still open, in order: a remake never reruns the route that made the
    failed draft, or one before it (PIP-10). One exception (claude, Neon R2-15): a remake with a
    library note after an edit-fallback draft, with the cloud off, may use the edit fallback
    again, with the note and the attempt's own seed."""
    routes = ROUTES[1:]
    previous = _previous(opts)
    if previous == "edit_fallback" and opts.note and not settings.value("models.cloud.enabled"):
        return ("edit_fallback",)
    if previous in routes:
        routes = routes[routes.index(previous) + 1 :]
    return routes


# --- the step cache -------------------------------------------------------------------------


def _key(
    original, opts: CopyOptions, version: str, settings, workflow: str | None = None
) -> str:
    threshold = int(settings.value("restore.edit_fallback.damage_threshold"))
    order = "edit-first" if DAMAGE[opts.damage] >= threshold else "chain-first"
    if opts.force_route is not None:
        routes: tuple[str, ...] = (opts.force_route,)
    else:
        routes = (("local_chain",) if opts.attempt < 1 else ()) + _next_routes(opts, settings)
    # only the models of the routes these options can take (RUN-03): a route that's off is
    # left out too, since an outcome reached past a route that was off is never stored
    models = [f"cutout={_model_name(settings, 'restore.matte')}"]
    if "local_chain" in routes:
        models.append(f"upscale={_model_name(settings, 'restore.upscaler')}")
    if "edit_fallback" in routes and settings.value("restore.edit_fallback.enabled"):
        models.append(f"edit={settings.value('restore.edit_fallback.model')}")
    if "cloud_edit" in routes and settings.value("models.cloud.enabled"):
        models.append(f"cloud={settings.value('models.cloud.image_model')}")
    after = _previous(opts) or "-"
    workflow = workflow or workflow_tag()
    return cache_key(
        [original.sha256],
        STEP,
        "|".join(models),
        version,
        opts.note or None,
        opts.attempt,
        route=f"make_copy/{opts.force_route or 'auto'}/{order}/after:{after}/{workflow}",
    )


def _b64(data: bytes | None) -> str | None:
    return None if data is None else base64.b64encode(data).decode("ascii")


def _unb64(text: str | None) -> bytes | None:
    return None if text is None else base64.b64decode(text)


def _to_cache(out: CopyOutcome) -> dict:
    a = out._alignment
    return {
        "route": out.route,
        "used": out.used,
        "reason": out.reason,
        "enhanced_png": _b64(out.enhanced_png),
        "mask_png": _b64(out.mask_png),
        "limits": None
        if out.limits is None
        else {"ok": out.limits.ok, "failed": out.limits.failed, "measures": out.limits.measures},
        "alignment": None
        if a is None
        else {
            "matrix": None if a.matrix is None else np.asarray(a.matrix).tolist(),
            "correlation": float(a.correlation),
            "refused": a.refused,
            "reason": a.reason,
            "grey_shape": list(a.grey_shape),
        },
        "drift": out.drift,
        "models": out.models,
        "image_family": out.image_family,
        "prompt_version": out.prompt_version,
        "note": out.note,
        "seed": out.seed,
        "attempt": out.attempt,
        "tried": list(out.tried),
    }


def _from_cache(doc: dict, settings) -> CopyOutcome:
    a = doc["alignment"]
    alignment = None
    if a is not None:
        matrix = None if a["matrix"] is None else np.asarray(a["matrix"], np.float64)
        alignment = Alignment(
            matrix, a["correlation"], a["refused"], a["reason"], tuple(a["grey_shape"])
        )
    enhanced_png, mask_png = _unb64(doc["enhanced_png"]), _unb64(doc["mask_png"])
    enhanced = None
    if doc["used"] and enhanced_png is not None and alignment is not None:
        enhanced = EnhancedCopy(rgb=_decode(enhanced_png, settings), alignment=alignment)
    mask = None
    if mask_png is not None:
        mask = np.asarray(Image.open(io.BytesIO(mask_png)), np.float32) / 255
    lim = doc["limits"]
    return CopyOutcome(
        route=doc["route"],
        used=doc["used"],
        reason=doc["reason"],
        enhanced=enhanced,
        enhanced_png=enhanced_png,
        mask=mask,
        mask_png=mask_png,
        limits=None if lim is None else LimitResult(lim["ok"], lim["failed"], lim["measures"]),
        alignment=None if alignment is None else float(alignment.correlation),
        drift=doc["drift"],
        models=doc["models"],
        image_family=doc["image_family"],
        prompt_version=doc["prompt_version"],
        note=doc["note"],
        seed=doc["seed"],
        attempt=doc["attempt"],
        seconds=0.0,  # nothing ran this time
        cost_usd=0.0,
        tried=tuple(doc["tried"]),
        cached=True,
        _alignment=alignment,
    )


# --- the entry point ------------------------------------------------------------------------


def make_copy(ctx, original, opts: CopyOptions, *, upscaler=None, matter=None) -> CopyOutcome:
    """The enhanced copy and the cut-out for one original and attempt, by the fixed route.

    `original`: `rgb` (H x W x 3 uint8), `face`, `sha256`, `teacher_id`, `run_id`.
    `upscaler`, `matter`: F-56's adapters (built from settings when None, only if needed).
    A second call for the same original, attempt, note and previous route gives the stored
    outcome and runs nothing; an outcome reached after a route was off or unavailable isn't
    stored. A spend cap (`CapReached`) or the worker card's time (`TimeBudgetReached`) stops the
    work: it propagates, and nothing is stored.
    """
    if opts.damage not in DAMAGE:
        raise ValueError(f"damage must be one of {sorted(DAMAGE)}, not {opts.damage!r}")
    if opts.previous_route is not None and opts.previous_route not in ROUTES:
        raise ValueError(f"previous_route must be one of {ROUTES}, not {opts.previous_route!r}")
    run = _Run(ctx, original, opts, upscaler, matter)
    key = _key(original, opts, run.version, ctx.settings, run.workflow)
    hit = get_cached(ctx.db, key)
    if hit is not None:
        return _from_cache(hit, ctx.settings)
    out = run.go()
    if not run.skipped and out.route != "none":
        put_cached(ctx.db, key, _to_cache(out))
    return out
