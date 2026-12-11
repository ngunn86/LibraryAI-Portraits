"""Helpers for F-55's gate tests (Phase 4): one original through every model step.

Nothing here is product code. The Phase 4 cards' fixtures are read in place, never copied or
changed: F-17's helpers (settings, fake clock, recording HTTP port, llama-server and OpenRouter
reply shapes, ledger rows), F-18's (candidates), F-19's (the owner's example original, its
cut-out and face, F-30's synthetic copies, the fake ComfyUI), and the canned answers of F-18,
F-21, F-43 and F-57.

- `StepServer`: a stand-in llama-server on 127.0.0.1, port 0 (the port it kept is `.port`),
  answering each chat request by its step (the name of the JSON schema in `response_format`),
  in llama-server's reply shape. With `mode="drop"` it closes every connection unanswered (a
  server that doesn't answer). Everything it is sent is kept (`seen`, each body parsed).
- `run_flow`: the Phase 4 steps in their order for one original: the pre-check (F-18) on its
  preview, the copy (F-19's `make_copy`, F-56's adapters stubbed), the draft (F-41's
  `render_portrait`), the draft check (F-21), the same-photograph tie-break (F-43's resolver
  inside F-42's `group_by_photograph`, with thresholds that leave every pair unclear), and a
  note's kind (F-57).
- `check_sent_image`: PIP-22's limits for one image a model was sent.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import importlib.util
import io
import json
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIXTURES = ROOT / "tests" / "fixtures"

TEACHER = "charles-fillmore"  # F-17's add_teacher names it "Charles Fillmore"
NOTE = "zoom in on the face"  # F-57's canned case whose kind is `crop`
MAX_PX = 1600  # PIP-22
MAX_BYTES = 5_000_000  # PIP-22: under 5 MB
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
STEPS = ("precheck", "draft_check", "same_photo", "note_kind")


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    was = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


def f17():
    return _load("f17_helpers", FIXTURES / "f17" / "f17_helpers.py")


def f18():
    return _load("f18_helpers", FIXTURES / "f18" / "f18_helpers.py")


def f19():
    return _load("f19_helpers", FIXTURES / "f19" / "f19_helpers.py")


# --- the canned answers, read in place ------------------------------------------------------


def _json(rel: str) -> dict:
    return json.loads((FIXTURES / rel).read_text(encoding="utf-8"))


def canned() -> dict[str, dict]:
    """One passing answer per check step, from the Phase 4 cards' own canned answers."""
    kinds = {c["note"]: c["answer"] for c in _json("f57/canned_answers.json")["cases"]}
    return {
        "precheck": _json("f18/canned_verdicts.json")["pass"],
        "draft_check": _json("f21/canned_answers.json")["draft_pass"],
        "same_photo": _json("f43/canned_answers.json")["same"],
        "note_kind": kinds[NOTE],
    }


# --- requests on the wire -------------------------------------------------------------------


def step_of(body: dict) -> str:
    return body["response_format"]["json_schema"]["name"]


def sent_images(body: dict) -> list[str]:
    """Every image URL in a chat request's messages."""
    return f17().image_parts(body)


def decode_data_url(url: str) -> bytes:
    assert isinstance(url, str) and url.startswith("data:"), str(url)[:40]
    return base64.b64decode(url.split(",", 1)[1])


def check_sent_image(data: bytes, where: str, *, url: str | None = None) -> dict:
    """PIP-22: a PNG (never a TIFF), 8 bits a sample, at most 1,600 px, under 5 MB."""
    if url is not None:
        assert url.startswith("data:image/png;base64,"), f"{where}: {url[:40]}"
        assert "tiff" not in url[:40].lower(), where
    assert not data.startswith((b"II*\x00", b"MM\x00*")), f"{where} is a TIFF"
    assert data.startswith(PNG_SIGNATURE), f"{where} is not a PNG"
    assert len(data) < MAX_BYTES, f"{where} is {len(data)} bytes"
    with Image.open(io.BytesIO(data)) as im:
        assert im.format == "PNG", where
        assert im.mode in ("L", "LA", "RGB", "RGBA", "P"), f"{where}: mode {im.mode}"
        assert max(im.size) <= MAX_PX, f"{where} is {im.size}"
        return {"width": im.width, "height": im.height, "mode": im.mode, "bytes": len(data)}


