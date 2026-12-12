"""Batch C6, regression tests for Gemini Neon's round 2 audit, the enhance route's parts:
R2-4 (route part), R2-6, R2-11 (part 2) and R2-15 (part 2). (PIP-10, PIP-13, PIP-22, PIP-25,
RUN-03, RUN-04, IN-06.)

- **R2-4, route part:** `route.py` caches ComfyUI's bytes before they're decoded, so a truncated
  `/view` transfer or a 200-OK error body is stored for good. Accepted fix: ComfyUI's bytes are
  decoded before they're cached; bytes that don't decode are not cached (neither ComfyUI's
  answer nor an outcome reached with them), so the next `make_copy` with the same options asks
  ComfyUI again. A copy that can't be read is never used.
- **R2-6 (ruled: `CapReached` propagates):** `portraits.models.ledger.CapReached` from the cloud
  edit is no longer "the cloud can't be used": it propagates out of `make_copy`, as
  `TimeBudgetReached` does, on attempt 0 and on remakes, and no outcome is stored in the step
  cache. Other cloud failures (`ModelUnavailable`, a refused request, an invalid answer) still
  count as "the cloud can't be used" (a remake then has "no fresh copy"). This replaces F-19's
  locked `test_f19_a_cap_reached_stops_the_cloud_edit_and_a_remake_has_no_fresh_copy`.
- **R2-11, part 2:** both ComfyUI cache keys (the stored ComfyUI answer, and `make_copy`'s stored
  outcome) carry the workflow's file name AND the first 12 hex characters of the SHA-256 of its
  contents, read from the file `portraits.restore.edit_fallback.WORKFLOW` names when
  `make_copy` runs (not fixed at import; a read cached on the file's path, size and mtime is
  fine). The test points `WORKFLOW` (in `edit_fallback` and in `route`, which imports it) at a
  copy in its own folder with the same file name, and clears `edit_fallback._committed`'s cache
  (if it has one) before and after.
- **R2-15, part 2 (claude):** a remake carrying a library `try_again` note (`opts.note`) may use
  the edit fallback again, with the note and the attempt's seed (`route.seed_for(sha256,
  attempt)`), even when the failed draft came from it (`previous_route="edit_fallback"`) and the
  cloud is off. Without a note a remake still moves on (B4b's locked
  `test_b4b_a_remake_after_an_edit_fallback_draft_with_the_cloud_off_has_no_fresh_copy`).

Fixtures: F-19's and B4b's helpers, read-only (`tests/fixtures/f19/`, `tests/fixtures/b4b/`).
Every ComfyUI is F-19's fake on loopback; every cloud answer is F-17's stub. Nothing here writes
outside the test's own folder.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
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


def _cache_values(db) -> list[str]:
    return [str(r[0]) for r in db.execute("SELECT value FROM step_cache").fetchall()]


def _cache_rows(db) -> int:
    return int(db.execute("SELECT COUNT(*) FROM step_cache").fetchone()[0])


# --- R2-4 (route part): ComfyUI bytes that don't decode are not cached ------------------------


def _bad_bodies(good_png: bytes) -> dict[str, bytes]:
    return {
        "a truncated PNG": good_png[: len(good_png) // 2],
        "a 200-OK HTML error page": b"<html><body><h1>502 Bad Gateway</h1></body></html>",
    }


@pytest.mark.loopback
@pytest.mark.parametrize("case", ["a truncated PNG", "a 200-OK HTML error page"])
def test_c6_comfyui_bytes_that_dont_decode_are_not_cached(case, tmp_path, monkeypatch):
    """Neon R2-4 (route part): ComfyUI's /view answers 200 with bytes that aren't a readable
    image. They're never used, nothing holding them is stored, and the next make_copy with the
    same options asks ComfyUI again (and uses the good copy it gets then)."""
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, good, matter = _answers(settings0)
    bad = _bad_bodies(good)[case]
    answers = [bad, good]
    with H.FakeComfyUI(lambda n: answers[min(n, 1)]) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        assert settings.value("models.cloud.enabled") is False
        ctx = _ctx(settings, env, tmp_path)

        first = _make(ctx, rgb, face, matter, damage="heavy")
        assert len(comfy.prompts) == 1
        assert not (first.route == "edit_fallback" and first.used)
        stored = base64.b64encode(bad).decode("ascii")
        assert not any(stored in v for v in _cache_values(ctx.db)), (
            "ComfyUI's unreadable bytes were stored in the step cache"
        )

        second = _make(ctx, rgb, face, matter, damage="heavy")
        assert len(comfy.prompts) == 2, "a resume didn't ask ComfyUI again (a stored bad answer)"
    assert second.cached is False
    assert second.route == "edit_fallback"
    assert second.used is True, second.reason


# --- R2-6: CapReached propagates out of make_copy ---------------------------------------------


def _cap_stub():
    from portraits.models.ledger import CapReached
    from portraits.models.stub import stub_model_client

    return stub_model_client({"enhance": [CapReached("night", "the night cap is reached")]})


@pytest.mark.parametrize(
    "opts",
    [
        pytest.param({"damage": "heavy"}, id="attempt 0"),
        pytest.param({"attempt": 1}, id="a remake"),
        pytest.param({"attempt": 2, "previous_route": "local_chain"}, id="a later remake"),
    ],
)
def test_c6_cap_reached_propagates_out_of_make_copy(opts, tmp_path, monkeypatch):
    """Neon R2-6 (ruled: CapReached propagates, like TimeBudgetReached): the cloud edit's
    CapReached isn't turned into "no fresh copy" (a remake) or the chain's result (attempt 0);
    it comes out of make_copy, after one request, with nothing stored and the chain not run."""
    from portraits.models.ledger import CapReached

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, _good, matter = _answers(settings0)
    stub = _cap_stub()
    settings, env = H.settings_and_env(
        tmp_path, monkeypatch, {"restore.edit_fallback.enabled": False}, cloud=True
    )
    ctx = H.make_ctx(settings, env, models=stub)
    up = H.SpyUpscaler(H.stub_upscaler())
    cached = _cache_rows(ctx.db)

    with pytest.raises(CapReached) as caught:
        _make(ctx, rgb, face, matter, up, **opts)

    assert caught.value.cap == "night"
    assert len(stub.requests) == 1  # asked once; the client refused it
    assert up.inputs == []  # the chain isn't run after the cap stops the work
    assert _cache_rows(ctx.db) == cached


@pytest.mark.loopback
def test_c6_cap_reached_after_a_refused_edit_fallback_copy_propagates(tmp_path, monkeypatch):
    """Neon R2-6: on attempt 0 the edit fallback's copy is refused (it moves features), the cloud
    is next and its cap is reached: CapReached comes out of make_copy; the local chain's result
    doesn't stand in for it, and no outcome is stored."""
    from portraits.models.ledger import CapReached

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, cut, face = H.example()
    ex = H.edit_copies(H.EXAMPLE, settings0)
    matter = H.SizeMatter(cut, {ex["figure"].shape[:2]: ex["figure"]})
    stub = _cap_stub()
    with H.FakeComfyUI(H.to_png(ex["moved"])) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}, cloud=True
        )
        ctx = _ctx(settings, env, tmp_path, stub)
        up = H.SpyUpscaler(H.stub_upscaler())
        with pytest.raises(CapReached):
            _make(ctx, rgb, face, matter, up, damage="heavy")
        assert len(comfy.prompts) == 1
    assert len(stub.requests) == 1
    assert up.inputs == []
    outcome_rows = [v for v in _cache_values(ctx.db) if '"route"' in v]
    assert outcome_rows == [], "an outcome was stored though the cap stopped the work"


