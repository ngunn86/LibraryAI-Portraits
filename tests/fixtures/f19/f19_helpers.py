"""Helpers for F-19's acceptance tests: the examples read in place, settings and secrets in the
test's folder, F-30's synthetic copies as canned edit answers, a fake ComfyUI on loopback, spies
around the chain's two models, a matter that answers by picture size, and a recording HTTP port
that answers in OpenRouter's image shape.

Nothing here is product code. `prototype/` and `tests/fixtures/f30/` are only read, never copied
or changed. Loaded by the F-19 acceptance tests by file path (see `load_helpers` in each test).

Names taken from other cards, each named here once so a ruling that renames one changes one place:
- F-51 (`portraits.config`): `load_settings(overrides=...)`, `read_env(path)`, `settings.value`,
  `settings.recipe`; keys `models.comfyui.endpoint`, `models.cloud.enabled`,
  `models.cloud.image_model`, `models.families`, `restore.edit_fallback.enabled`,
  `restore.edit_fallback.model`, `restore.edit_fallback.damage_threshold`,
  `restore.edit_fallback.time_limit_s`, `restore.upscaler.file`, `restore.matte.file`.
- F-06 (`portraits.net.client`): `make_http_client(settings, env, *, clock, cache_dir)`, the
  client's `get`, `post_json` and (added by F-19's builder, ruling 2026-12-10) `post_file`.
- F-04 (`portraits.context`): `make_test_ctx(**parts)`, `FakeClock` (`now`, `monotonic`,
  `sleep`, `advance`); tables `worker_time` (F-17's migration) and `spend`.
- F-56 (`portraits.restore.upscale.StubUpscaler`, `portraits.restore.matte.StubMatter`).
- F-30's generator, `tests/fixtures/f30/make_copies.py` (`load_example`, `example_copies`,
  `to_grey`, `cell_px`), loaded by file path under a private name.
"""

from __future__ import annotations

import base64
import email.parser
import email.policy
import hashlib
import http.server
import importlib.util
import io
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PROTO_PROMPT = REPO / "prototype" / "prompts" / "enhance_keyed.md"
# the enhance prompt, v2 without the green background (ruling 2026-12-10, Neon 4.1); the
# prototype's enhance_keyed.md stays in prototype/ as history
PROMPT_FILE = REPO / "src" / "portraits" / "models" / "prompts" / "enhance.md"
PROMPT_NAME = "enhance"
PROMPT_VERSION = "v2"
WORKFLOW_FILE = REPO / "src" / "portraits" / "restore" / "workflows" / "qwen_image_edit_2511.json"
F30_COPIES = REPO / "tests" / "fixtures" / "f30" / "make_copies.py"

EXAMPLE = "charles-fillmore"  # the smallest of the owner's three originals (250 x 350)
RESTORATION_LINE = "Make a faithful, subtle restoration"  # a line of the prompt's body
CONTACT = "portraits-tests@example.org"
TEACHER = "charles-fillmore"
RUN_ID = 7


def fake_openrouter_key() -> str:
    """A fake OpenRouter key, built at run time (no secret-shaped literal in the repo)."""
    return "-".join(["f19", "fake", "openrouter", "key", "q7t2"])


# ---------- F-30's generator, read-only ----------

_copies = None


def f30():
    """`tests/fixtures/f30/make_copies.py`, loaded once by file path, without writing bytecode."""
    global _copies
    if _copies is None:
        spec = importlib.util.spec_from_file_location("_f19_f30_make_copies", F30_COPIES)
        mod = importlib.util.module_from_spec(spec)
        was = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = was
        _copies = mod
    return _copies


# ---------- the example original ----------


def face_ns(face: dict) -> SimpleNamespace:
    """F-12's `FaceResult` attributes, from F-30's face dict (`box`, `kps`)."""
    return SimpleNamespace(
        box=[float(v) for v in face["box"]],
        landmarks=np.asarray(face["kps"], np.float64),
        score=0.93,
        from_pre_box=False,
        too_small=False,
    )


def example(name: str = EXAMPLE):
    """One of the owner's examples: (rgb uint8 H x W x 3, cut-out float32 H x W, face)."""
    rgb, mask, face = f30().load_example(name)
    rgb8 = np.clip(np.round(rgb * 255), 0, 255).astype(np.uint8)
    return rgb8, mask.astype(np.float32), face_ns(face)


