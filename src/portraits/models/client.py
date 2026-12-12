"""The model client: one OpenAI-style client for the local llama-server and, if on, OpenRouter."""

from __future__ import annotations

import base64
import binascii
import io
import json
import math
import struct
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx
import jsonschema
import numpy as np
from PIL import Image, UnidentifiedImageError

from portraits.config import ConfigError
from portraits.db.cache import cache_key, get_cached, put_cached
from portraits.imaging.io import decode_image
from portraits.models.ledger import (
    CapReached,
    TimeBudgetReached,
    check_caps,
    check_time,
    record_spend,
    record_time,
)
from portraits.net.client import (
    HostNotAllowedError,
    HttpStatusError,
    NoRecordingError,
    check_endpoint_url,
)

__all__ = [
    "CapReached",
    "ImageAnswer",
    "ModelAnswer",
    "ModelAnswerInvalid",
    "ModelClient",
    "ModelRequest",
    "ModelRequestRefused",
    "ModelUnavailable",
    "TimeBudgetReached",
    "make_model_client",
]

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # PIP-22: every image sent is under 5 MB
CLOUD_HOST = "openrouter.ai"  # the only host the OpenRouter key is ever sent to
KEY_NAME = "OPENROUTER_API_KEY"
RETRY_WAIT_S = 2.0  # proposed: the wait before the n-th retry is n times this
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# keywords Anthropic's strict structured outputs refuse with HTTP 400 (with `minItems` above 1);
# left off the cloud's wire copy, and still checked locally against the full schema (Neon 4.5)
_STRICT_REFUSED = frozenset(
    {
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "minLength",
        "maxLength",
        "maxItems",
    }
)
_NAME_MAPS = frozenset({"properties", "patternProperties", "$defs", "definitions"})
_VALUES = frozenset({"enum", "const", "default", "examples"})  # data, never schemas
_RETRYABLE_4XX = frozenset({408, 429})


class ModelRequestRefused(Exception):
    """A request refused before anything was sent; the message names what was refused."""


class ModelAnswerInvalid(Exception):
    """Two answers in a row that weren't valid JSON for the step's schema; `.raw_text` is the
    second one's text."""

    def __init__(self, message: str, raw_text: str) -> None:
        super().__init__(message)
        self.raw_text = raw_text


class ModelUnavailable(Exception):
    """The model server didn't answer after the settings' retries."""


@dataclass(frozen=True)
class ModelRequest:
    step: str
    prompt_name: str
    prompt_version: str
    text: str
    schema: dict | None
    images: Sequence[bytes] = ()
    teacher_id: str | None = None
    run_id: int | None = None
    budget: str = "regular"
    attempt: int = 0
    note: str | None = None
    image_family: str | None = None
    model: str | None = None
    route: str | None = None  # None: the step's own route; "local": the local server (PIP-09)


@dataclass(frozen=True)
class ModelAnswer:
    parsed: Any
    raw_text: str
    backend: str
    model: str
    seconds: float = 0.0
    cost_usd: float = 0.0
    cost_estimated: bool = False
    cache_hit: bool = False


@dataclass(frozen=True)
class ImageAnswer:
    image: bytes = field(repr=False)
    backend: str
    model: str
    seconds: float = 0.0
    cost_usd: float = 0.0
    cost_estimated: bool = False


@dataclass(frozen=True)
class _Plan:
    """Where one request goes: its backend (`local` or `cloud`), model and URL."""

    backend: str
    model: str
    url: str


# --- checks before sending ------------------------------------------------------------------


def _check_endpoint(url: Any, name: str, *, loopback: bool) -> str:
    """The endpoint setting `name`, checked by net/client.py's own URL rules (SRC-01, IN-10):
    loopback for the local server; https on port 443 for the cloud, whose host must be
    openrouter.ai. Returns the URL; raises ConfigError naming the setting, never the URL's
    credentials or path (Neon R2-13)."""
    try:
        parsed = check_endpoint_url(str(url), loopback=loopback)
    except HostNotAllowedError as e:
        raise ConfigError(f"{name} is refused: {e}") from None
    if not loopback and parsed.host.lower() != CLOUD_HOST:
        raise ConfigError(f"{name} must be https://{CLOUD_HOST}/..., not {parsed.host}")
    return str(url)


