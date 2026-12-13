"""Batch D4's test helpers: F-28's trial world (read-only) with hooks on the model calls and the
clock, a guard for SIGTERM, unreadable pictures made in code, and B3a's install stand-in.

Nothing here is product code, and nothing is recorded. Loaded by D4's regression tests by file
path, under the module name `d4_helpers`.

- `h`: F-28's helpers (`tests/fixtures/f28/f28_helpers.py`, loaded under `f28_helpers`, as F-28's
  own tests load it); `W`: F-23's world module through it. `b3a()`: B3a's helpers
  (`simulate_install`, `probe_install`'s environment), loaded under `b3a_helpers`.
- `on_model_call(world, fn)`: before each request the model servers answer (local or cloud),
  calls `fn(n, url, body)` with `n` counting from 1; `world.call_times` keeps each request's
  time on the fake clock (taken before the server moves it).
- `on_sleep(world, monkeypatch, fn)`: after each `world.clock.sleep(s)` (which moves the fake
  clock at once), calls `fn(clock)`.
- `marker(world)`: the text of `busy.d/portraits`, or None when it isn't there.
- `card_seconds(db)`: the worker-card seconds booked in `worker_time` (every backend but `cloud`
  and `cpu`, as F-17's `check_time` counts them).
- `SigtermGuard`: a context manager that puts its own SIGTERM handler in place (so a SIGTERM the
  product doesn't catch never kills pytest), keeps each signal it got in `.hits`, and puts the
  previous handler back on exit. `.handler` is its handler.
- Pictures: `corrupt_jpeg()` (a JPEG's first bytes, then noise), `bmp(rgb)` (a real BMP: a
  format outside `imaging.io.FORMATS`), `huge_png(w, h)` (a PNG whose header says `w` x `h` and
  which holds no pixel data: over `max_decode_megapixels` by its header alone).
- `bad_world(tmp_path, monkeypatch, *, cloud, overrides, price)`: F-28's trial world for
  `BAD_TEACHERS`, with the bad files served (see `BAD_FILES`), and the survey report with one
  curated pair (`fa-one` + `fa-corrupt`, expected `different`). Returns `(world, report)`.
"""

from __future__ import annotations

import importlib.util
import io
import os
import signal
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
F28_HELPERS = REPO / "tests" / "fixtures" / "f28" / "f28_helpers.py"
B3A_HELPERS = REPO / "tests" / "fixtures" / "b3a" / "b3a_helpers.py"


def _load(name: str, path: Path):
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


h = _load("f28_helpers", F28_HELPERS)
W = h.W


def b3a():
    return _load("b3a_helpers", B3A_HELPERS)


# --- hooks ----------------------------------------------------------------------------------


def on_model_call(world, fn) -> None:
    """Call `fn(n, url, body)` before each request the model servers answer."""
    http = world.ctx.http  # F-28's ModelHttp
    inner = http._server
    world.call_times = []

    def hooked(url, body, headers):
        world.call_times.append(world.clock.now())
        fn(len(world.call_times), url, body)
        return inner(url, body, headers)

    http._server = hooked


def on_sleep(world, monkeypatch, fn) -> None:
    """Call `fn(clock)` after each sleep on the world's fake clock."""
    clock = world.clock
    real = clock.sleep

    def hooked(seconds):
        real(seconds)
        fn(clock)

    monkeypatch.setattr(clock, "sleep", hooked)


def marker(world) -> str | None:
    try:
        return (world.busy / "portraits").read_text(encoding="utf-8").strip()
    except OSError:
        return None


def card_seconds(db) -> float:
    row = db.execute(
        "SELECT COALESCE(SUM(seconds), 0) FROM worker_time WHERE backend NOT IN ('cloud', 'cpu')"
    ).fetchone()
    return float(row[0])


class SigtermGuard:
    def __init__(self) -> None:
        self.hits: list[int] = []
        self._old = None

    def handler(self, signum, frame) -> None:
        self.hits.append(signum)

    def __enter__(self) -> SigtermGuard:
        self._old = signal.signal(signal.SIGTERM, self.handler)
        return self

    def __exit__(self, *exc) -> bool:
        signal.signal(signal.SIGTERM, self._old if self._old is not None else signal.SIG_DFL)
        return False


def send_sigterm() -> None:
    """SIGTERM to this process, as `systemctl stop portraits-trial.service` sends it."""
    os.kill(os.getpid(), signal.SIGTERM)


# --- unreadable pictures --------------------------------------------------------------------


def corrupt_jpeg() -> bytes:
    rng = np.random.default_rng(54)
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + rng.integers(0, 256, 4000, np.uint8).tobytes()


def bmp(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgb, np.uint8), "RGB").save(buf, "BMP")
    return buf.getvalue()


def _chunk(kind: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))


def huge_png(width: int = 12000, height: int = 12000) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)  # 8-bit grey
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IEND", b"")


# --- a world with unreadable files ----------------------------------------------------------


def _teachers():
    return [
        h.teacher("ann-d4", ("an-good", {})),
        h.teacher("fay-d4", ("fa-one", {}), ("fa-corrupt", {})),
        h.teacher("cal-d4", ("ca-bmp", {})),
        h.teacher("deb-d4", ("de-huge", {})),
        h.teacher("eve-d4", ("ev-bad-original", {})),
    ]


GOOD = ("an-good", "fa-one")
BAD_PREVIEW = ("fa-corrupt", "ca-bmp", "de-huge")  # corrupt, unsupported, oversized previews
BAD_ORIGINAL = ("ev-bad-original",)  # a good preview, a corrupt full original
BAD_FILES = "fa-corrupt: corrupt preview; ca-bmp: BMP preview; de-huge: 144 MP preview header; " \
    "ev-bad-original: corrupt original"


def bad_world(tmp_path: Path, monkeypatch, *, cloud: bool = False, overrides=None, price=None):
    world = h.trial_world(tmp_path, monkeypatch, _teachers(), cloud=cloud, overrides=overrides,
                          price=price)
    c = world.copies
    world.server.serve(c["fa-corrupt"].preview_url, corrupt_jpeg(), "image/jpeg")
    world.server.serve(c["ca-bmp"].preview_url, bmp(c["ca-bmp"].rgb), "image/jpeg")
    world.server.serve(c["de-huge"].preview_url, huge_png(), "image/jpeg")
    world.server.serve(c["ev-bad-original"].file_url, corrupt_jpeg(), "image/png")
    curation = {"items": [], "pairs": [h.pair(world, "fa-one", "fa-corrupt", "different")]}
    return world, h.survey_report(world, curation)