def original(rgb8: np.ndarray, face, *, teacher_id: str = TEACHER, run_id: int = RUN_ID):
    """The `original` make_copy takes, read by attribute: `rgb`, `face`, `sha256`, `teacher_id`,
    `run_id`."""
    return SimpleNamespace(
        rgb=rgb8,
        face=face,
        sha256=hashlib.sha256(np.ascontiguousarray(rgb8).tobytes()).hexdigest(),
        teacher_id=teacher_id,
        run_id=run_id,
    )


def grey_of(rgb) -> np.ndarray:
    """L = 0.299 R + 0.587 G + 0.114 B, float32 0..1 (uint8 input is divided by 255)."""
    a = np.asarray(rgb, np.float32)
    if np.asarray(rgb).dtype == np.uint8:
        a = a / 255
    if a.ndim == 2:
        return a
    return (a[..., :3] @ np.array([0.299, 0.587, 0.114], np.float32)).astype(np.float32)


def cell_px(face, settings) -> float:
    return f30().cell_px({"kps": np.asarray(face.landmarks)}, dict(settings.recipe))


def descreened(rgb8, face, settings) -> np.ndarray:
    """The example's descreened grey, as F-13's `descreen` gives it (the recipe's cell)."""
    from portraits.imaging.descreen import descreen

    out, _ = descreen(grey_of(rgb8), cell_px(face, settings), dict(settings.recipe))
    return np.asarray(out, np.float32)


def edit_copies(name: str, settings) -> dict:
    """F-30's synthetic copies of an example (`keyed`, `moved`, `figure`, ...), as an edit model's
    answers would look: the copy is 2.8 x larger, sharpened, rescaled 2% and shifted."""
    return f30().example_copies(name, dict(settings.recipe))


def large_original():
    """A 4,000 x 5,000 (wide x high) original with a real face: Holmes enlarged to 5,000 px high
    and widened by repeating its edges. Returns (rgb uint8, face namespace in its pixels)."""
    small, _, f = example("ernest-holmes")
    h, w = small.shape[:2]
    new_w, new_h = round(w * 5000 / h), 5000
    big = cv2.resize(small, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    left = (4000 - new_w) // 2
    big = cv2.copyMakeBorder(big, 0, 0, left, 4000 - new_w - left, cv2.BORDER_REPLICATE)
    sx, sy = new_w / w, new_h / h
    box = [f.box[0] * sx + left, f.box[1] * sy, f.box[2] * sx + left, f.box[3] * sy]
    kps = np.asarray(f.landmarks) * [sx, sy] + [left, 0]
    return big, face_ns({"box": box, "kps": kps})


def iou(a, b) -> float:
    fa, fb = np.asarray(a) > 0.5, np.asarray(b) > 0.5
    return float((fa & fb).sum() / max((fa | fb).sum(), 1))


# ---------- PNGs ----------


def to_png(rgb) -> bytes:
    """An 8-bit RGB PNG of a float 0..1 (or uint8) picture."""
    a = np.asarray(rgb)
    if a.dtype != np.uint8:
        a = np.clip(np.round(np.asarray(a, np.float32) * 255), 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, format="PNG")
    return buf.getvalue()


def png_info(data: bytes) -> dict:
    """`format`, `mode`, `width`, `height` of an image file's bytes."""
    with Image.open(io.BytesIO(data)) as im:
        return {"format": im.format, "mode": im.mode, "width": im.width, "height": im.height}


def decode(data: bytes) -> np.ndarray:
    """An image file's bytes as a float32 0..1 array (grey stays 2-D)."""
    with Image.open(io.BytesIO(data)) as im:
        a = np.asarray(im)
    return a.astype(np.float32) / (65535.0 if a.dtype == np.uint16 else 255.0)


# ---------- settings, secrets and the context ----------


def settings_and_env(tmp_path: Path, monkeypatch, overrides=None, *, cloud: bool = False):
    """`(settings, env)` from F-51's own readers, with no workstation file read. With `cloud`,
    the secrets file holds a fake OpenRouter key and `models.cloud.enabled` is on."""
    from portraits.config import load_settings, read_env

    lines = [f"USER_AGENT_CONTACT={CONTACT}"]
    if cloud:
        lines.append(f"OPENROUTER_API_KEY={fake_openrouter_key()}")
    env_file = tmp_path / "secrets.env"
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    env_file.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(tmp_path / "no-local-settings.toml"))
    monkeypatch.delenv("LIBRARY_API_URL", raising=False)
    ov = dict(overrides or {})
    if cloud:
        ov.setdefault("models.cloud.enabled", True)
    return load_settings(overrides=ov), read_env(env_file)