def _check_image(index: int, data: Any, max_px: int) -> None:
    """PIP-22: an 8-bit PNG, at most `max_px` on its long side, under 5 MB."""
    where = f"image {index + 1}"
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ModelRequestRefused(f"{where} is not bytes; images are sent as PNG bytes")
    data = bytes(data)
    if len(data) >= MAX_IMAGE_BYTES:
        raise ModelRequestRefused(f"{where} is {len(data)} bytes; images must be under 5 MB")
    if not data.startswith(_PNG_SIGNATURE) or data[12:16] != b"IHDR" or len(data) < 29:
        raise ModelRequestRefused(f"{where} is not a PNG; only PNG images are sent")
    width, height, depth = struct.unpack(">IIB", data[16:25])
    if depth != 8:
        raise ModelRequestRefused(f"{where} is a {depth}-bit PNG; images must be 8-bit")
    if max(width, height) > max_px:
        raise ModelRequestRefused(
            f"{where} is {width} x {height} px; at most {max_px} px on the long side"
        )
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.format != "PNG":
                raise ModelRequestRefused(f"{where} is not a PNG; only PNG images are sent")
            img.load()
    except ModelRequestRefused:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as e:
        raise ModelRequestRefused(f"{where} is not a readable PNG ({type(e).__name__})") from None


def _check_run(request: Any) -> None:
    """A `regular` or `first_pass` cloud call needs its run: the night and per-teacher caps
    count by run (RUN-04), and without one only the month cap would apply."""
    if request.budget in ("regular", "first_pass") and request.run_id is None:
        raise ModelRequestRefused(
            f"step {request.step}: a {request.budget} cloud call needs its run_id, "
            "so the night and per-teacher caps can be checked"
        )


def _content_text(answer: Any) -> str:
    try:
        content = answer["choices"][0]["message"].get("content")
    except (KeyError, IndexError, TypeError, AttributeError):
        return ""
    if isinstance(content, list):  # some servers send content as parts
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content if isinstance(content, str) else ""


def _reported_cost(answer: Any) -> float | None:
    """`usage.cost` when it's a finite number at least 0; anything else counts as missing, so
    the call is booked at the estimate (Neon 4.3)."""
    try:
        cost = answer["usage"]["cost"]
    except (KeyError, TypeError):
        return None
    if isinstance(cost, bool) or not isinstance(cost, (int, float)):
        return None
    cost = float(cost)
    return cost if math.isfinite(cost) and cost >= 0 else None


def _wire_schema(schema: Any) -> Any:
    """A copy of `schema` without the keywords strict providers refuse; never changes it."""
    if isinstance(schema, list):
        return [_wire_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in _STRICT_REFUSED:
            continue
        if key == "minItems" and isinstance(value, int) and value > 1:
            continue
        if key in _VALUES:
            out[key] = value
        elif key in _NAME_MAPS and isinstance(value, dict):  # names, not keywords
            out[key] = {name: _wire_schema(sub) for name, sub in value.items()}
        else:
            out[key] = _wire_schema(value)
    return out


def _maybe_processed(error: Exception) -> bool:
    """Whether a failed try may still have been done (and billed) by the server: anything but
    a request that never left (a refused connection, a connect or pool timeout) or an HTTP
    error status (Neon 4.3). A dropped connection after sending, a read timeout or a 2xx
    without JSON all count."""
    return not isinstance(
        error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, HttpStatusError)
    )