def test_c6_other_cloud_failures_still_leave_a_remake_with_no_fresh_copy(tmp_path, monkeypatch):
    """Neon R2-6 (guard): only CapReached propagates; ModelUnavailable is still "the cloud can't
    be used", so a remake has no fresh copy and nothing is raised."""
    from portraits.models.client import ModelUnavailable
    from portraits.models.stub import stub_model_client

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, _good, matter = _answers(settings0)
    stub = stub_model_client({"enhance": [ModelUnavailable("the cloud didn't answer")]})
    settings, env = H.settings_and_env(
        tmp_path, monkeypatch, {"restore.edit_fallback.enabled": False}, cloud=True
    )
    ctx = H.make_ctx(settings, env, models=stub)
    out = _make(ctx, rgb, face, matter, attempt=1)
    assert out.route == "none"
    assert out.used is False
    assert "no fresh copy" in out.reason.lower()


# --- R2-11 (part 2): the ComfyUI cache keys follow the workflow's contents ---------------------


@pytest.fixture
def workflow_copy(tmp_path, monkeypatch):
    """A copy of the committed workflow, same file name, in the test's folder; WORKFLOW points at
    it for the test, and `_committed`'s cache (if any) is cleared before and after."""
    from portraits.restore import edit_fallback

    route = _route()
    folder = tmp_path / "workflows"
    folder.mkdir()
    copy = folder / edit_fallback.WORKFLOW.name
    copy.write_bytes(edit_fallback.WORKFLOW.read_bytes())

    def clear():
        clear_cache = getattr(getattr(edit_fallback, "_committed", None), "cache_clear", None)
        if clear_cache is not None:
            clear_cache()

    monkeypatch.setattr(edit_fallback, "WORKFLOW", copy)
    monkeypatch.setattr(route, "WORKFLOW", copy, raising=False)
    clear()
    yield copy
    clear()


