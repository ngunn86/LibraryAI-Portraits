"""F-19 builder's unit tests: the prompt and note, the seed, the workflow's slots, ComfyUI edges."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from portraits.config import load_settings
from portraits.context import FakeClock
from portraits.restore import edit_fallback, route


def test_f19_prompt_is_the_body_after_the_senders_notes_with_its_version():
    version, body = route.load_prompt()
    assert version == "v2"  # enhance.md, v2 (Neon 4.1, ruling 2026-12-10)
    assert body.startswith("This is an old photograph")
    assert "Send:" not in body  # the notes for the sender stay out


def test_f19_a_note_is_added_after_the_prompt_and_no_note_adds_nothing():
    _, body = route.load_prompt()
    assert route.prompt_text(None) == body
    assert route.prompt_text("") == body
    text = route.prompt_text("  the collar looks smudged ")
    assert text.startswith(body)
    assert text.endswith("the collar looks smudged")


def test_f19_the_seed_is_fixed_per_original_and_attempt():
    sha = "ab" * 32
    assert route.seed_for(sha, 1) == route.seed_for(sha, 1)
    assert len({route.seed_for(sha, a) for a in range(5)}) == 5
    assert route.seed_for(sha, 1) != route.seed_for("cd" * 32, 1)


def test_f19_build_workflow_fills_the_slots_and_leaves_the_committed_file_alone():
    before = json.loads(edit_fallback.WORKFLOW.read_text(encoding="utf-8"))
    wf = edit_fallback.build_workflow("up.png", "restore it", 77)
    text = json.dumps(wf)
    assert edit_fallback.IMAGE_SLOT not in text and edit_fallback.PROMPT_SLOT not in text
    assert wf["4"]["inputs"]["image"] == "up.png"
    assert any(n["inputs"].get("prompt") == "restore it" for n in wf.values())
    assert edit_fallback.build_workflow("x", "y", 1) != wf
    assert json.loads(edit_fallback.WORKFLOW.read_text(encoding="utf-8")) == before
    assert edit_fallback._committed()["4"]["inputs"]["image"] == edit_fallback.IMAGE_SLOT


class _Http:
    """Answers ComfyUI's calls from a table; records the paths."""

    def __init__(self, history, view_status=200):
        self.history, self.view_status, self.paths = history, view_status, []

    def post_file(self, url, files, data=None, **kw):
        self.paths.append("upload")
        return {"name": "u.png", "subfolder": "", "type": "input"}

    def post_json(self, url, body, **kw):
        self.paths.append("prompt")
        return {"prompt_id": "p1", "number": 0, "node_errors": {}}

    def get_json(self, url, **kw):
        self.paths.append("history")
        return self.history

    def get(self, url, **kw):
        self.paths.append("view")
        return SimpleNamespace(ok=self.view_status == 200, status=self.view_status, body=b"img")


def _ctx(http):
    return SimpleNamespace(settings=load_settings(), clock=FakeClock(), http=http)


def test_f19_a_finished_prompt_without_an_image_is_unavailable():
    done = {"p1": {"outputs": {}, "status": {"status_str": "success", "completed": True}}}
    http = _Http(done)
    with pytest.raises(edit_fallback.EditFallbackUnavailable, match="named no image"):
        edit_fallback.edit_locally(_ctx(http), b"png", prompt="p", seed=1)
    assert "view" not in http.paths


def test_f19_a_view_error_is_unavailable():
    image = {"filename": "r.png", "subfolder": "", "type": "output"}
    done = {"p1": {"outputs": {"13": {"images": [image]}}, "status": {"status_str": "success"}}}
    http = _Http(done, view_status=404)
    with pytest.raises(edit_fallback.EditFallbackUnavailable, match="HTTP 404"):
        edit_fallback.edit_locally(_ctx(http), b"png", prompt="p", seed=1)


def test_f19_an_unknown_damage_rating_is_refused():
    with pytest.raises(ValueError, match="damage"):
        route.make_copy(None, SimpleNamespace(), route.CopyOptions(damage="severe"))


def test_f19_an_empty_note_and_no_note_share_a_cache_key():
    settings = load_settings()
    orig = SimpleNamespace(sha256="ab" * 32)
    keys = {route._key(orig, route.CopyOptions(note=n), "v1", settings) for n in (None, "")}
    assert len(keys) == 1
    assert route._key(orig, route.CopyOptions(note="x"), "v1", settings) not in keys


@pytest.mark.parametrize(
    "name, value",
    [
        ("restore.edit_fallback.model", "another-edit-model"),
        ("models.cloud.image_model", "another/image-model"),
        ("restore.upscaler.file", "/models/other-x4.onnx"),
        ("restore.matte.file", "/models/other-matte.onnx"),
    ],
)
def test_f19_a_changed_model_changes_the_cache_key(name, value):
    orig = SimpleNamespace(sha256="ab" * 32)
    loaded = load_settings()
    # the cloud on: the key holds only the models of routes that can run (Neon 4.6, RUN-03)
    on = {"models.cloud.enabled": True, "restore.edit_fallback.enabled": True}
    settings = SimpleNamespace(value=lambda k: on[k] if k in on else loaded.value(k))
    base = route._key(orig, route.CopyOptions(), "v1", settings)
    changed = SimpleNamespace(value=lambda k: value if k == name else settings.value(k))
    assert route._key(orig, route.CopyOptions(), "v1", changed) != base


def test_f19_the_workflow_name_is_in_the_cache_key(monkeypatch):
    orig = SimpleNamespace(sha256="ab" * 32)
    settings = load_settings()
    base = route._key(orig, route.CopyOptions(), "v1", settings)
    # the workflow is read through edit_fallback, by name and contents (Neon R2-11)
    monkeypatch.setattr(edit_fallback, "WORKFLOW", edit_fallback.WORKFLOW.with_name("other.json"))
    assert route._key(orig, route.CopyOptions(), "v1", settings) != base


def test_f19_only_the_clients_own_refusals_count_as_cloud_unavailable():
    from portraits.models.client import ModelAnswerInvalid, ModelRequestRefused, ModelUnavailable
    from portraits.models.ledger import CapReached

    # CapReached propagates out of make_copy (ruling 2026-12-12, Neon R2-6)
    assert not issubclass(CapReached, route._CLOUD_FAILURES)
    assert set(route._CLOUD_FAILURES) == {
        ModelUnavailable,
        ModelRequestRefused,
        ModelAnswerInvalid,
    }
    assert not issubclass(ValueError, route._CLOUD_FAILURES)  # a bug stays a bug