def _before_sending(error: Exception) -> bool:
    """Whether a failed try failed before any byte left: the body or a header didn't encode (a
    TypeError, a UnicodeEncodeError, or a ValueError that isn't the answer's JSON or text
    failing to decode) or the URL can't be sent. Such a try is neither booked nor retried
    (Neon R2-11)."""
    if isinstance(error, (httpx.InvalidURL, httpx.UnsupportedProtocol, TypeError)):
        return True
    return isinstance(error, ValueError) and not isinstance(
        error, (json.JSONDecodeError, UnicodeDecodeError)
    )


@dataclass
class _Tally:
    """The seconds and cost of every try one call booked (Neon 4.3)."""

    seconds: float = 0.0
    cost: float = 0.0
    estimated: bool = False

    def add(self, seconds: float, cost: float, estimated: bool) -> None:
        self.seconds += seconds
        self.cost += cost
        self.estimated = self.estimated or estimated


def _clean_png(data: bytes, max_megapixels: float) -> bytes | None:
    """`data` decoded as every image the tool reads is (`decode_image`: its formats, the size
    limit, upright by its EXIF), any alpha composited onto white, as an opaque 8-bit RGB PNG;
    None when it doesn't decode (Neon R2-4)."""
    try:
        picture = decode_image(data, max_megapixels)
    except (OSError, ValueError, SyntaxError, EOFError, struct.error):
        return None  # truncated, not an image, or over the limit (ImageTooLargeError)
    rgb = picture.rgb
    if picture.alpha is not None:
        a = picture.alpha.astype(np.float32)[..., None] / 255
        rgb = np.round(rgb.astype(np.float32) * a + 255 * (1 - a)).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgb), "RGB").save(buf, format="PNG")
    return buf.getvalue()


def _answer_image(answer: Any, max_megapixels: float) -> bytes | None:
    """The first image of an image model's answer, as a clean opaque 8-bit PNG, or None when
    there is none or it doesn't decode."""
    try:
        part = answer["choices"][0]["message"]["images"][0]
        url = part["image_url"]["url"] if isinstance(part["image_url"], dict) else part["image_url"]
    except (KeyError, IndexError, TypeError):
        return None
    if not isinstance(url, str) or not url.startswith("data:image/") or "," not in url:
        return None
    try:
        data = base64.b64decode(url.split(",", 1)[1], validate=True)
    except (binascii.Error, ValueError):
        return None
    return _clean_png(data, max_megapixels)


# --- the client -----------------------------------------------------------------------------


