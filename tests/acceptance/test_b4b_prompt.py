"""Batch B4b, regression tests for Gemini Neon's finding 4.1 (PIP-25, PIP-03, D-79).

Neon 4.1: the edit/cloud prompt still asks Qwen-Image-Edit and the cloud image model for a flat
pure-green `#00FF00` background, a leftover of the withdrawn green-screen cut-out; BiRefNet now
makes every cut-out, and a green fringe becomes a bright halo in grey. The accepted fix: a new
prompt version that no longer asks for a green background and keeps the photograph's own
(natural) background.

Shapes fixed here (ruling 2026-12-10: the prompt is `src/portraits/models/prompts/enhance.md`,
version `"v2"`; the prototype's `enhance_keyed.md` stays in `prototype/` as history):
- `portraits.restore.route.load_prompt() -> (version, text)` stays the one reader of the enhance
  prompt; `prompt_text(note)` builds what both edit routes send.
- The text sent has no `#00FF00` and no "green" (any case), and still talks about the
  background (it says to keep it, not to replace it).
- The version is `"v2"` (not the green prompt's `"v1"`, so no copy cached under the old prompt
  is reused). Both edit routes record it: `CopyOutcome.prompt_version` and the cloud request's
  `ModelRequest.prompt_version` are `load_prompt()[0]`, and the cloud request's `prompt_name` is
  `"enhance"`.
- The prompt keeps its restoration rules (F-19's `RESTORATION_LINE` is still in it).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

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


def _route():
    from portraits.restore import route

    return route


def _no_green(text: str) -> None:
    assert "00ff00" not in text.lower(), "the prompt still asks for #00FF00"
    assert "green" not in text.lower(), "the prompt still mentions a green background"


def test_b4b_the_enhance_prompt_no_longer_asks_for_a_green_background():
    """Neon 4.1: the text both edit routes send asks for no green (#00FF00) background and keeps
    the photograph's own background; its restoration rules stay."""
    _version, body = _route().load_prompt()
    _no_green(body)
    assert "background" in body.lower()
    assert H.RESTORATION_LINE in body
    note = "the collar looks smudged"
    sent = _route().prompt_text(note)
    _no_green(sent)
    assert note in sent


def test_b4b_the_enhance_prompt_is_a_new_version():
    """Neon 4.1: the changed prompt is a new prompt version (not the green prompt's v1)."""
    version, _ = _route().load_prompt()
    assert version == "v2"
    assert _route().PROMPT_FILE.name == "enhance.md"


@pytest.mark.loopback
def test_b4b_both_edit_routes_send_the_new_prompt_and_record_its_version(tmp_path, monkeypatch):
    """Neon 4.1: the edit fallback (ComfyUI) and the cloud image model are both sent the prompt
    without the green background, and both record the new version."""
    from portraits.models.stub import stub_model_client

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, cut, face = H.example()
    ex = H.edit_copies(H.EXAMPLE, settings0)
    matter = H.SizeMatter(cut, {ex["figure"].shape[:2]: ex["figure"]})
    copy_png = H.to_png(ex["keyed"])
    version, _ = _route().load_prompt()

    # the edit fallback: its copy is used, and the queued workflow carries the prompt
    with H.FakeComfyUI(copy_png) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        clock = H.fake_clock()
        ctx = H.make_ctx(settings, env, clock=clock, http=H.http_client(settings, env, clock,
                                                                        tmp_path))
        out = H.run_with_limit(
            lambda: _route().make_copy(
                ctx, H.original(rgb, face), _route().CopyOptions(attempt=1),
                upscaler=H.stub_upscaler(), matter=matter,
            )
        )
        assert len(comfy.prompts) == 1
        queued = [s for s in H.strings_in(comfy.prompts[0]["prompt"]) if H.RESTORATION_LINE in s]
    assert queued, "the prompt isn't in the queued workflow"
    for text in queued:
        _no_green(text)
    assert out.route == "edit_fallback"
    assert out.prompt_version == version

    # the cloud image model: the edit fallback fails, the cloud is asked
    stub = stub_model_client({"enhance": [copy_png]})
    with H.FakeComfyUI(None, mode="prompt_error") as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}, cloud=True
        )
        clock = H.fake_clock()
        ctx = H.make_ctx(settings, env, clock=clock, models=stub,
                         http=H.http_client(settings, env, clock, tmp_path))
        out = H.run_with_limit(
            lambda: _route().make_copy(
                ctx, H.original(rgb, face), _route().CopyOptions(attempt=1),
                upscaler=H.stub_upscaler(), matter=matter,
            )
        )
    assert len(stub.requests) == 1
    req = stub.requests[0]
    _no_green(req.text)
    assert H.RESTORATION_LINE in req.text
    assert str(req.prompt_version) == version
    assert req.prompt_name == "enhance"
    assert out.route == "cloud_edit"
    assert out.prompt_version == version
