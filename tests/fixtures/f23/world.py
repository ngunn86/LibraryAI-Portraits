"""F-23's stub world: teachers, their photographs and copies, served offline, with stand-ins for
the chain's two models, ComfyUI and the check model. F-25, F-26, F-28 and F-48 reuse it
read-only (load it by file path, as `load_world()` in F-23's tests does).

Nothing here is recorded or copied from a real source: see this folder's README.

**The pictures** are synthetic portraits made in code (`portrait(seed, w, h)`): a light,
mottled background and a dark figure (a head and shoulders reaching the bottom edge) with its own
mottled texture. They have no eyes or mouth, so YuNet finds no face in them and the landmarks
come from the pre-check's face box (PIP-04); that keeps every crop the same whatever the noise.
Each photograph has its own seed, so two photographs are different by F-42's code (fewer than 10
inliers, measured); a copy of one is the same picture resized (`scale`), the same by F-42's code.

**Every copy has its own pixel size** (checked when the world is built, for the sizes 1x, 2x and
4x), and that size is how every stand-in tells which copy it was given: the pre-check's preview,
the draft check's first image (the original's viewing copy), the region the local chain upscales
(the whole original, which is under 2,000 px), the copy BiRefNet is asked to matte (1x, 2x or
4x) and the image uploaded to ComfyUI.

The pieces:

- `CopySpec`, `PhotoSpec`, `TeacherSpec`: what a test asks for (see their fields).
- `standard_teachers()`: the three teachers of the shared world (see its docstring).
- `build(tmp_path, monkeypatch, teachers, *, overrides=None, register=True) -> World`:
  - writes one fake source module per source used (`commons`, `loc`, `wellcome`) into
    `tmp_path/fake_sources` and makes `portraits.sources.registered.__path__` that folder
    (F-11's way: only registered sources are asked);
  - inserts each teacher's `teachers` row;
  - serves each copy's preview (JPEG, quality 92) at its `preview_url` and its full original
    (PNG) at its `file_url`, and answers ComfyUI's API at `models.comfyui.endpoint`, all through
    one `httpx.MockTransport` behind F-06's real client (`make_http_client`, live mode, the
    test's fake clock, its cache in the test's folder);
  - replaces `portraits.restore.upscale.Upscaler` and `portraits.restore.matte.Matter` with
    factories giving the world's stand-ins, so `make_copy` (which builds them from settings when
    it isn't given any) gets them;
  - makes F-17's `stub_model_client` answer `precheck` and `draft_check` from the specs (and
    refuse any other step: every grouping here is settled in code, so `same_photo` is never
    asked);
  - builds the context with F-04's `make_test_ctx`: an in-memory database, the fake clock, a
    silent log, F-37's `temp_archive_store(tmp_path)`, settings with every path in `tmp_path`.
- `World`: `ctx`, `clock`, `models` (the stub), `server`, `events` (what happened, in order, as
  tuples; see `World.events`), `copies` (copy key -> `BuiltCopy`), and helpers to read the
  records (`portraits()`, `record(portrait_id)`, `set_aside()`, `photograph_of(key)`, ...).

ComfyUI's stand-in answers with the uploaded image enlarged 2x (cubic): a faithful copy that
aligns and passes the drift check. A `CopySpec(comfy="fail")` makes `/prompt` answer HTTP 500 for
that copy (the edit fallback is then unavailable).
"""

from __future__ import annotations

import email.parser
import email.policy
import hashlib
import io
import json
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import cv2
import httpx
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
FAKE_PREFIX = "f23_fake_"
MODULE_NAME = "f23_world"  # the name the tests load this file under (in sys.modules)

COMFY = "http://127.0.0.1:8188"
CONTACT = "portraits-tests@example.org"
RUN_ID = 23

BASE_W, BASE_H = 450, 600
STEP_PX = 8  # each photograph in a world is 8 px wider and taller than the one before

LICENCES = {
    "public_domain": ("Public domain", None, 1, "tier1"),
    "no_known_restrictions": (
        "No known restrictions on publication",
        "https://www.loc.gov/rr/print/res/rights.html",
        1,
        "tier1",
    ),
    "cc_by": ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/", 2, "tier2"),
    "cc_by_sa": ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/", 2, "tier2"),
}

HOSTS = {
    "commons": ("upload.wikimedia.org",),
    "loc": ("tile.loc.gov",),
    "wellcome": ("iiif.wellcomecollection.org",),
}

