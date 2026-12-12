"""Batch B4b, regression tests for Gemini Neon's finding 4.9 (PIP-25, RUN-15).

Neon 4.9: (1) when `restore.edit_fallback.time_limit_s` passes, `edit_locally` gives up without
telling ComfyUI, so the stalled Qwen-Image-Edit job keeps the worker card busy; (2) every image is
uploaded as the fixed name `portraits-enhance.png` with overwrite on; (3) a `/history/<id>` entry
that isn't finished yet (`status.completed` false, no error) ends the wait at once ("named no
image") instead of being polled again. The accepted fix: on time-out, `/interrupt` and a queue
delete through `ctx.http`; a hash in the upload's name; an unfinished history entry keeps polling.

Shapes fixed here (the plainest form where the triage is silent; ComfyUI's documented API):
- On the time-out, before raising, `edit_locally` sends `POST {endpoint}/interrupt` and
  `POST {endpoint}/queue` with JSON `{"delete": [<prompt_id>]}`, both through `ctx.http` (any
  of its methods). They're best effort: real ComfyUI answers them with HTTP 200 and an empty body
  (not JSON), and an HTTP error from them changes nothing; either way the time-out's
  `EditFallbackUnavailable` (naming `time_limit_s`) is what's raised. A copy made in time sends
  neither.
- The uploaded file's name carries the first 12 hex digits of the image's SHA-256
  (`hashlib.sha256(image).hexdigest()[:12]`), so two different images never share a name; it's
  never the fixed `portraits-enhance.png`.
- A history entry whose `status.completed` is false (and whose `status_str` isn't `"error"`) is
  not finished: `edit_locally` polls again, within the time limit, and returns the image once the
  entry is finished. (F-19's locked test keeps `status_str == "error"` an error.)
The fake ComfyUI is `tests/fixtures/b4b/b4b_helpers.py`'s `ControlComfyUI`, hand-made.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "b4b" / "b4b_helpers.py"


def load_helpers():
    name = "b4b_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


B = load_helpers()
H = B.F19
pytestmark = pytest.mark.loopback


def _edit():
    from portraits.restore import edit_fallback

    return edit_fallback


def _ctx(tmp_path, monkeypatch, comfy, overrides=None):
    ov = {"models.comfyui.endpoint": comfy.endpoint, **(overrides or {})}
    settings, env = H.settings_and_env(tmp_path, monkeypatch, ov)
    clock = H.fake_clock()
    http = H.ClientSpy(H.http_client(settings, env, clock, tmp_path))
    return H.make_ctx(settings, env, clock=clock, http=http)


def _image(value: float) -> bytes:
    return H.to_png(np.full((32, 32, 3), value))


# --- part 1: a time-out tells ComfyUI to stop ---------------------------------------------------


@pytest.mark.parametrize("control_status", [200, 500])
def test_b4b_a_time_out_interrupts_comfyui_and_deletes_the_queued_prompt(
    control_status, tmp_path, monkeypatch
):
    """Neon 4.9 (1): on the time limit, edit_locally sends ComfyUI /interrupt and a /queue
    delete of its prompt through ctx.http, best effort: with ComfyUI's empty 200 answer or an
    HTTP 500, the time-out's EditFallbackUnavailable is what's raised."""
    with B.ControlComfyUI(_image(0.1), mode="never_done", control_status=control_status) as comfy:
        ctx = _ctx(tmp_path, monkeypatch, comfy, {"restore.edit_fallback.time_limit_s": 30.0})
        with pytest.raises(_edit().EditFallbackUnavailable) as err:
            H.run_with_limit(
                lambda: _edit().edit_locally(ctx, _image(0.5), prompt="p", seed=1)
            )
        controls = list(comfy.controls)
        urls = [url for _, url in ctx.http.calls]
    assert "time_limit_s" in str(err.value)
    paths = [p for p, _ in controls]
    assert "/interrupt" in paths, controls
    deletes = [body for p, body in controls if p == "/queue"]
    assert deletes, controls
    assert any(
        isinstance(b, dict) and b.get("delete") == ["f19-prompt-0"] for b in deletes
    ), deletes
    # through the one client
    assert f"{comfy.endpoint}/interrupt" in urls
    assert f"{comfy.endpoint}/queue" in urls
    assert comfy.views() == []


def test_b4b_a_copy_made_in_time_sends_no_interrupt(tmp_path, monkeypatch):
    """Neon 4.9 (1): only a time-out interrupts; a finished copy sends neither control request."""
    result = _image(0.7)
    with B.ControlComfyUI(result, pending_polls=1) as comfy:
        ctx = _ctx(tmp_path, monkeypatch, comfy)
        got = H.run_with_limit(lambda: _edit().edit_locally(ctx, _image(0.5), prompt="p", seed=1))
        assert comfy.controls == []
    assert got == result


# --- part 2: the upload's name carries the image's hash -----------------------------------------


def test_b4b_the_upload_name_carries_the_images_hash(tmp_path, monkeypatch):
    """Neon 4.9 (2): the uploaded file's name carries sha256(image)[:12], so two different images
    get different names, and it's never the fixed portraits-enhance.png."""
    one, two = _image(0.2), _image(0.8)
    with B.ControlComfyUI(_image(0.6)) as comfy:
        ctx = _ctx(tmp_path, monkeypatch, comfy)
        for image in (one, two):
            H.run_with_limit(lambda image=image: _edit().edit_locally(ctx, image, prompt="p",
                                                                      seed=3))
        names = [u["filename"] for u in comfy.uploads]
    assert len(names) == 2
    assert hashlib.sha256(one).hexdigest()[:12] in names[0], names
    assert hashlib.sha256(two).hexdigest()[:12] in names[1], names
    assert names[0] != names[1]
    assert "portraits-enhance.png" not in names


# --- part 3: an unfinished history entry is polled again ----------------------------------------


def test_b4b_an_unfinished_history_entry_keeps_polling(tmp_path, monkeypatch):
    """Neon 4.9 (3): a /history entry with status.completed false (no error, no outputs yet) is
    polled again instead of failing "no image"; the image comes once the entry is finished."""
    result = _image(0.4)
    with B.ControlComfyUI(result, partial_polls=2) as comfy:
        ctx = _ctx(tmp_path, monkeypatch, comfy)
        got = H.run_with_limit(lambda: _edit().edit_locally(ctx, _image(0.5), prompt="p", seed=2))
        polls = comfy.polls()
        views = comfy.views()
    assert got == result
    assert polls >= 3
    assert len(views) == 1
