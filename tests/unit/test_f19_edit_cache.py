"""F-19 builder's unit tests: ComfyUI's answer is stored by itself, so a seeded call isn't repeated
even when the whole outcome isn't stored (review of F-19)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f19" / "f19_helpers.py"


def _helpers():
    name = "f19_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


H = _helpers()
pytestmark = pytest.mark.loopback


def _run(tmp_path, monkeypatch, *, moved, attempts, note=None):
    from portraits.restore import route

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, cut, face = H.example()
    ex = H.edit_copies(H.EXAMPLE, settings0)
    matter = H.SizeMatter(cut, {ex["figure"].shape[:2]: ex["figure"]})
    png = H.to_png(ex["moved"] if moved else ex["keyed"])
    with H.FakeComfyUI(png) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        clock = H.fake_clock()
        ctx = H.make_ctx(
            settings, env, clock=clock, http=H.http_client(settings, env, clock, tmp_path)
        )
        orig = H.original(rgb, face)
        outs = [
            route.make_copy(
                ctx,
                orig,
                route.CopyOptions(attempt=a, note=note),
                upscaler=H.stub_upscaler(),
                matter=matter,
            )
            for a in attempts
        ]
        return outs, len(comfy.prompts), len(comfy.uploads)


def test_f19_a_refused_edit_copy_with_the_cloud_off_is_not_asked_for_again(tmp_path, monkeypatch):
    outs, prompts, uploads = _run(tmp_path, monkeypatch, moved=True, attempts=[1, 1])
    first, again = outs
    assert (prompts, uploads) == (1, 1)  # the second try made no new ComfyUI call
    assert first.used is again.used is False
    assert "drift" in again.reason and "no fresh copy" in again.reason
    assert again.enhanced_png == first.enhanced_png
    assert again.seed == first.seed
    assert again.drift == pytest.approx(first.drift)
    assert again.cached is False  # the outcome itself wasn't stored, only ComfyUI's answer


def test_f19_another_attempt_asks_comfyui_again_with_its_own_seed(tmp_path, monkeypatch):
    outs, prompts, _ = _run(tmp_path, monkeypatch, moved=True, attempts=[1, 2])
    assert prompts == 2
    assert outs[0].seed != outs[1].seed