# --- a stand-in llama-server that answers by step -------------------------------------------


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # silence
        pass

    def do_POST(self):
        server = self.server
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            body = None
        with server.lock:
            server.seen.append({"path": self.path, "body": body, "size": len(raw)})
        if server.mode == "drop":
            self.close_connection = True
            try:
                self.connection.shutdown(2)
            except OSError:
                pass
            return
        try:
            content = server.answers[step_of(body)]
            out = json.dumps(f17().llama_answer(content)).encode("utf-8")
            status = 200
        except (KeyError, TypeError):
            out, status = b'{"error": "no answer for this request"}', 400
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


class StepServer:
    """A stand-in llama-server on loopback, port 0; answers by step (see the module's notes)."""

    def __init__(self, answers: dict | None = None, *, mode: str = "ok") -> None:
        self._answers = dict(answers or {})
        self._mode = mode

    def __enter__(self):
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.daemon_threads = True
        self.httpd.seen = []
        self.httpd.answers = self._answers
        self.httpd.mode = self._mode
        self.httpd.lock = threading.Lock()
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
        return f"http://127.0.0.1:{self.port}/v1"

    @property
    def seen(self) -> list[dict]:
        with self.httpd.lock:
            return list(self.httpd.seen)


# --- contexts -------------------------------------------------------------------------------


def real_client_ctx(tmp_path, monkeypatch, *, overrides=None, cloud=False, comfy=None):
    """F-04's test context with F-06's one network client (live, on F-17's fake clock) recorded
    by F-19's `ClientSpy` (`calls`: each method and URL, in order), and F-17's real model
    client. Returns (ctx, http)."""
    from portraits.models.client import make_model_client
    from portraits.net.client import make_http_client

    h = f17()
    ov = dict(overrides or {})
    if comfy is not None:
        ov["models.comfyui.endpoint"] = comfy.endpoint
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=cloud, overrides=ov)
    clock = h.FakeClock()
    real = make_http_client(settings, env, clock=clock, cache_dir=tmp_path / "http-cache")
    http = f19().ClientSpy(real)
    ctx = h.make_ctx(settings, env, http=http, clock=clock)
    ctx.models = make_model_client(ctx)
    return ctx, http


def recording_ctx(tmp_path, monkeypatch, respond, *, overrides=None, cloud=False):
    """F-17's real model client over F-17's `RecordingHttp(respond)`. Returns (ctx, http)."""
    from portraits.models.client import make_model_client

    h = f17()
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=cloud, overrides=overrides)
    clock = h.FakeClock()
    http = h.RecordingHttp(respond, clock=clock, post_seconds=1.5)
    ctx = h.make_ctx(settings, env, http=http, clock=clock)
    ctx.models = make_model_client(ctx)
    return ctx, http


def started_run(db) -> int:
    """A teacher row and a started run (F-04's tables, through F-17's helpers); the run's id."""
    h = f17()
    h.add_teacher(db, TEACHER)
    return h.add_run(db)


# --- pictures -------------------------------------------------------------------------------


def to_png(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgb)).save(buf, format="PNG")
    return buf.getvalue()


def noise_png(width: int, height: int, *, seed: int = 55) -> bytes:
    """An 8-bit RGB PNG of noise: at 1,600 x 1,400 it is over 5 MB."""
    rng = np.random.default_rng(seed)
    return to_png(rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8))


