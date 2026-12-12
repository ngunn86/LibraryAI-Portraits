"""Batch B4b, regression tests for Gemini Neon's finding 4.6 (PIP-10, PIP-13, PIP-25, RUN-03).

Neon 4.6: (1) a remake after a heavy-damage original's edit-fallback draft runs the edit fallback
again instead of taking the next route (PIP-10: "a remake never reruns the route that made the
failed draft"); (2) a NaN drift passes `drift > most`; (3) `make_copy`'s cache key joins all four
route models, so changing `models.cloud.image_model`, even with the cloud off, throws away every
stored local-chain outcome. The accepted fix: `CopyOptions.previous_route`; a finite check on the
drift; a key on the route's own models.

Shapes fixed here (the plainest form where the triage is silent):
- `portraits.restore.route.CopyOptions` gains `previous_route: str | None = None`, the route that
  made the failed draft (one of `ROUTES`), set by the caller on a remake. A remake (`attempt >= 1`)
  never runs that route or one before it: after `"edit_fallback"` only `cloud_edit` is left (with
  the cloud off: route `"none"`, a reason saying "no fresh copy", and no ComfyUI request); after
  `"cloud_edit"` nothing is left (route `"none"`, "no fresh copy", no request at all). After
  `"local_chain"` (or None) a remake goes to the edit fallback, as before. `previous_route` is part
  of what makes a stored outcome: a remake stored without it is never served for one with it.
- A copy whose local drift is not finite (NaN) is refused: `used` False, `enhanced` None, and a
  reason naming "drift".
- With `models.cloud.enabled` off, changing `models.cloud.image_model` leaves a stored
  local-chain outcome valid (the second `make_copy` is a cache hit: `cached` True, no model run);
  changing a model the chain does use (`restore.matte.file`) still makes a new outcome.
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


def _answers(settings):
    rgb, cut, face = H.example()
    ex = H.edit_copies(H.EXAMPLE, settings)
    matter = H.SizeMatter(cut, {ex["figure"].shape[:2]: ex["figure"]})
    return rgb, cut, face, H.to_png(ex["keyed"]), matter


def _ctx(settings, env, tmp_path, models=None):
    clock = H.fake_clock()
    http = H.ClientSpy(H.http_client(settings, env, clock, tmp_path))
    return H.make_ctx(settings, env, clock=clock, models=models, http=http)


def _make(ctx, rgb, face, matter, up=None, **opts):
    return H.run_with_limit(
        lambda: _route().make_copy(
            ctx, H.original(rgb, face), _route().CopyOptions(**opts),
            upscaler=up if up is not None else H.stub_upscaler(), matter=matter,
        )
    )


# --- part 1: a remake takes the next route -----------------------------------------------------


@pytest.mark.loopback
def test_b4b_a_remake_after_an_edit_fallback_draft_goes_to_the_cloud_not_the_edit_fallback(
    tmp_path, monkeypatch
):
    """Neon 4.6 (1): heavy damage made the failed draft with the edit fallback; its remake
    (previous_route="edit_fallback") goes to cloud_edit and sends ComfyUI nothing."""
    from portraits.models.stub import stub_model_client

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _answers(settings0)
    stub = stub_model_client({"enhance": [copy_png]})
    with H.FakeComfyUI(copy_png) as comfy:  # would make a good copy, if it were asked
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}, cloud=True
        )
        ctx = _ctx(settings, env, tmp_path, stub)
        up = H.SpyUpscaler(H.stub_upscaler())
        out = _make(ctx, rgb, face, matter, up, attempt=1, damage="heavy",
                    previous_route="edit_fallback")
        assert comfy.calls() == 0
    assert len(stub.requests) == 1
    assert out.route == "cloud_edit"
    assert out.used is True, out.reason
    assert up.inputs == []


@pytest.mark.loopback
def test_b4b_a_remake_after_an_edit_fallback_draft_with_the_cloud_off_has_no_fresh_copy(
    tmp_path, monkeypatch
):
    """Neon 4.6 (1): with the cloud off, no route is left after the edit fallback: the remake
    reports "no fresh copy" and doesn't rerun the edit fallback."""
    from portraits.models.stub import stub_model_client

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _answers(settings0)
    stub = stub_model_client({"enhance": [copy_png]})
    with H.FakeComfyUI(copy_png) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        assert settings.value("models.cloud.enabled") is False
        ctx = _ctx(settings, env, tmp_path, stub)
        out = _make(ctx, rgb, face, matter, attempt=1, damage="heavy",
                    previous_route="edit_fallback")
        assert comfy.calls() == 0
    assert stub.requests == []
    assert out.route == "none"
    assert out.used is False and out.enhanced is None
    assert "no fresh copy" in out.reason.lower()


@pytest.mark.loopback
def test_b4b_a_remake_after_a_cloud_draft_has_no_route_left(tmp_path, monkeypatch):
    """Neon 4.6 (1): after cloud_edit, the last route, a remake makes no request at all."""
    from portraits.models.stub import stub_model_client

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _answers(settings0)
    stub = stub_model_client({"enhance": [copy_png]})
    with H.FakeComfyUI(copy_png) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}, cloud=True
        )
        ctx = _ctx(settings, env, tmp_path, stub)
        up = H.SpyUpscaler(H.stub_upscaler())
        out = _make(ctx, rgb, face, matter, up, attempt=1, previous_route="cloud_edit")
        assert comfy.calls() == 0
    assert stub.requests == []
    assert up.inputs == []
    assert out.route == "none"
    assert "no fresh copy" in out.reason.lower()


