"""F-19 acceptance, part 3: the cloud edit, the last resort (PIP-25, PIP-22, RUN-04 through F-17).

Covers these checks:
- with the edit fallback unavailable, the cloud edit is tried only when `models.cloud.enabled` is
  on (stub client), and its cost is booked; with it off, no cloud request is made;
- the cloud edit is refused when a cap is reached (F-17's `CapReached`), and the `CapReached`
  propagates out of `make_copy` (ruling 2026-12-12, Neon R2-6: like `TimeBudgetReached`, so
  Phase 5 stops the run cleanly);
- the cloud request carries the descreened original as an 8-bit PNG at most 1,600 px (PIP-22).

Shapes fixed here (the card names the functions; where it's silent, the plainest form):

`src/portraits/restore/cloud_edit.py`
- `edit_in_cloud(ctx, image, *, prompt, attempt) -> bytes`: one call of F-17's
  `ctx.models.call_image(request)` with a `ModelRequest` (`portraits.models.client`) whose
  `step` is `"enhance"` (the settings' `models.steps.enhance`), `prompt_name` `"enhance"`,
  `text` the prompt, `images` `(image,)` (the PNG bytes as given), and `attempt` the attempt.
  Returns the answer's image bytes (`ImageAnswer.image`). F-17's client checks the image, the
  setting and the caps, books the cost and the seconds, and caches; F-19 books nothing again.
- `make_copy` (shapes in `test_f19_route.py`) reaches the cloud only through `edit_in_cloud`,
  only when `models.cloud.enabled` is on, after the edit fallback is unavailable (here: the fake
  ComfyUI, reached through `ctx.http` (F-06's client), fails, or `restore.edit_fallback.enabled`
  is off) or its copy is refused. A
  `ModelUnavailable` (or a refused request) from the client counts as "the cloud can't be
  used": on a remake the outcome is then "no fresh copy". A `CapReached` is not caught: it
  propagates out of `make_copy` (ruling 2026-12-12, Neon R2-6). The cloud copy is
  aligned, drift-checked and matted like any copy; its outcome has `route` `"cloud_edit"`,
  `models["edit"]` the settings' `models.cloud.image_model`, `image_family` that model's family,
  `prompt_version` `"v2"` (ruling 2026-12-10, Neon 4.1), and `cost_usd` the answer's `cost_usd`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f19" / "f19_helpers.py"


def load_helpers():
    name = "f19_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


H = load_helpers()


def _route():
    from portraits.restore import route

    return route


def _answers(settings):
    rgb, cut, face = H.example()
    ex = H.edit_copies(H.EXAMPLE, settings)
    matter = H.SizeMatter(cut, {ex["figure"].shape[:2]: ex["figure"]})
    return rgb, cut, face, H.to_png(ex["keyed"]), matter


def _client_ctx(settings, env, tmp_path, models):
    """A context whose `http` is F-06's client, through which the edit fallback reaches ComfyUI."""
    clock = H.fake_clock()
    http = H.http_client(settings, env, clock, tmp_path)
    return H.make_ctx(settings, env, clock=clock, models=models, http=http)


def _remake(ctx, rgb, face, matter, up=None):
    return H.run_with_limit(
        lambda: _route().make_copy(
            ctx,
            H.original(rgb, face),
            _route().CopyOptions(attempt=1),
            upscaler=up if up is not None else H.stub_upscaler(),
            matter=matter,
        )
    )


# --- tried only when the cloud is on --------------------------------------------------------------


@pytest.mark.loopback
def test_f19_with_the_edit_fallback_unavailable_the_cloud_edit_is_tried_when_the_cloud_is_on(
    tmp_path, monkeypatch
):
    from portraits.models.stub import stub_model_client

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, cut, face, copy_png, matter = _answers(settings0)
    stub = stub_model_client({"enhance": [copy_png]})
    with H.FakeComfyUI(None, mode="prompt_error") as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}, cloud=True
        )
        ctx = _client_ctx(settings, env, tmp_path, stub)
        up = H.SpyUpscaler(H.stub_upscaler())

        out = _remake(ctx, rgb, face, matter, up)

        assert len(comfy.prompts) == 1  # the edit fallback first
    assert len(stub.requests) == 1
    req = stub.requests[0]
    assert req.step == "enhance"
    assert req.attempt == 1
    assert H.RESTORATION_LINE in req.text
    # PIP-22: the descreened original, as an 8-bit PNG at most 1,600 px, never the original file
    assert len(req.images) == 1
    sent = bytes(req.images[0])
    info = H.png_info(sent)
    assert info["format"] == "PNG" and info["mode"] in ("L", "RGB"), info
    assert max(info["width"], info["height"]) <= 1600
    assert (info["height"], info["width"]) == rgb.shape[:2]
    assert sent != H.to_png(rgb)
    expected = H.descreened(rgb, face, settings)
    assert float(np.abs(H.grey_of(H.decode(sent)) - expected).mean()) <= 0.02
    # the outcome
    assert out.route == "cloud_edit"
    assert out.used is True, out.reason
    assert out.enhanced is not None
    assert out.limits.ok is True, out.limits.failed
    image_model = settings.value("models.cloud.image_model")
    assert out.models["edit"] == image_model
    assert out.image_family == settings.value("models.families")[image_model]
    assert out.prompt_version == H.PROMPT_VERSION
    assert up.inputs == []  # a remake never reruns the chain