def _change_sampler(path: Path, steps: int, cfg: float) -> None:
    doc = json.loads(path.read_text(encoding="utf-8"))
    for node in doc.values():
        if node.get("class_type") == "KSampler":
            node["inputs"]["steps"] = steps
            node["inputs"]["cfg"] = cfg
    before = path.stat()
    path.write_text(json.dumps(doc, indent=4) + "\n", encoding="utf-8")
    # a different size and a later mtime, whatever the file system's clock resolution
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 5_000_000_000))


@pytest.mark.loopback
def test_c6_comfyui_cache_keys_change_when_the_workflow_contents_change(
    tmp_path, monkeypatch, workflow_copy
):
    """Neon R2-11 (part 2): editing the workflow's contents (same file name) makes the next
    make_copy ask ComfyUI again, with the edited workflow; with the file unchanged it's a cache
    hit."""
    from portraits.restore import edit_fallback

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, good, matter = _answers(settings0)
    with H.FakeComfyUI(good) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        ctx = _ctx(settings, env, tmp_path)

        first = _make(ctx, rgb, face, matter, damage="heavy")
        assert first.route == "edit_fallback" and first.used is True, first.reason
        same = _make(ctx, rgb, face, matter, damage="heavy")
        assert len(comfy.prompts) == 1  # unchanged workflow: stored
        assert same.cached is True

        _change_sampler(workflow_copy, steps=48, cfg=3.5)
        clear = getattr(getattr(edit_fallback, "_committed", None), "cache_clear", None)
        if clear is not None:
            clear()
        edited = _make(ctx, rgb, face, matter, damage="heavy")
        assert len(comfy.prompts) == 2, "the edited workflow was served the stored copy"
        sent = comfy.prompts[1]["prompt"]
    assert edited.cached is False
    assert edited.route == "edit_fallback" and edited.used is True, edited.reason
    samplers = [n for n in sent.values() if n.get("class_type") == "KSampler"]
    assert samplers and samplers[0]["inputs"]["steps"] == 48


@pytest.mark.loopback
def test_c6_a_stored_comfyui_answer_is_not_reused_after_the_workflow_changes(
    tmp_path, monkeypatch, workflow_copy
):
    """Neon R2-11 (part 2), ComfyUI's own stored answer: a remake whose copy is refused, with the
    cloud off, stores ComfyUI's answer but no outcome; asked again it reuses that answer, but not
    once the workflow's contents change."""
    from portraits.restore import edit_fallback

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, cut, face = H.example()
    ex = H.edit_copies(H.EXAMPLE, settings0)
    matter = H.SizeMatter(cut, {ex["figure"].shape[:2]: ex["figure"]})
    with H.FakeComfyUI(H.to_png(ex["moved"])) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        ctx = _ctx(settings, env, tmp_path)

        first = _make(ctx, rgb, face, matter, attempt=1)
        assert first.used is False
        _make(ctx, rgb, face, matter, attempt=1)
        assert len(comfy.prompts) == 1  # ComfyUI's stored answer was reused

        _change_sampler(workflow_copy, steps=44, cfg=2.5)
        clear = getattr(getattr(edit_fallback, "_committed", None), "cache_clear", None)
        if clear is not None:
            clear()
        _make(ctx, rgb, face, matter, attempt=1)
        assert len(comfy.prompts) == 2, "ComfyUI's stored answer outlived a workflow change"


# --- R2-15 (part 2): a library note may use the edit fallback again --------------------------


@pytest.mark.loopback
def test_c6_a_remake_with_a_library_note_may_use_the_edit_fallback_again_with_the_cloud_off(
    tmp_path, monkeypatch
):
    """Neon R2-15 (part 2, claude): the failed draft came from the edit fallback, the cloud is
    off, and the library sent try_again with a note: the remake runs the edit fallback again,
    with the note in its prompt and the attempt's seed."""
    note = "clean the spot on the cheek"
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, good, matter = _answers(settings0)
    with H.FakeComfyUI(good) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        assert settings.value("models.cloud.enabled") is False
        ctx = _ctx(settings, env, tmp_path)
        up = H.SpyUpscaler(H.stub_upscaler())

        out = _make(ctx, rgb, face, matter, up, attempt=1, note=note, damage="heavy",
                    previous_route="edit_fallback")

        assert len(comfy.prompts) == 1, "the edit fallback wasn't asked for the noted remake"
        sent = comfy.prompts[0]["prompt"]
    assert out.route == "edit_fallback"
    assert out.used is True, out.reason
    assert out.note == note
    expected_seed = _route().seed_for(H.original(rgb, face).sha256, 1)
    assert out.seed == expected_seed
    assert expected_seed in H.seeds_in(sent)
    assert any(note in s for s in H.strings_in(sent)), "the note isn't in the queued prompt"
    assert up.inputs == []  # a remake never reruns the chain