@pytest.mark.loopback
def test_b4b_a_remake_after_a_chain_draft_still_goes_to_the_edit_fallback(tmp_path, monkeypatch):
    """Neon 4.6 (1): previous_route="local_chain" keeps PIP-10's order: the edit fallback next."""
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _answers(settings0)
    with H.FakeComfyUI(copy_png) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        ctx = _ctx(settings, env, tmp_path)
        out = _make(ctx, rgb, face, matter, attempt=1, previous_route="local_chain")
        assert len(comfy.prompts) == 1
    assert out.route == "edit_fallback"
    assert out.used is True, out.reason


@pytest.mark.loopback
def test_b4b_a_stored_remake_is_not_served_for_one_with_a_previous_route(tmp_path, monkeypatch):
    """Neon 4.6 (1): the step cache doesn't hide previous_route: an edit-fallback outcome stored
    for a remake without it isn't given back when the edit fallback made the failed draft."""
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _answers(settings0)
    with H.FakeComfyUI(copy_png) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        ctx = _ctx(settings, env, tmp_path)
        first = _make(ctx, rgb, face, matter, attempt=1, damage="heavy")
        assert first.route == "edit_fallback" and first.used is True, first.reason
        again = _make(ctx, rgb, face, matter, attempt=1, damage="heavy",
                      previous_route="edit_fallback")
        assert len(comfy.prompts) == 1  # the edit fallback isn't asked again
    assert again.route == "none"
    assert again.used is False
    assert "no fresh copy" in again.reason.lower()


# --- part 2: a NaN drift is refused ------------------------------------------------------------


@pytest.mark.loopback
def test_b4b_a_nan_drift_is_refused(tmp_path, monkeypatch):
    """Neon 4.6 (2): an edit copy whose local drift comes out NaN is refused, naming the drift,
    instead of passing `drift > most`."""
    import portraits.imaging.align as align

    def nan_drift(*args, **kw):
        return float("nan")

    monkeypatch.setattr(align, "local_drift", nan_drift)
    monkeypatch.setattr(_route(), "local_drift", nan_drift, raising=False)
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _answers(settings0)
    with H.FakeComfyUI(copy_png) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        ctx = _ctx(settings, env, tmp_path)
        out = _make(ctx, rgb, face, matter, force_route="edit_fallback")
        assert len(comfy.prompts) == 1
    assert out.route == "edit_fallback"
    assert out.used is False
    assert out.enhanced is None
    assert isinstance(out.reason, str) and "drift" in out.reason.lower(), out.reason


# --- part 3: the cache key holds only the route's own models -----------------------------------


def _other_image_model(settings) -> dict:
    """Overrides naming another cloud image model (with its family and price), cloud still off."""
    new = "openai/b4b-other-image-model"
    families = {**settings.value("models.families"), new: "openai"}
    prices = {**settings.value("models.cloud.prices"), new: {"max_usd_per_call": 0.30}}
    return {
        "models.cloud.image_model": new,
        "models.families": families,
        "models.cloud.prices": prices,
    }


def test_b4b_changing_the_cloud_image_model_with_the_cloud_off_keeps_local_chain_outcomes(
    tmp_path, monkeypatch
):
    """Neon 4.6 (3): a stored local-chain outcome is still served after models.cloud.image_model
    changes while the cloud is off; a change to the chain's own matte model still makes a new
    outcome."""
    rgb, cut, face = H.example()
    settings, env = H.settings_and_env(tmp_path, monkeypatch)
    assert settings.value("models.cloud.enabled") is False
    ctx = H.make_ctx(settings, env)
    up = H.SpyUpscaler(H.stub_upscaler())
    matter = H.stub_matter(cut)

    first = _route().make_copy(ctx, H.original(rgb, face), _route().CopyOptions(damage="light"),
                               upscaler=up, matter=matter)
    assert first.route == "local_chain" and first.used is True, first.reason
    assert len(up.inputs) == 1

    changed, _ = H.settings_and_env(tmp_path, monkeypatch, _other_image_model(settings))
    assert changed.value("models.cloud.image_model") != settings.value("models.cloud.image_model")
    ctx.settings = changed
    again = _route().make_copy(ctx, H.original(rgb, face), _route().CopyOptions(damage="light"),
                               upscaler=up, matter=matter)
    assert again.cached is True
    assert again.route == "local_chain"
    assert len(up.inputs) == 1  # nothing ran again

    other_matte = str(Path(settings.value("restore.matte.file")).with_name("b4b-other.onnx"))
    ctx.settings, _ = H.settings_and_env(tmp_path, monkeypatch, {"restore.matte.file": other_matte})
    third = _route().make_copy(ctx, H.original(rgb, face), _route().CopyOptions(damage="light"),
                               upscaler=up, matter=matter)
    assert third.cached is False
    assert len(up.inputs) == 2