@pytest.mark.loopback
def test_f19_with_the_cloud_off_no_cloud_request_is_made(tmp_path, monkeypatch):
    from portraits.models.stub import stub_model_client

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _answers(settings0)
    stub = stub_model_client({"enhance": [copy_png]})
    with H.FakeComfyUI(None, mode="prompt_error") as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        assert settings.value("models.cloud.enabled") is False
        ctx = _client_ctx(settings, env, tmp_path, stub)

        out = _remake(ctx, rgb, face, matter)

    assert stub.requests == []
    assert out.route == "none"
    assert "no fresh copy" in out.reason.lower()
    assert float(out.cost_usd) == 0.0
    assert H.rows(ctx.db, "SELECT * FROM spend") == []


def test_f19_a_cap_reached_stops_the_cloud_edit_and_propagates_out_of_make_copy(
    tmp_path, monkeypatch
):
    from portraits.models.ledger import CapReached
    from portraits.models.stub import stub_model_client

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, _copy_png, matter = _answers(settings0)
    stub = stub_model_client({"enhance": [CapReached("night", "the night cap is reached")]})
    settings, env = H.settings_and_env(
        tmp_path, monkeypatch, {"restore.edit_fallback.enabled": False}, cloud=True
    )
    ctx = H.make_ctx(settings, env, models=stub)

    with pytest.raises(CapReached):
        _remake(ctx, rgb, face, matter)

    assert len(stub.requests) == 1  # asked once; the client refused it


# --- the cost is booked (F-17's real client, a recording HTTP port) ------------------------------


def test_f19_the_cloud_edits_cost_is_booked(tmp_path, monkeypatch):
    from portraits.models.client import make_model_client

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _answers(settings0)
    settings, env = H.settings_and_env(
        tmp_path, monkeypatch, {"restore.edit_fallback.enabled": False}, cloud=True
    )

    def respond(url, body, headers):
        assert url.startswith("https://openrouter.ai/")
        return H.openrouter_image_answer(copy_png, cost=0.134)

    http = H.RecordingHttp(respond)
    ctx = H.make_ctx(settings, env, http=http)
    ctx.models = make_model_client(ctx)

    out = _remake(ctx, rgb, face, matter)

    assert [c["method"] for c in http.calls] == ["POST"]  # one cloud call, no other request
    assert out.route == "cloud_edit"
    assert out.used is True, out.reason
    assert float(out.cost_usd) == pytest.approx(0.134)
    spend = H.rows(ctx.db, "SELECT run_id, teacher_id, step, dollars FROM spend")
    assert len(spend) == 1, spend
    assert spend[0]["step"] == "enhance"
    assert float(spend[0]["dollars"]) == pytest.approx(0.134)
    assert spend[0]["run_id"] == H.RUN_ID
    assert spend[0]["teacher_id"] == H.TEACHER
    assert H.fake_openrouter_key() not in repr(out.reason) + repr(out.models)


# --- edit_in_cloud itself ------------------------------------------------------------------------


def test_f19_edit_in_cloud_asks_call_image_once_and_returns_its_image(tmp_path, monkeypatch):
    from portraits.models.stub import stub_model_client
    from portraits.restore.cloud_edit import edit_in_cloud

    image = H.to_png(np.full((40, 30, 3), 0.4))
    answer = H.to_png(np.full((80, 60, 3), 0.6))
    stub = stub_model_client({"enhance": [answer]})
    settings, env = H.settings_and_env(tmp_path, monkeypatch, cloud=True)
    ctx = H.make_ctx(settings, env, models=stub)

    got = edit_in_cloud(ctx, image, prompt="restore it, f19-marker", attempt=2)

    assert got == answer
    assert len(stub.requests) == 1
    req = stub.requests[0]
    assert req.step == "enhance"
    assert req.prompt_name == H.PROMPT_NAME
    assert "f19-marker" in req.text
    assert [bytes(i) for i in req.images] == [image]
    assert req.attempt == 2