def fake_clock():
    from portraits.context import FakeClock

    return FakeClock()


def make_ctx(settings, env, *, clock=None, models=None, http=None):
    """F-04's test context: the test's settings, secrets and clock; `models` and `http` when given
    (otherwise ports that refuse every call); a migrated in-memory database."""
    from portraits.context import make_test_ctx

    clock = clock if clock is not None else fake_clock()
    parts = {"settings": settings, "env": env, "clock": clock}
    if models is not None:
        parts["models"] = models
    if http is not None:
        parts["http"] = http
    return make_test_ctx(**parts)


def http_client(settings, env, clock, tmp_path: Path):
    """F-06's one network client (`make_http_client`), live mode, on the test's clock, with its
    cache in the test's folder. It reaches loopback only at the settings' model endpoints."""
    from portraits.net.client import make_http_client

    return make_http_client(settings, env, clock=clock, cache_dir=tmp_path / "http-cache")


class ClientSpy:
    """Wraps an `HttpPort` (F-06's client) and records each method called and its URL, in order:
    `calls` is a list of `(method name, url)`. Every call is passed on unchanged."""

    def __init__(self, inner) -> None:
        self._inner = inner
        self.calls: list[tuple[str, str]] = []

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if name.startswith("_") or not callable(attr):
            return attr

        def recorded(url, *args, **kw):
            self.calls.append((name, str(url)))
            return attr(url, *args, **kw)

        return recorded

    def methods(self) -> list[str]:
        return [m for m, _ in self.calls]


def rows(db, sql: str, params=()) -> list[dict]:
    cur = db.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


# ---------- the chain's two models: stand-ins and spies ----------


def stub_upscaler(distortion=None):
    from portraits.restore.upscale import StubUpscaler

    return StubUpscaler() if distortion is None else StubUpscaler(distortion=distortion)


def stub_matter(mask):
    from portraits.restore.matte import StubMatter

    return StubMatter(mask)


class SpyUpscaler:
    """Wraps an upscaler; records every input; optionally advances a clock by `seconds`."""

    def __init__(self, inner, clock=None, seconds: float = 0.0) -> None:
        self.inner, self.clock, self.seconds = inner, clock, seconds
        self.inputs: list[np.ndarray] = []

    def upscale(self, rgb):
        self.inputs.append(np.array(rgb, copy=True))
        out = self.inner.upscale(rgb)
        if self.clock is not None and self.seconds:
            self.clock.advance(self.seconds)
        return out


class SpyMatter:
    """Wraps a matter; records every input; optionally advances a clock by `seconds`."""

    def __init__(self, inner, clock=None, seconds: float = 0.0) -> None:
        self.inner, self.clock, self.seconds = inner, clock, seconds
        self.inputs: list[np.ndarray] = []

    def matte(self, rgb):
        self.inputs.append(np.array(rgb, copy=True))
        out = self.inner.matte(rgb)
        if self.clock is not None and self.seconds:
            self.clock.advance(self.seconds)
        return out


class SizeMatter:
    """A stand-in for BiRefNet that answers by the picture's size: `by_size[(h, w)]` when the
    picture has that size (the true figure of a synthetic edit copy, or a bad matte for the
    chain's copy), otherwise `default` resized (bilinear) to the picture. Records every input."""

    def __init__(self, default, by_size=None) -> None:
        self.default = np.asarray(default, np.float32)
        self.by_size = {k: np.asarray(v, np.float32) for k, v in (by_size or {}).items()}
        self.inputs: list[np.ndarray] = []

    def matte(self, rgb):
        rgb = np.asarray(rgb)
        self.inputs.append(np.array(rgb, copy=True))
        h, w = rgb.shape[:2]
        if (h, w) in self.by_size:
            return self.by_size[(h, w)].copy()
        out = cv2.resize(self.default, (w, h), interpolation=cv2.INTER_LINEAR)
        return np.clip(out, 0, 1).astype(np.float32)


# ---------- the workflow sent to ComfyUI ----------


def walk_inputs(workflow: dict):
    """Every (node_id, class_type, input name, value) of a ComfyUI API-format workflow."""
    for node_id, node in workflow.items():
        for name, value in (node.get("inputs") or {}).items():
            yield node_id, node.get("class_type"), name, value