DRAFT_PASS = {
    "outline": {"score": 5, "pass": True, "note": "thin and even, just outside the figure"},
    "cutout": {"score": 4, "pass": True, "note": "no background left"},
    "texture": {"score": 5, "pass": True, "note": "even dots, no moire"},
    "likeness": {"score": 4, "pass": True, "note": "the same sitter as image 1"},
    "crop": {"score": 4, "pass": True, "note": "head near the top, shoulders off the bottom"},
    "pass": True,
    "notes": "F-23 stub: a clean draft.",
}


def draft_answer(*failed: str, note_criterion: bool = False) -> dict:
    """A draft-check answer in draftcheck.md's shape, failing the named criteria."""
    out = json.loads(json.dumps(DRAFT_PASS))
    for name in failed:
        out[name] = {"score": 2, "pass": False, "note": f"F-23 stub: {name} fails"}
    if failed:
        out["pass"] = False
        out["notes"] = "F-23 stub: fails " + ", ".join(failed)
    if note_criterion:
        out["try_again"] = {"score": 4, "pass": True, "note": "the note is addressed"}
    return out


# --- the pictures ------------------------------------------------------------------------------


def portrait(seed: int, w: int = BASE_W, h: int = BASE_H):
    """A synthetic portrait: (rgb uint8 h x w x 3, figure mask float32 0..1, face box
    [x0, y0, x1, y1] in its pixels). The geometry scales with the size; the texture follows
    `seed`."""
    rng = np.random.default_rng(seed)
    sx, sy = w / 600, h / 800  # the geometry is drawn for 600 x 800 and scaled

    def smooth(sigma, amp):
        n = rng.normal(0, 1, (h, w)).astype(np.float32)
        n = cv2.GaussianBlur(n, (0, 0), sigma * sx)
        return n / (n.std() + 1e-6) * amp

    bg = 0.78 + smooth(40, 0.05) + smooth(6, 0.02)
    mask = np.zeros((h, w), np.uint8)
    cx, cy = round(300 * sx), round(300 * sy)
    ax, ay = round(115 * sx), round(145 * sy)
    cv2.ellipse(mask, (cx, cy), (ax, ay), 0, 0, 360, 255, -1)
    cv2.rectangle(
        mask, (cx - round(60 * sx), cy + ay - round(40 * sy)),
        (cx + round(60 * sx), cy + ay + round(40 * sy)), 255, -1,
    )
    pts = np.array(
        [
            [cx - 110 * sx, cy + ay + 15 * sy],
            [cx + 110 * sx, cy + ay + 15 * sy],
            [cx + 260 * sx, cy + ay + 110 * sy],
            [w, h],
            [0, h],
            [cx - 260 * sx, cy + ay + 110 * sy],
        ],
        np.int32,
    )
    cv2.fillPoly(mask, [pts], 255)
    m = mask.astype(np.float32) / 255
    fig = 0.35 + smooth(25, 0.08) + smooth(4, 0.05)
    face = np.zeros((h, w), np.float32)
    cv2.ellipse(face, (cx, cy), (ax - round(15 * sx), ay - round(15 * sy)), 0, 0, 360, 1, -1)
    fig = fig + face * 0.25
    g = np.clip(bg * (1 - m) + fig * m, 0, 1)
    rgb = np.clip(g[..., None] * np.array([1.0, 0.97, 0.9], np.float32), 0, 1)
    rgb8 = (rgb * 255 + 0.5).astype(np.uint8)
    box = [cx - 0.72 * ax, cy - 0.75 * ay, cx + 0.72 * ax, cy + 0.95 * ay]
    return rgb8, m, box


