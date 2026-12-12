"""F-55 (Phase 4 gate), check 3: no request to a model carries a TIFF, an image over 1,600 px or
an image over 5 MB.

Requirements read: PIP-22, PIP-23, PIP-25.

F-55's flow (`tests/fixtures/f55/f55_helpers.py`, `run_flow`) is given inputs that break every
limit if passed on as they are, and every image any model is sent is read back off the wire:

- local (stand-in llama-server and fake ComfyUI on loopback, F-06's real client): the
  pre-check's preview is a 1,600 x 1,400 noise PNG over 5 MB; the original is F-19's
  4,000 x 5,000 enlarged Holmes, rated `heavy`, so its copy goes first to the edit fallback
  (ComfyUI is sent the image as an upload); the draft check's original is a 16-bit TIFF
  2,400 x 3,000; the same-photograph pair is the 4,000 x 5,000 original and a mirrored copy.
- cloud (F-17's `RecordingHttp`, the cloud on, the pre-check and the draft check routed to the
  cloud, the edit fallback off): the preview is an RGB TIFF 3,000 px high, the draft check's
  original the noise PNG over 5 MB, the copy a remake made by the cloud image model; then a remake
  of the 4,000 x 5,000 original, whose cloud request is read too.

Each image must be a PNG (sent as `data:image/png;base64,...`, never `image/tiff`), 8 bits a
sample, at most 1,600 px on its long side and under 5,000,000 bytes.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f55" / "f55_helpers.py"


def _helpers():
    name = "f55_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


H = _helpers()


def _check_bodies(bodies: list[dict], label: str) -> int:
    n = 0
    for i, body in enumerate(bodies):
        assert "image/tiff" not in json.dumps(body).lower(), f"{label} request {i}"
        for j, url in enumerate(H.sent_images(body)):
            H.check_sent_image(H.decode_data_url(url), f"{label} {i} image {j}", url=url)
            n += 1
    return n


@pytest.mark.loopback
def test_f55_no_local_model_request_carries_a_tiff_an_image_over_1600_px_or_over_5_mb(
    tmp_path, monkeypatch
):
    from portraits.restore.route import CopyOptions

    f19 = H.f19()
    big_rgb, big_face = f19.large_original()
    _, holmes_cut, _ = f19.example("ernest-holmes")
    preview = H.noise_png(1600, 1400)
    assert len(preview) > H.MAX_BYTES  # the limit is really tested
    draft_original = H.tiff16(2400, 3000)
    tiny = f19.to_png(np.zeros((8, 8, 3), np.uint8))

    with H.StepServer(H.canned()) as server, f19.FakeComfyUI(tiny) as comfy:
        ctx, _ = H.real_client_ctx(
            tmp_path,
            monkeypatch,
            overrides={"models.local.endpoint": server.endpoint},
            comfy=comfy,
        )
        run_id = H.started_run(ctx.db)
        flow = H.f17().run_with_limit(
            lambda: H.run_flow(
                ctx,
                run_id=run_id,
                preview=preview,
                rgb=big_rgb,
                face=big_face,
                upscaler=f19.stub_upscaler(),
                matter=f19.stub_matter(holmes_cut),
                copy_opts=CopyOptions(damage="heavy"),
                draft_original=draft_original,
                items=H.same_photo_items(big_rgb),
            ),
            300,
        )
        seen = server.seen
        uploads = list(comfy.uploads)

    assert flow.kind.kind == "crop"  # the whole flow ran
    assert [H.step_of(s["body"]) for s in seen] == list(H.STEPS)
    # pre-check 1, draft check 5 (original, draft, the owner's three examples), same photo 2
    assert _check_bodies([s["body"] for s in seen], "local") == 8
    # the edit fallback is a model too: what ComfyUI was sent
    assert len(uploads) == 1
    info = H.check_sent_image(uploads[0]["data"], "ComfyUI upload")
    assert uploads[0]["content_type"] == "image/png"
    assert info["width"] > 64  # a real picture, not a placeholder


def test_f55_no_cloud_model_request_carries_a_tiff_an_image_over_1600_px_or_over_5_mb(
    tmp_path, monkeypatch
):
    from portraits.restore.route import CopyOptions, make_copy

    h17, f19 = H.f17(), H.f19()
    rgb, cut, face = f19.example()
    answers = H.canned()
    image_answer = {}

    def respond(url, body, headers):
        if url.startswith("https://openrouter.ai/"):
            if "modalities" in body:
                return h17.openrouter_image_answer(image_answer["png"], cost=0.134)
            return h17.openrouter_answer(answers[H.step_of(body)], cost=0.01)
        return h17.llama_answer(answers[H.step_of(body)])

    ctx, http = H.recording_ctx(
        tmp_path,
        monkeypatch,
        respond,
        cloud=True,
        overrides={
            "models.steps.precheck.route": "cloud",
            "models.steps.draft_check.route": "cloud",
            "restore.edit_fallback.enabled": False,
        },
    )
    ex = f19.edit_copies(f19.EXAMPLE, ctx.settings)
    image_answer["png"] = f19.to_png(ex["keyed"])
    matter = f19.SizeMatter(cut, {ex["figure"].shape[:2]: ex["figure"]})
    run_id = H.started_run(ctx.db)
    draft_original = H.noise_png(1600, 1400, seed=56)
    assert len(draft_original) > H.MAX_BYTES

    flow = H.run_flow(
        ctx,
        run_id=run_id,
        preview=H.big_tiff_rgb(rgb, 3000),
        rgb=rgb,
        face=face,
        upscaler=f19.stub_upscaler(),
        matter=matter,
        copy_opts=CopyOptions(attempt=1),
        draft_original=draft_original,
    )
    assert flow.outcome.route == "cloud_edit", flow.outcome.tried

    # a remake of a 4,000 x 5,000 original: its cloud request is the working region, reduced
    big_rgb, big_face = f19.large_original()
    _, holmes_cut, _ = f19.example("ernest-holmes")
    image_answer["png"] = f19.to_png(np.zeros((8, 8, 3), np.uint8))
    make_copy(
        ctx,
        f19.original(big_rgb, big_face, teacher_id=H.TEACHER, run_id=run_id),
        CopyOptions(attempt=1),
        upscaler=f19.stub_upscaler(),
        matter=f19.stub_matter(holmes_cut),
    )

    cloud = [c["body"] for c in http.posts if c["url"].startswith("https://openrouter.ai/")]
    local = [c["body"] for c in http.posts if not c["url"].startswith("https://openrouter.ai/")]
    steps = [H.step_of(b) if "response_format" in b else "enhance" for b in cloud]
    assert steps == ["precheck", "enhance", "draft_check", "enhance"], steps
    # pre-check 1, enhance 1, draft check 5, the second enhance 1
    assert _check_bodies(cloud, "cloud") == 8
    assert _check_bodies(local, "local") == 2  # the same-photograph pair