def tiff16(width: int, height: int) -> bytes:
    """A 16-bit grey TIFF, as a Library of Congress master can be."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    arr = (12000 + 40000 * xx / width + 9000 * np.sin(yy / 70.0)).astype(np.uint16)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="TIFF")
    return buf.getvalue()


def big_tiff_rgb(rgb: np.ndarray, long_side: int) -> bytes:
    """`rgb` enlarged to `long_side` px on its long side, as an RGB TIFF."""
    h, w = rgb.shape[:2]
    s = long_side / max(h, w)
    im = Image.fromarray(np.ascontiguousarray(rgb)).resize((round(w * s), round(h * s)))
    buf = io.BytesIO()
    im.save(buf, format="TIFF")
    return buf.getvalue()


@dataclass(eq=False)
class Item:
    """What F-42's grouping and F-43's check read: `image` (uint8) and `preview_sha256`."""

    image: np.ndarray
    preview_sha256: str


def item(image: np.ndarray) -> Item:
    return Item(image, hashlib.sha256(to_png(image)).hexdigest())


def same_photo_items(rgb: np.ndarray, *, scale: float = 1.0) -> list[Item]:
    """The original and a mirrored copy of it (enlarged by `scale`), as two candidates."""
    import cv2

    other = np.ascontiguousarray(rgb[:, ::-1])
    if scale != 1.0:
        h, w = other.shape[:2]
        other = cv2.resize(other, (round(w * scale), round(h * scale)), cv2.INTER_LINEAR)
    return [item(np.ascontiguousarray(rgb)), item(other)]


def always_unclear() -> dict:
    """F-42's thresholds set so no pair is settled by code: every pair goes to the model."""
    from portraits.imaging.same_photo import DEFAULT_SETTINGS

    return {
        **DEFAULT_SETTINGS,
        "fingerprint_max_bits": -1,
        "same_min_inliers": 10**9,
        "diff_max_inliers": -1,
    }


# --- the flow -------------------------------------------------------------------------------


@dataclass
class FlowResult:
    precheck: object
    outcome: object
    draft: object
    groups: list
    resolver: object
    kind: object


def run_flow(
    ctx,
    *,
    run_id,
    preview: bytes,
    rgb: np.ndarray,
    face,
    upscaler,
    matter,
    copy_opts=None,
    draft_original: bytes | None = None,
    items=None,
    note: str = NOTE,
) -> FlowResult:
    """Every Phase 4 model step for one original, in order (see the module's notes)."""
    from portraits.imaging.recipe import PortraitInput, render_portrait
    from portraits.imaging.same_photo import group_by_photograph
    from portraits.models.draft_check import DraftCheckOptions, draft_check
    from portraits.models.note_kind import classify_note
    from portraits.models.precheck import precheck
    from portraits.models.same_photo_check import unclear_resolver
    from portraits.restore.route import CopyOptions, make_copy

    cand = f18().candidate(preview, teacher_id=TEACHER, run_id=run_id)
    verdict = precheck(ctx, cand)

    opts = copy_opts if copy_opts is not None else CopyOptions(damage=verdict.damage)
    original = f19().original(rgb, face, teacher_id=TEACHER, run_id=run_id)
    outcome = make_copy(ctx, original, opts, upscaler=upscaler, matter=matter)

    images = render_portrait(
        PortraitInput(original=rgb, face=face, mask=outcome.mask, enhanced=outcome.enhanced),
        ctx.settings,
    ).images
    copy_model = outcome.models.get("edit") if outcome.route != "local_chain" else None
    draft = draft_check(
        ctx,
        images["white-1000"],
        draft_original if draft_original is not None else to_png(rgb),
        DraftCheckOptions(
            teacher_id=TEACHER, run_id=run_id, attempt=opts.attempt, copy_model=copy_model
        ),
    )

    resolver = unclear_resolver(ctx)
    groups = group_by_photograph(
        items if items is not None else same_photo_items(rgb), resolver, always_unclear()
    )
    kind = classify_note(ctx, note)
    return FlowResult(verdict, outcome, draft, groups, resolver, kind)


def rows(db, sql: str, params=()) -> list[dict]:
    cur = db.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]