def bad_mask(h: int, w: int) -> np.ndarray:
    """A cut-out that breaks PIP-19 (a small blob around the face only: too little fill and
    nothing at the bottom edge)."""
    m = np.zeros((h, w), np.float32)
    cv2.ellipse(m, (w // 2, int(h * 0.37)), (w // 8, h // 10), 0, 0, 360, 1.0, -1)
    return m


def jpeg(rgb: np.ndarray, quality: int = 92) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgb), "RGB").save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def png(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    a = np.ascontiguousarray(rgb)
    Image.fromarray(a, "L" if a.ndim == 2 else "RGB").save(buf, "PNG")
    return buf.getvalue()


def image_size(data: bytes) -> tuple[int, int]:
    """(height, width) of an image file's bytes."""
    with Image.open(io.BytesIO(data)) as im:
        return im.size[1], im.size[0]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- the specs ---------------------------------------------------------------------------------


@dataclass
class CopySpec:
    """One copy of a photograph, as a source hands it over.

    - `key`: the test's name for it (unique in the world); also its made-up source id's tail;
    - `source`: `commons`, `loc` or `wellcome`; `licence`: a key of `LICENCES` (tier from it);
    - `matched_by`: `wikidata_p18` makes the photograph the best-known one; else `name_dates`;
    - `scale`: the copy's size against its photograph's (1.0 the photograph itself);
    - `sized`: whether the source gives the original's width and height (False: None, None);
    - `date`: the source's date text (None: none);
    - `precheck`: overrides of the pre-check's canned answer for this copy (merged into the
      pass answer); `face_frac`: the face box as fractions, when it must differ from the
      picture's own;
    - `drafts`: the draft check's answers for this copy, one per draft check of it in order
      (the last repeats): `"pass"`, a tuple of failing criteria, a dict (the answer itself) or an
      exception instance (raised);
    - `upscale`: `"good"` (x4, faithful) or `"noise"` (a copy that can't be aligned);
    - `matte`: `"good"` (the figure) or `"bad"` (breaks PIP-19), for every picture of this copy;
    - `comfy`: `"ok"` (an aligned 2x copy) or `"fail"` (HTTP 500 on `/prompt`).
    """

    key: str
    source: str = "loc"
    licence: str = "no_known_restrictions"
    matched_by: str = "name_dates"
    scale: float = 1.0
    sized: bool = True
    date: str | None = None
    precheck: dict = field(default_factory=dict)
    face_frac: list[float] | None = None
    drafts: list = field(default_factory=lambda: ["pass"])
    upscale: str = "good"
    matte: str = "good"
    comfy: str = "ok"


@dataclass
class PhotoSpec:
    """One photograph: its copies (the first is the photograph itself unless scaled) and an
    optional base size (default: the world gives each photograph its own)."""

    key: str
    copies: list[CopySpec]
    size: tuple[int, int] | None = None  # (w, h)


@dataclass
class TeacherSpec:
    teacher_id: str
    name: str
    born: int | None
    died: int | None
    photos: list[PhotoSpec]
    aliases: list[str] = field(default_factory=list)
    wikidata_qid: str | None = None


def standard_teachers() -> list[TeacherSpec]:
    """The shared world's three teachers.

    - `charles-fillmore` (1854-1948), five different photographs (F-23's main example):
      `cf-p18` Commons, Wikidata's P18, 1900, tier 1; `cf-1905` LoC, tier 1, the largest;
      `cf-1920` LoC, tier 1; `cf-1935` Wellcome, CC BY (tier 2); `cf-undated` Commons, tier 1,
      no date and no age estimate. The choice is P18 (1900), then 1920 (1905 is only 5 years
      away), then 1935; neither 1905 nor the undated one is drafted.
    - `emma-curtis-hopkins` (1849-1925), two photographs: `eh-p18` (P18, source date
      "c. 1890", the pre-check's estimate 60 ignored) and `eh-estimate` (no date, the pre-check
      estimates 50: 1899, from the estimate).
    - `ernest-holmes` (1887-1960), four photographs (F-23's failure example): `eo-p18` (P18,
      1925), `eo-1940` (the best quality; its drafts fail twice), `eo-1950` and `eo-1912`.
      The choice is P18, 1940, 1950; 1940 fails twice and is set aside, and 1912 takes its
      place.
    """
    return [
        TeacherSpec(
            "charles-fillmore",
            "Charles Fillmore",
            1854,
            1948,
            aliases=["Charles Sherlock Fillmore"],
            wikidata_qid="Q9900002301",
            photos=[
                PhotoSpec("cf-p18", [CopySpec("cf-p18", source="commons",
                                              licence="public_domain",
                                              matched_by="wikidata_p18", date="1900")]),
                PhotoSpec("cf-1905", [CopySpec("cf-1905", date="1905")], size=(538, 714)),
                PhotoSpec("cf-1920", [CopySpec("cf-1920", date="1920")]),
                PhotoSpec("cf-1935", [CopySpec("cf-1935", source="wellcome", licence="cc_by",
                                               date="1935")]),
                PhotoSpec("cf-undated", [CopySpec("cf-undated", source="commons",
                                                  licence="public_domain",
                                                  precheck={"estimated_age": None,
                                                            "age_range": None})]),
            ],
        ),
        TeacherSpec(
            "emma-curtis-hopkins",
            "Emma Curtis Hopkins",
            1849,
            1925,
            wikidata_qid="Q9900002302",
            photos=[
                PhotoSpec("eh-p18", [CopySpec("eh-p18", source="commons",
                                              licence="public_domain",
                                              matched_by="wikidata_p18", date="c. 1890",
                                              precheck={"estimated_age": 60})]),
                PhotoSpec("eh-estimate", [CopySpec("eh-estimate",
                                                   precheck={"estimated_age": 50,
                                                             "age_range": [45, 55]})]),
            ],
        ),
        TeacherSpec(
            "ernest-holmes",
            "Ernest Holmes",
            1887,
            1960,
            wikidata_qid="Q9900002303",
            photos=[
                PhotoSpec("eo-p18", [CopySpec("eo-p18", source="commons",
                                              licence="public_domain",
                                              matched_by="wikidata_p18", date="1925")]),
                PhotoSpec("eo-1940", [CopySpec("eo-1940", date="1940",
                                               drafts=[("likeness",), ("likeness",)])],
                          size=(546, 722)),
                PhotoSpec("eo-1950", [CopySpec("eo-1950", date="1950")], size=(542, 718)),
                PhotoSpec("eo-1912", [CopySpec("eo-1912", source="wellcome", licence="cc_by",
                                               date="1912")]),
            ],
        ),
    ]


# --- the built world ---------------------------------------------------------------------------


@dataclass
class BuiltCopy:
    key: str
    photo: str
    teacher_id: str
    spec: CopySpec
    rgb: np.ndarray
    mask: np.ndarray
    box: list[float]
    h: int
    w: int
    candidate_id: str
    source_id: str
    preview_url: str
    file_url: str
    preview: bytes
    original: bytes


class WorldServer(httpx.MockTransport):
    """Serves previews and originals by URL, and answers ComfyUI's API on `COMFY`."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.files: dict[str, tuple[bytes, str]] = {}
        self.requests: list[str] = []
        self.unmatched: list[str] = []
        self.uploads: dict[str, bytes] = {}
        self.prompts: list[dict] = []
        self.results: dict[str, bytes] = {}
        self.history: dict[str, dict] = {}
        super().__init__(self._handle)

    def serve(self, url: str, data: bytes, kind: str) -> None:
        self.files[url] = (data, kind)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        if url.startswith(COMFY):
            return self._comfy(request)
        hit = self.files.get(url)
        if hit is None:
            self.unmatched.append(url)
            return httpx.Response(404, headers={"content-type": "text/plain"}, content=b"no")
        key, kind = self.world.url_keys.get(url, (None, None))
        if key is not None:
            self.world.events.append((kind, key))
        data, ctype = hit
        return httpx.Response(200, headers={"content-type": ctype}, content=data)

    # -- ComfyUI ------------------------------------------------------------------------------

    def _json(self, status: int, doc: Any) -> httpx.Response:
        return httpx.Response(status, headers={"content-type": "application/json"},
                              content=json.dumps(doc).encode())

    def _comfy(self, request: httpx.Request) -> httpx.Response:
        parts = urlsplit(str(request.url))
        path = parts.path
        if request.method == "POST" and path == "/upload/image":
            data = _multipart_file(request.headers.get("content-type", ""), request.read())
            name = f"f23-upload-{len(self.uploads)}.png"
            self.uploads[name] = data
            return self._json(200, {"name": name, "subfolder": "", "type": "input"})
        if request.method == "POST" and path == "/prompt":
            body = json.loads(request.read().decode("utf-8"))
            self.prompts.append(body)
            workflow = body.get("prompt") or {}
            names = [v for _, v in _walk_strings(workflow) if v in self.uploads]
            upload = self.uploads[names[0]] if names else b""
            key = self.world.key_for_size(image_size(upload)) if upload else None
            self.world.events.append(("comfy", key))
            spec = self.world.copies[key].spec if key in self.world.copies else None
            if spec is not None and spec.comfy == "fail":
                return self._json(500, {"error": {"type": "server_error",
                                                  "message": "F-23 stand-in failure"},
                                        "node_errors": {}})
            n = len(self.prompts) - 1
            prompt_id = f"f23-prompt-{n}"
            result = f"f23-result-{n}.png"
            with Image.open(io.BytesIO(upload)) as im:
                a = np.asarray(im.convert("RGB"))
            big = cv2.resize(a, (a.shape[1] * 2, a.shape[0] * 2), interpolation=cv2.INTER_CUBIC)
            self.results[result] = png(big)
            save = [k for k, v in workflow.items() if v.get("class_type") == "SaveImage"]
            node = save[0] if save else "9"
            self.history[prompt_id] = {
                prompt_id: {
                    "prompt": [],
                    "outputs": {node: {"images": [{"filename": result, "subfolder": "",
                                                   "type": "output"}]}},
                    "status": {"status_str": "success", "completed": True, "messages": []},
                }
            }
            return self._json(200, {"prompt_id": prompt_id, "number": n, "node_errors": {}})
        if request.method == "GET" and path.startswith("/history/"):
            return self._json(200, self.history.get(path.rsplit("/", 1)[1], {}))
        if request.method == "GET" and path == "/view":
            name = (parse_qs(parts.query).get("filename") or [""])[0]
            data = self.results.get(name)
            if data is None:
                return self._json(404, {"error": "no such file"})
            return httpx.Response(200, headers={"content-type": "image/png"}, content=data)
        if request.method == "POST" and path in ("/interrupt", "/queue"):
            return httpx.Response(200, content=b"")
        return self._json(404, {"error": "not found"})


def _walk_strings(node: Any, path: str = ""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk_strings(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk_strings(v, f"{path}/{i}")
    elif isinstance(node, str):
        yield path, node


def _multipart_file(content_type: str, raw: bytes) -> bytes:
    head = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1")
    msg = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(head + raw)
    for part in msg.iter_parts() if msg.is_multipart() else []:
        if part.get_filename():
            return part.get_payload(decode=True) or b""
    return b""


def prompt_texts(world: World) -> list[str]:
    """Every string in every workflow sent to ComfyUI, prompt by prompt."""
    return ["\n".join(v for _, v in _walk_strings(p)) for p in world.server.prompts]


class WorldUpscaler:
    """F-56's `StubUpscaler` (x4, cubic) for a `good` copy; a picture of noise for `noise`.
    Records each copy it's given as an `("upscale", key)` event."""

    scale = 4

    def __init__(self, world: World) -> None:
        self.world = world

    def upscale(self, rgb):
        from portraits.restore.upscale import StubUpscaler

        a = np.asarray(rgb)
        key = self.world.key_for_size(a.shape[:2])
        self.world.events.append(("upscale", key))
        copy = self.world.copies.get(key)
        if copy is not None and copy.spec.upscale == "noise":
            rng = np.random.default_rng(7)
            h, w = a.shape[:2]
            return rng.random((h * 4, w * 4, 3)).astype(np.float32)
        return StubUpscaler().upscale(rgb)


class WorldMatter:
    """BiRefNet's stand-in: the copy's own figure (or a bad cut-out) at the picture's size.
    Records each copy it's given as a `("matte", key)` event."""

    def __init__(self, world: World) -> None:
        self.world = world

    def matte(self, rgb):
        a = np.asarray(rgb)
        h, w = a.shape[:2]
        key = self.world.key_for_size((h, w))
        self.world.events.append(("matte", key))
        copy = self.world.copies.get(key)
        if copy is None:
            raise AssertionError(f"F-23 world: no copy matches a picture of {h} x {w}")
        m = copy.mask if copy.spec.matte == "good" else bad_mask(copy.h, copy.w)
        out = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
        return np.clip(out, 0, 1).astype(np.float32)


@dataclass
class World:
    ctx: Any = None
    clock: Any = None
    models: Any = None
    server: WorldServer | None = None
    store: Any = None
    teachers: dict[str, TeacherSpec] = field(default_factory=dict)
    copies: dict[str, BuiltCopy] = field(default_factory=dict)
    sizes: dict[tuple[int, int], str] = field(default_factory=dict)
    url_keys: dict[str, tuple[str, str]] = field(default_factory=dict)
    # in order: ("preview", key), ("download", key), ("precheck", key), ("draft_check", key),
    # ("upscale", key), ("matte", key), ("comfy", key)
    events: list[tuple] = field(default_factory=list)
    found: dict[str, dict[str, list]] = field(default_factory=dict)  # teacher -> source -> cands
    draft_counts: dict[str, int] = field(default_factory=dict)

    # -- identifying a copy by a picture's size -----------------------------------------------

    def key_for_size(self, hw) -> str | None:
        h, w = int(hw[0]), int(hw[1])
        for k in (1, 2, 4):
            if h % k == 0 and w % k == 0 and (h // k, w // k) in self.sizes:
                return self.sizes[(h // k, w // k)]
        return None

    def key_of_request(self, request) -> str | None:
        return self.key_for_size(image_size(request.images[0])) if request.images else None

    # -- reading what happened ----------------------------------------------------------------

    def of(self, kind: str) -> list[str]:
        """The copy keys of every event of `kind`, in order."""
        return [e[1] for e in self.events if e[0] == kind]

    def requests(self, step: str) -> list:
        return [r for r in self.models.requests if r.step == step]

    def rows(self, sql: str, params=()) -> list[dict]:
        cur = self.ctx.db.execute(sql, params)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]

    def portraits(self, teacher_id: str | None = None, *, statuses=("waiting",)) -> list[dict]:
        """The teacher's portraits rows with one of `statuses`, by their number."""
        rows = self.rows(
            "SELECT * FROM portraits WHERE (? IS NULL OR teacher_id = ?)",
            (teacher_id, teacher_id),
        )
        rows = [r for r in rows if r["status"] in statuses]
        return sorted(rows, key=lambda r: int(r["portrait_id"].rsplit("-", 1)[1]))

    def key_of_candidate(self, candidate_id: str) -> str:
        return next(c.key for c in self.copies.values() if c.candidate_id == candidate_id)

    def key_of_portrait(self, portrait_id: str) -> str:
        """The copy key of a portrait's original (its `candidate_id`)."""
        row = self.ctx.db.execute(
            "SELECT candidate_id FROM portraits WHERE portrait_id = ?", (portrait_id,)
        ).fetchone()
        return self.key_of_candidate(row[0])

    def portrait_keys(self, teacher_id: str) -> list[str]:
        """The copy key of each of the teacher's waiting portraits, by portrait number."""
        return [self.key_of_candidate(r["candidate_id"]) for r in self.portraits(teacher_id)]

    def photograph_of(self, key: str) -> str | None:
        row = self.ctx.db.execute(
            "SELECT photograph_id FROM candidates WHERE candidate_id = ?",
            (self.copies[key].candidate_id,),
        ).fetchone()
        return None if row is None else row[0]

    def set_aside(self, teacher_id: str | None = None) -> dict[str, dict]:
        """Set-aside photographs as {photograph_id: row}."""
        rows = self.rows(
            "SELECT * FROM photographs WHERE set_aside_reason IS NOT NULL"
            " AND (? IS NULL OR teacher_id = ?)",
            (teacher_id, teacher_id),
        )
        return {r["photograph_id"]: r for r in rows}

    def is_photo_set_aside(self, key: str) -> bool:
        return self.photograph_of(key) in self.set_aside()

    def record(self, portrait_id: str) -> dict:
        teacher = portrait_id.rsplit("-", 1)[0]
        rel = f"portraits/{teacher}/{portrait_id}/record.json"
        return json.loads(self.store.get(rel).decode("utf-8"))

    def counts(self) -> dict[str, int]:
        return {t: self.ctx.db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("portraits", "candidates", "changes", "photographs", "files")}


# --- building -----------------------------------------------------------------------------------


def _urls(source: str, source_id: str) -> tuple[str, str, str]:
    slug = source_id.replace(" ", "_").replace(":", "_")
    base = {
        "commons": f"https://upload.wikimedia.org/wikipedia/commons/2/23/{slug}",
        "loc": f"https://tile.loc.gov/storage-services/service/pnp/f23/{slug}",
        "wellcome": f"https://iiif.wellcomecollection.org/image/{slug}",
    }[source]
    item = {
        "commons": f"https://commons.wikimedia.org/wiki/{source_id.replace(' ', '_')}",
        "loc": f"https://www.loc.gov/item/{source_id}/",
        "wellcome": f"https://wellcomecollection.org/works/{source_id}",
    }[source]
    return item, f"{base}/full/!1600,1600/0/default.jpg", f"{base}/original.png"


def _source_id(source: str, key: str) -> str:
    return {
        "commons": f"File:F23 {key}.png",
        "loc": f"f23-{key}",
        "wellcome": f"f23w-{key}",
    }[source]


def _candidate(copy: BuiltCopy, teacher: TeacherSpec) -> Any:
    from portraits.sources.registry import FoundCandidate

    spec = copy.spec
    licence, licence_url, tier, verdict = LICENCES[spec.licence]
    item, _, _ = _urls(spec.source, copy.source_id)
    return FoundCandidate(
        source=spec.source,
        source_id=copy.source_id,
        item_url=item,
        file_url=copy.file_url,
        width=copy.w if spec.sized else None,
        height=copy.h if spec.sized else None,
        mime="image/png",
        format="png",
        preview_url=copy.preview_url,
        title=f"F-23 fixture {copy.key}",
        creator="Unknown photographer",
        date=spec.date,
        verdict=verdict,
        verdict_reason="F-23 fixture",
        licence=licence,
        licence_kind=spec.licence,
        licence_tier=tier,
        licence_url=licence_url,
        credit=f"Unknown photographer, {spec.source}, {licence}",
        matched_by=spec.matched_by,
        matched_to=teacher.wikidata_qid or teacher.name,
        match_evidence=f"F-23 fixture: {spec.matched_by}",
        raw_record={"fixture": copy.key},
    )


def _write_fake_sources(monkeypatch, folder: Path, names: list[str]) -> None:
    import portraits.sources.registered as registered

    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / f"{FAKE_PREFIX}{name}.py").write_text(
            textwrap.dedent(
                f"""
                import sys

                from portraits.sources.registry import RegisteredSource


                def _find(client, teacher):
                    return sys.modules[{MODULE_NAME!r}].CURRENT.find_for({name!r}, teacher)


                def _fetch_by_id(client, item_id):
                    return None


                SOURCE = RegisteredSource(
                    name={name!r},
                    hosts={HOSTS[name]!r},
                    find=_find,
                    fetch_by_id=_fetch_by_id,
                )
                """
            ),
            encoding="utf-8",
        )
    forget_fakes()
    monkeypatch.setattr(registered, "__path__", [str(folder)])


def forget_fakes() -> None:
    for key in [k for k in sys.modules if k.rsplit(".", 1)[-1].startswith(FAKE_PREFIX)]:
        sys.modules.pop(key, None)


class _Finder:
    def __init__(self, world: World) -> None:
        self.world = world

    def find_for(self, source: str, teacher: Any) -> list:
        tid = getattr(teacher, "teacher_id", None)
        return list(self.world.found.get(tid, {}).get(source, []))


CURRENT: _Finder | None = None


def _precheck_answer(copy: BuiltCopy, teacher: TeacherSpec) -> dict:
    frac = copy.spec.face_frac or [
        round(copy.box[0] / copy.w, 4),
        round(copy.box[1] / copy.h, 4),
        round(copy.box[2] / copy.w, 4),
        round(copy.box[3] / copy.h, 4),
    ]
    answer = {
        "one_person": True,
        "face_fully_visible": True,
        "face_box": frac,
        "caption_text": None,
        "caption_names": None,
        "damage": "light",
        "medium": "photograph",
        "printed_dot_pattern": False,
        "estimated_age": 45,
        "age_range": [40, 50],
        "verdict": "pass",
        "reasons": [],
    }
    answer.update(copy.spec.precheck)
    return answer


def _draft_answer(world: World, key: str, note: str | None) -> Any:
    """The copy's next draft-check answer; with a `try_again` note, the note's criterion (F-21)
    is added, passing."""
    copy = world.copies[key]
    n = world.draft_counts.get(key, 0)
    world.draft_counts[key] = n + 1
    seq = copy.spec.drafts or ["pass"]
    item = seq[min(n, len(seq) - 1)]
    if isinstance(item, BaseException):
        return item
    if isinstance(item, dict):
        out = json.loads(json.dumps(item))
        if note and "try_again" not in out:
            out["try_again"] = draft_answer(note_criterion=True)["try_again"]
        return out
    failed = () if item == "pass" else tuple(item)
    return draft_answer(*failed, note_criterion=bool(note))


def build(tmp_path: Path, monkeypatch, teachers: list[TeacherSpec], *, overrides=None,
          start_index: int = 0) -> World:
    """The world for one test; see the module docstring."""
    global CURRENT
    from portraits.config import load_settings, read_env
    from portraits.context import FakeClock, make_test_ctx
    from portraits.db.store import open_test_db
    from portraits.files import temp_archive_store
    from portraits.models.stub import stub_model_client
    from portraits.net.client import make_http_client

    world = World()
    world.teachers = {t.teacher_id: t for t in teachers}

    # settings and secrets in the test's folder
    env_file = tmp_path / "secrets.env"
    env_file.write_text(f"USER_AGENT_CONTACT={CONTACT}\n", encoding="utf-8")
    env_file.chmod(0o600)
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(env_file))
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(tmp_path / "no-local-settings.toml"))
    for var in ("LIBRARY_API_URL", "PORTRAITS_DB", "PORTRAITS_ARCHIVE", "PORTRAITS_WORK"):
        monkeypatch.delenv(var, raising=False)
    ov = {
        "paths.db": str(tmp_path / "db" / "portraits.db"),
        "paths.archive_root": str(tmp_path / "archive"),
        "paths.work_dir": str(tmp_path / "work"),
        "paths.models_dir": str(tmp_path / "models"),
        "paths.busy_dir": str(tmp_path / "run" / "busy.d"),
        "paths.call_marker": str(tmp_path / "run" / "call-on"),
        "models.comfyui.endpoint": COMFY,
    }
    ov.update(overrides or {})
    settings = load_settings(overrides=ov)
    env = read_env(env_file)

    # the pictures, each copy its own size
    index = start_index
    used: set[tuple[int, int]] = set()
    for t in teachers:
        world.found[t.teacher_id] = {}
        for photo in t.photos:
            w, h = photo.size or (BASE_W + STEP_PX * index, BASE_H + STEP_PX * index)
            index += 1
            seed = 2300 + index
            rgb, mask, box = portrait(seed, w, h)
            for spec in photo.copies:
                if spec.scale == 1.0:
                    c_rgb, c_mask, c_box, cw, ch = rgb, mask, box, w, h
                else:
                    cw, ch = round(w * spec.scale), round(h * spec.scale)
                    c_rgb = cv2.resize(rgb, (cw, ch), interpolation=cv2.INTER_AREA)
                    c_mask = cv2.resize(mask, (cw, ch), interpolation=cv2.INTER_LINEAR)
                    c_box = [v * spec.scale for v in box]
                for k in (1, 2, 4):
                    if (ch * k, cw * k) in used:
                        raise AssertionError(f"F-23 world: two copies share a size ({spec.key})")
                    used.add((ch * k, cw * k))
                source_id = _source_id(spec.source, spec.key)
                _, preview_url, file_url = _urls(spec.source, source_id)
                from portraits.sources.rights_log import candidate_id_for

                built = BuiltCopy(
                    key=spec.key, photo=photo.key, teacher_id=t.teacher_id, spec=spec,
                    rgb=c_rgb, mask=c_mask, box=c_box, h=ch, w=cw,
                    candidate_id=candidate_id_for(spec.source, source_id), source_id=source_id,
                    preview_url=preview_url, file_url=file_url,
                    preview=jpeg(c_rgb), original=png(c_rgb),
                )
                if spec.key in world.copies:
                    raise AssertionError(f"F-23 world: copy key {spec.key} used twice")
                world.copies[spec.key] = built
                world.sizes[(ch, cw)] = spec.key
                world.found[t.teacher_id].setdefault(spec.source, []).append(
                    _candidate(built, t)
                )

    # the server
    server = WorldServer(world)
    for c in world.copies.values():
        server.serve(c.preview_url, c.preview, "image/jpeg")
        server.serve(c.file_url, c.original, "image/png")
        world.url_keys[c.preview_url] = (c.key, "preview")
        world.url_keys[c.file_url] = (c.key, "download")
    world.server = server

    # the fake sources
    CURRENT = _Finder(world)
    sources = sorted({c.spec.source for c in world.copies.values()} | {"commons"})
    _write_fake_sources(monkeypatch, tmp_path / "fake_sources", sources)

    # the chain's two models
    import portraits.restore.matte as matte_mod
    import portraits.restore.upscale as upscale_mod

    monkeypatch.setattr(upscale_mod, "Upscaler", lambda *a, **k: WorldUpscaler(world))
    monkeypatch.setattr(matte_mod, "Matter", lambda *a, **k: WorldMatter(world))

    # the check model
    def precheck(request):
        key = world.key_of_request(request)
        world.events.append(("precheck", key))
        if key is None:
            raise AssertionError("F-23 world: a pre-check of a picture no copy matches")
        copy = world.copies[key]
        return _precheck_answer(copy, world.teachers[copy.teacher_id])

    def draft_check(request):
        key = world.key_of_request(request)
        world.events.append(("draft_check", key))
        if key is None:
            raise AssertionError("F-23 world: a draft check of an original no copy matches")
        return _draft_answer(world, key, getattr(request, "note", None))

    world.models = stub_model_client({"precheck": precheck, "draft_check": draft_check})

    # the context
    world.clock = FakeClock()
    http = make_http_client(settings, env, mode="live", transport=server, clock=world.clock,
                            cache_dir=tmp_path / "work" / "http-cache")
    (tmp_path / "archive").mkdir(parents=True, exist_ok=True)
    world.store = temp_archive_store(tmp_path)
    db = open_test_db()
    for t in teachers:
        db.execute(
            "INSERT INTO teachers (teacher_id, name, aliases, born, died, wikidata_qid,"
            " key_works) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (t.teacher_id, t.name, json.dumps(t.aliases), t.born, t.died, t.wikidata_qid,
             "[]"),
        )
    db.execute("INSERT INTO runs (run_id, kind, started_by, started) VALUES (?, 'run', 'test', ?)",
               (RUN_ID, "2026-12-09T02:00:00.000000Z"))
    db.commit()
    world.ctx = make_test_ctx(settings=settings, env=env, clock=world.clock, http=http,
                              models=world.models, store=world.store, db=db)
    return world


def teacher_row(world: World, teacher_id: str) -> Any:
    """The teacher as F-11 reads it: an object with the `teachers` row's columns."""
    from types import SimpleNamespace

    row = world.rows("SELECT * FROM teachers WHERE teacher_id = ?", (teacher_id,))[0]
    row["aliases"] = json.loads(row["aliases"] or "[]")
    row["key_works"] = json.loads(row["key_works"] or "[]")
    row.setdefault("notes", None)
    return SimpleNamespace(**row)