def strings_in(workflow: dict) -> list[str]:
    return [v for _, _, _, v in walk_inputs(workflow) if isinstance(v, str)]


def seeds_in(workflow: dict) -> list:
    return [v for _, _, n, v in walk_inputs(workflow) if n in ("seed", "noise_seed")]


def nodes_of(workflow: dict) -> dict:
    """{node_id: class_type}."""
    return {k: v.get("class_type") for k, v in workflow.items()}


# ---------- a fake ComfyUI on loopback ----------


class _ComfyHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # silence
        pass

    def _send(self, status: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, doc) -> None:
        self._send(status, json.dumps(doc).encode("utf-8"))

    def do_GET(self):
        fake = self.server.fake
        parts = urlsplit(self.path)
        fake._log("GET", parts.path, query=parse_qs(parts.query))
        if parts.path.startswith("/history/"):
            self._json(200, fake._history(parts.path.rsplit("/", 1)[1]))
        elif parts.path == "/view":
            q = parse_qs(parts.query)
            name = (q.get("filename") or [""])[0]
            data = fake._results.get(name)
            if data is None:
                self._json(404, {"error": f"no file {name}"})
            else:
                self._send(200, data, "image/png")
        elif parts.path == "/system_stats":
            self._json(200, {"system": {"comfyui_version": "stand-in"}, "devices": []})
        elif parts.path == "/queue":
            self._json(200, {"queue_running": [], "queue_pending": []})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        fake = self.server.fake
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        parts = urlsplit(self.path)
        if parts.path == "/upload/image":
            fields = _multipart(self.headers.get("Content-Type", ""), raw)
            name = fake._upload(fields)
            self._json(200, {"name": name, "subfolder": "", "type": "input"})
        elif parts.path == "/prompt":
            try:
                body = json.loads(raw.decode("utf-8"))
            except ValueError:
                body = None
            status, doc = fake._prompt(body)
            self._json(status, doc)
        else:
            fake._log("POST", parts.path)
            self._json(404, {"error": "not found"})


def _multipart(content_type: str, raw: bytes) -> dict:
    """{field name: {"filename", "content_type", "data"}} of a multipart/form-data body."""
    head = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1")
    msg = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(head + raw)
    fields = {}
    if msg.is_multipart():
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            fields[name] = {
                "filename": part.get_filename(),
                "content_type": part.get_content_type(),
                "data": part.get_payload(decode=True) or b"",
            }
    return fields