class ModelClient:
    """Every model call goes through here (PIP-24, PIP-22, PIP-09, RUN-04)."""

    def __init__(self, ctx: Any) -> None:
        self._ctx = ctx
        s = ctx.settings
        endpoint = _check_endpoint(
            s.value("models.local.endpoint"), "models.local.endpoint", loopback=True
        )
        self._local_url = endpoint.rstrip("/") + "/chat/completions"
        self._cloud_on = s.value("models.cloud.enabled") is True
        self._cloud_url: str | None = None
        if self._cloud_on:
            cloud = _check_endpoint(
                s.value("models.cloud.endpoint"), "models.cloud.endpoint", loopback=False
            )
            ctx.env.require(KEY_NAME)  # ConfigError naming the variable, never its value
            self._cloud_url = cloud.rstrip("/") + "/chat/completions"

    def __repr__(self) -> str:
        return f"ModelClient(local={self._local_url!r}, cloud={'on' if self._cloud_on else 'off'})"

    # -- public ------------------------------------------------------------------------------

    def call_json(self, request: ModelRequest) -> ModelAnswer:
        """Ask a check model; the answer is JSON matching `request.schema`."""
        if request.schema is None:
            raise ModelRequestRefused(f"step {request.step}: call_json needs the answer's schema")
        plan = self._plan(request)
        families = self._ctx.settings.value("models.families")
        if request.image_family is not None and families.get(plan.model) == request.image_family:
            raise ModelRequestRefused(
                f"step {request.step}: the check model {plan.model} is of the image family "
                f"{request.image_family}, which made the images; PIP-09 needs another family"
            )
        self._check_images(request)

        key = self._key(request, plan, route=plan.backend)
        hit = get_cached(self._ctx.db, key)
        if hit is not None:
            return ModelAnswer(
                parsed=hit["parsed"],
                raw_text=hit["raw_text"],
                backend=hit["backend"],
                model=hit["model"],
                cache_hit=True,
            )

        # llama-server's grammar takes the bounds; the cloud's strict models refuse them
        wire = request.schema if plan.backend == "local" else _wire_schema(request.schema)
        body: dict[str, Any] = {
            "model": plan.model,
            "messages": self._messages(request),
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": request.step, "strict": True, "schema": wire},
            },
            "stream": False,
        }
        if plan.backend == "local":
            body["chat_template_kwargs"] = {"enable_thinking": False}

        raw = ""
        tally = _Tally()
        for tries in (1, 2):  # a bad answer is asked again once (PIP-24)
            answer = self._send(request, plan, body, tally)
            raw = _content_text(answer)
            problem = self._invalid(raw, request.schema)
            if problem is None:
                parsed = json.loads(raw)
                kept = {"parsed": parsed, "raw_text": raw, "backend": plan.backend}
                put_cached(self._ctx.db, key, {**kept, "model": plan.model})
                return ModelAnswer(
                    parsed,
                    raw,
                    plan.backend,
                    plan.model,
                    tally.seconds,
                    tally.cost,
                    tally.estimated,
                )
            self._ctx.log.warning(
                "model answer for %s from %s was invalid (try %d): %s",
                request.step,
                plan.model,
                tries,
                problem,
            )
        raise ModelAnswerInvalid(
            f"step {request.step}: {plan.model} gave two answers that weren't valid JSON for "
            f"the schema ({problem})",
            raw,
        )

    def call_image(self, request: ModelRequest) -> ImageAnswer:
        """Ask the cloud image model for an image (F-19's last resort); OpenRouter only."""
        s = self._ctx.settings
        if not self._cloud_on or self._cloud_url is None:
            raise ModelRequestRefused(
                f"step {request.step}: the cloud image model needs models.cloud.enabled on"
            )
        model = s.value("models.cloud.image_model")
        self._check_known(model, cloud=True)
        _check_run(request)
        plan = _Plan("cloud", model, self._cloud_url)
        self._check_images(request)

        key = self._key(request, plan, route="cloud_image")
        hit = get_cached(self._ctx.db, key)
        if hit is not None:
            return ImageAnswer(base64.b64decode(hit["image"]), hit["backend"], hit["model"])

        body = {
            "model": model,
            "messages": self._messages(request),
            "modalities": ["image", "text"],
            "stream": False,
        }
        tally = _Tally()
        for tries in (1, 2):
            # an image call that may already be billed is never sent again blindly
            answer = self._send(request, plan, body, tally, resend_unclear=False)
            image = _answer_image(answer, float(s.value("max_decode_megapixels")))
            if image is not None:
                put_cached(
                    self._ctx.db,
                    key,
                    {
                        "image": base64.b64encode(image).decode("ascii"),
                        "backend": "cloud",
                        "model": model,
                    },
                )
                return ImageAnswer(
                    image, "cloud", model, tally.seconds, tally.cost, tally.estimated
                )
            self._ctx.log.warning(
                "image answer for %s had no readable image (try %d)", request.step, tries
            )
        raise ModelAnswerInvalid(
            f"step {request.step}: {model} gave two answers without a readable image",
            _content_text(answer),
        )

    # -- planning and checks -----------------------------------------------------------------

    def _plan(self, request: ModelRequest) -> _Plan:
        s = self._ctx.settings
        steps = s.value("models.steps")
        if request.step not in steps:
            raise ModelRequestRefused(f"step {request.step} has no models.steps.{request.step}")
        block = steps[request.step]
        route = "local" if request.route == "local" else block.get("route", "local")
        if route == "cloud":
            if not self._cloud_on or self._cloud_url is None:
                raise ModelRequestRefused(
                    f"step {request.step} is routed to the cloud "
                    f"(models.steps.{request.step}.route), but models.cloud.enabled is off"
                )
            model = request.model or block.get("cloud_model")
            if not model:
                raise ModelRequestRefused(
                    f"step {request.step} has no models.steps.{request.step}.cloud_model"
                )
            self._check_known(model, cloud=True)
            _check_run(request)
            return _Plan("cloud", model, self._cloud_url)
        model = request.model or s.value("models.local.model")
        self._check_known(model, cloud=False)
        return _Plan("local", model, self._local_url)

    def _check_known(self, model: str, *, cloud: bool) -> None:
        s = self._ctx.settings
        if model not in s.value("models.families"):
            raise ModelRequestRefused(f"unknown model id {model} (not in models.families)")
        if cloud and model not in s.value("models.cloud.prices"):
            raise ModelRequestRefused(f"unknown model id {model} (not in models.cloud.prices)")

    def _check_images(self, request: ModelRequest) -> None:
        max_px = int(self._ctx.settings.value("max_model_image_px"))
        for i, data in enumerate(request.images):
            _check_image(i, data, max_px)

    @staticmethod
    def _invalid(raw: str, schema: dict) -> str | None:
        """Why `raw` isn't a valid answer, or None when it is."""
        try:
            parsed = json.loads(raw)
        except ValueError:
            return "not JSON"
        try:
            jsonschema.validate(parsed, schema)
        except jsonschema.ValidationError as e:
            return f"doesn't match the schema: {e.message}"
        return None

    def _key(self, request: ModelRequest, plan: _Plan, *, route: str) -> str:
        return cache_key(
            [bytes(i) for i in request.images],
            request.step,
            plan.model,
            request.prompt_version,
            request.note,
            request.attempt,
            route=route,
        )

    @staticmethod
    def _messages(request: ModelRequest) -> list[dict]:
        parts: list[dict] = [{"type": "text", "text": request.text}]
        for data in request.images:
            url = "data:image/png;base64," + base64.b64encode(bytes(data)).decode("ascii")
            parts.append({"type": "image_url", "image_url": {"url": url}})
        return [{"role": "user", "content": parts}]

    # -- sending -----------------------------------------------------------------------------

    def _budget_check(self, request: ModelRequest, plan: _Plan) -> float:
        """The time budget (local) or the caps (cloud); returns the call's estimated cost."""
        ctx = self._ctx
        if plan.backend == "local":
            if request.run_id is not None:
                verdict = check_time(
                    ctx.db, ctx.settings, run_id=request.run_id, now=ctx.clock.now()
                )
                if verdict.over:
                    msg = (
                        f"run {request.run_id} has used {verdict.used_s:.0f} s of its "
                        f"{verdict.limit_s:.0f} s on the worker card "
                        "(worker_card.max_minutes_per_night)"
                    )
                    ctx.log.warning("%s; %s not sent", msg, request.step)
                    raise TimeBudgetReached(msg)
            return 0.0
        estimate = float(ctx.settings.value("models.cloud.prices")[plan.model]["max_usd_per_call"])
        verdict = check_caps(
            ctx.db,
            ctx.settings,
            estimate_usd=estimate,
            budget=request.budget,
            teacher_id=request.teacher_id,
            run_id=request.run_id,
            now=ctx.clock.now(),
        )
        if not verdict.ok:
            msg = (
                f"the {verdict.cap} cap is reached: ${verdict.spent_usd:.2f} spent of "
                f"${verdict.limit_usd:.2f}, and {request.step} could cost up to ${estimate:.2f}"
            )
            ctx.log.warning("%s; cloud call not made", msg)
            raise CapReached(verdict.cap or "", msg)
        return estimate

    def _send(
        self,
        request: ModelRequest,
        plan: _Plan,
        body: dict,
        tally: _Tally,
        *,
        resend_unclear: bool = True,
    ) -> Any:
        """One answer from the server, with the settings' retries. Every try books its time
        (even a failed one) and, in the cloud, its cost, into the ledgers and `tally`. The
        budget is checked before every try; a 4xx (but 408 and 429) is not retried, nor, with
        `resend_unclear` off, a try the server may have done (Neon 4.3)."""
        ctx = self._ctx
        if plan.backend == "cloud":
            body = {**body, "usage": {"include": True}}
            headers = {"Authorization": f"Bearer {ctx.env.require(KEY_NAME)}"}
        else:
            headers = {}
        retries = int(ctx.settings.value("models.retries"))
        last = ""
        for attempt in range(retries + 1):
            if attempt:
                ctx.clock.sleep(RETRY_WAIT_S * attempt)
            estimate = self._budget_check(request, plan)
            started = ctx.clock.monotonic()
            answer: Any = None
            error: Exception | None = None
            refused = False  # refused before sending: nothing to book
            try:
                answer = ctx.http.post_json(plan.url, body, headers=headers)
            except (HostNotAllowedError, NoRecordingError):
                refused = True  # refused, or replay mode: nothing was sent (Neon R2-11)
                raise
            except Exception as e:  # noqa: BLE001 - any failure to answer is a retry
                if _before_sending(e):
                    refused = True
                    raise
                error = e
            finally:
                if not refused:
                    seconds = max(0.0, ctx.clock.monotonic() - started)
                    self._book(request, plan, seconds, answer, error, estimate, tally)
            if error is None:
                return answer
            last = self._scrub(f"{type(error).__name__}: {error}")
            ctx.log.warning(
                "%s at %s did not answer (try %d of %d): %s",
                plan.model,
                plan.backend,
                attempt + 1,
                retries + 1,
                last,
            )
            status = getattr(error, "status", None) if isinstance(error, HttpStatusError) else None
            if status is not None and 400 <= status < 500 and status not in _RETRYABLE_4XX:
                raise ModelUnavailable(
                    f"{plan.model} ({plan.backend}) refused {request.step} with HTTP {status}; "
                    "not retried"
                )
            if not resend_unclear and _maybe_processed(error):
                raise ModelUnavailable(
                    f"{plan.model} ({plan.backend}) failed on {request.step} after it may have "
                    f"been made; an image call is not sent again: {last}"
                )
        raise ModelUnavailable(
            f"{plan.model} ({plan.backend}) did not answer {request.step} after "
            f"{retries + 1} tries (models.retries {retries}): {last}"
        )

    def _book(
        self,
        request: ModelRequest,
        plan: _Plan,
        seconds: float,
        answer: Any,
        error: Exception | None,
        estimate: float,
        tally: _Tally,
    ) -> None:
        """Book one try: its time (a failed try's only when it took any, so a connection
        dropped at once books nothing, F-55); in the cloud, the reported cost of an answer, or
        the estimate for an answer without a usable cost or a timeout that may have been
        billed."""
        ctx = self._ctx
        at = ctx.clock.now()
        if error is None or seconds > 0:
            record_time(
                ctx.db,
                run_id=request.run_id,
                teacher_id=request.teacher_id,
                step=request.step,
                backend=plan.backend,
                model=plan.model,
                seconds=seconds,
                at=at,
            )
        cost, estimated = 0.0, False
        if plan.backend == "cloud" and (error is None or _maybe_processed(error)):
            reported = _reported_cost(answer) if error is None else None
            cost, estimated = (estimate, True) if reported is None else (reported, False)
            record_spend(
                ctx.db,
                run_id=request.run_id,
                teacher_id=request.teacher_id,
                step=request.step,
                model=plan.model,
                dollars=cost,
                estimated=estimated,
                budget=request.budget,
                at=at,
                seconds=seconds,
            )
        tally.add(seconds, cost, estimated)

    def _scrub(self, text: str) -> str:
        key = self._ctx.env.get(KEY_NAME)
        return text.replace(key, "[key]") if key else text


def make_model_client(ctx: Any) -> ModelClient:
    """The model client for `ctx`; refuses a local endpoint off loopback (ConfigError)."""
    return ModelClient(ctx)