class FakeComfyUI:
    """A stand-in for ComfyUI's API on 127.0.0.1, port 0 (the port it kept is `.port`;
    `.endpoint` is `http://127.0.0.1:<port>`).

    It answers, in ComfyUI's documented shapes (hand-made, see README.md):
    - `POST /upload/image` (multipart, the file in the field `image`): `{"name", "subfolder": "",
      "type": "input"}`;
    - `POST /prompt` (`{"prompt": <API-format workflow>, ...}`): `{"prompt_id", "number",
      "node_errors": {}}`, or, with `mode="prompt_error"`, HTTP 500 and an error;
    - `GET /history/<prompt_id>`: `{}` for the first `pending_polls` polls, then the finished
      prompt, whose `outputs` hold one image under the workflow's `SaveImage` node; with
      `mode="never_done"` always `{}`; with `mode="history_error"`, a finished prompt whose
      status is `error` and whose outputs are empty;
    - `GET /view?filename=...&subfolder=...&type=output`: the result PNG, `result(n)` for the n-th
      prompt (0-based) or the same bytes every time;
    - `GET /system_stats` and `GET /queue`, in case the client asks.
    Everything it's sent is kept: `uploads` (each `{"filename", "content_type", "data", "fields"}`),
    `prompts` (each request body), `log` (method, path, query)."""

    def __init__(self, result=None, *, mode: str = "ok", pending_polls: int = 0) -> None:
        self._result = result
        self.mode = mode
        self.pending_polls = pending_polls
        self.uploads: list[dict] = []
        self.prompts: list[dict] = []
        self.log: list[tuple] = []
        self._polls: dict[str, int] = {}
        self._results: dict[str, bytes] = {}
        self._outputs: dict[str, dict] = {}
        self._lock = threading.Lock()

    # -- server side --

    def _log(self, method, path, **extra):
        with self._lock:
            self.log.append((method, path, extra))

    def _upload(self, fields: dict) -> str:
        with self._lock:
            n = len(self.uploads)
            image = fields.get("image") or {}
            self.uploads.append(
                {
                    "filename": image.get("filename"),
                    "content_type": image.get("content_type"),
                    "data": image.get("data", b""),
                    "fields": sorted(fields),
                }
            )
            self.log.append(("POST", "/upload/image", {}))
            return f"f19-upload-{n}.png"

    def _prompt(self, body):
        with self._lock:
            n = len(self.prompts)
            self.prompts.append(body)
            self.log.append(("POST", "/prompt", {}))
            if self.mode == "prompt_error":
                return 500, {
                    "error": {"type": "server_error", "message": "stand-in failure", "details": ""},
                    "node_errors": {},
                }
            prompt_id = f"f19-prompt-{n}"
            workflow = (body or {}).get("prompt") or {}
            save = [k for k, v in workflow.items() if v.get("class_type") == "SaveImage"]
            node = save[0] if save else "9"
            name = f"f19-result-{n}.png"
            data = self._result(n) if callable(self._result) else self._result
            self._results[name] = data if data is not None else b""
            self._outputs[prompt_id] = {
                node: {"images": [{"filename": name, "subfolder": "", "type": "output"}]}
            }
            return 200, {"prompt_id": prompt_id, "number": n, "node_errors": {}}

    def _history(self, prompt_id: str) -> dict:
        with self._lock:
            seen = self._polls.get(prompt_id, 0)
            self._polls[prompt_id] = seen + 1
            if prompt_id not in self._outputs or self.mode == "never_done":
                return {}
            if seen < self.pending_polls:
                return {}
            if self.mode == "history_error":
                status = {"status_str": "error", "completed": False, "messages": []}
                return {prompt_id: {"prompt": [], "outputs": {}, "status": status}}
            status = {"status_str": "success", "completed": True, "messages": []}
            outputs = self._outputs[prompt_id]
            return {prompt_id: {"prompt": [], "outputs": outputs, "status": status}}

    # -- test side --

    def __enter__(self):
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ComfyHandler)
        self.httpd.daemon_threads = True
        self.httpd.fake = self
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(5)

    @property
    def endpoint(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def polls(self) -> int:
        with self._lock:
            return sum(self._polls.values())

    def views(self) -> list[dict]:
        with self._lock:
            return [q for m, p, e in self.log if p == "/view" for q in [e.get("query", {})]]

    def calls(self) -> int:
        """Every request it was sent."""
        with self._lock:
            return len(self.log)


# ---------- a recording HTTP port answering as OpenRouter's image model ----------


def openrouter_image_answer(png: bytes, *, cost: float = 0.134) -> dict:
    """An OpenRouter chat completion from an image model (hand-made from the documented shape:
    the image as a data URL in `choices[0].message.images`, `usage.cost` in dollars)."""
    url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    return {
        "id": "gen-f19standin0001",
        "provider": "Google",
        "model": "stand-in",
        "object": "chat.completion",
        "created": 1796778000,
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "images": [{"type": "image_url", "image_url": {"url": url}}],
                },
            }
        ],
        "usage": {"prompt_tokens": 1290, "completion_tokens": 1290, "total_tokens": 2580,
                  "cost": cost},
    }


class RecordingHttp:
    """An F-04 `HttpPort` whose `post_json` answers from `respond(url, body, headers)` and records
    every call; any GET is unexpected."""

    def __init__(self, respond) -> None:
        self._respond = respond
        self.calls: list[dict] = []

    def get(self, url, *, headers=None):
        self.calls.append({"method": "GET", "url": url})
        raise AssertionError(f"unexpected GET {url}")

    def get_json(self, url, **kw):
        self.calls.append({"method": "GET", "url": url})
        raise AssertionError(f"unexpected GET {url}")

    def post_json(self, url, body, *, headers=None):
        self.calls.append({"method": "POST", "url": url})
        return self._respond(url, body, dict(headers or {}))


# ---------- a time limit in real time ----------


def run_with_limit(fn, seconds: float = 60.0):
    """Run `fn()` in a thread; fail (rather than hang the suite) past `seconds` of real time."""
    box: dict = {}

    def target():
        try:
            box["value"] = fn()
        except BaseException as e:  # noqa: BLE001 - re-raised in the caller's thread
            box["error"] = e

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise AssertionError(f"call did not finish within {seconds} s of real time")
    if "error" in box:
        raise box["error"]
    return box.get("value")
