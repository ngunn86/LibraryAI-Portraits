"""F-19 acceptance, part 2: the edit fallback through ComfyUI, its workflow and prompt, and what
the edit routes are sent (PIP-25, PIP-22).

Covers these checks:
- the edit fallback talks to a fake ComfyUI on loopback: it uploads the image, queues the
  committed workflow with the prompt and seed, polls its history and fetches the result; a
  time-out or an error is "edit fallback unavailable";
- the edit routes are sent the descreened working region as a PNG at most 1,600 px, never the
  original file;
- and what the card creates: the committed workflow `qwen_image_edit_2511.json`, and the prompt
  `enhance.md`, v2 of the prototype's `enhance_keyed.md` without its green background (ruling
  2026-12-10, Neon 4.1; `cutout_keyed.md` isn't copied).

Shapes fixed here (the card names the functions; where it's silent, the plainest form):

`src/portraits/restore/edit_fallback.py`
- `edit_locally(ctx, image, *, prompt, seed) -> bytes`
  - `image`: PNG bytes (what is uploaded, unchanged); `prompt`: the full text to queue;
    `seed`: int. Returns the result image's bytes as ComfyUI's `/view` gave them.
  - ComfyUI's address is `models.comfyui.endpoint` (F-51 keeps it on loopback). The exchange,
    in ComfyUI's documented API: `POST /upload/image` (multipart/form-data, the file in the
    field `image`), then `POST /prompt` with `{"prompt": <the committed workflow, API format>,
    ...}` in which the `LoadImage` node's `image` input is the uploaded name, the prompt text is
    one of the string inputs and every `seed` (or `noise_seed`) input is `seed`; then
    `GET /history/<prompt_id>` until the prompt shows up finished, then
    `GET /view?filename=...&subfolder=...&type=output` for the image its `outputs` name.
  - Between polls it waits with `ctx.clock.sleep(...)`, and the time limit
    (`restore.edit_fallback.time_limit_s`) is measured on `ctx.clock`, so a fake clock ends the
    wait at once.
  - Any failure (an HTTP error, a refused or dropped connection, a history whose status is
    `error`, no image in the outputs, or the time limit passed) raises `EditFallbackUnavailable`
    (defined in this module), whose message says "edit fallback unavailable".
  - It reaches ComfyUI only through `ctx.http`, F-06's one network client (conductor's ruling,
    2026-12-10): the upload by `ctx.http.post_file(...)`, the queue by `ctx.http.post_json(...)`,
    the history and the result by `ctx.http.get(...)` (or `get_json`). The tests give `ctx.http`
    the client `make_http_client` makes, wrapped in a spy that records each method and URL.

`src/portraits/net/client.py` (F-19's Owns widened by the ruling)
- `HttpClient.post_file(url, files, data=None, *, headers=None) -> Any`: one multipart/form-data
  POST, never cached, never retried, redirects not followed; `files` in httpx's form
  (`{"image": (filename, bytes, content_type)}`), `data` the plain form fields. It returns the
  answer's parsed JSON and raises F-06's `HttpStatusError` on an HTTP error. It's allowed only at
  `models.comfyui.endpoint` (its host and port): any other URL, the local model endpoint and the
  allowlisted sources included, raises `HostNotAllowedError` before anything is sent.
- The workflow `src/portraits/restore/workflows/qwen_image_edit_2511.json`: ComfyUI's API format
  (a JSON object of node id -> `{"class_type", "inputs"}`), with a `LoadImage` node, a
  `SaveImage` node, at least one `seed` input, and the Qwen-Image-Edit-2511 model named in it
  (`qwen_image_edit_2511` once `-` is read as `_`, any case). The queued workflow has the same
  node ids and class types as the committed file.

`src/portraits/models/prompts/enhance.md` (ruling 2026-12-10, Neon 4.1): version `v2` in its
heading, no `#00FF00` and no "green"; the prototype's `enhance_keyed.md` stays in `prototype/`,
and no `enhance_keyed.md` or `cutout_keyed.md` is left among the package's prompts.
Both edit routes send its text (with any `try_again` note added); see `test_f19_route.py`.

What the edit routes are sent (PIP-22): through `make_copy` (`test_f19_route.py`'s shapes), the
image uploaded to ComfyUI and the image in the cloud request are 8-bit PNGs (mode `L` or `RGB`)
at most 1,600 px on the long side, made from the descreened working region: for an original of
at most 1,600 px, the whole descreened original at its own size; for a 4,000 x 5,000 original, a
reduced region. Never the original file's bytes.
"""

from __future__ import annotations

import importlib.util
import json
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


def _edit():
    from portraits.restore import edit_fallback

    return edit_fallback


def _ctx(tmp_path, monkeypatch, comfy, overrides=None):
    ov = {"models.comfyui.endpoint": comfy.endpoint, **(overrides or {})}
    settings, env = H.settings_and_env(tmp_path, monkeypatch, ov)
    clock = H.fake_clock()
    http = H.ClientSpy(H.http_client(settings, env, clock, tmp_path))
    return H.make_ctx(settings, env, clock=clock, http=http), clock


def _committed_workflow() -> dict:
    return json.loads(H.WORKFLOW_FILE.read_text(encoding="utf-8"))


# --- the files the card creates ------------------------------------------------------------------


def test_f19_the_prompt_is_enhance_v2_without_the_green_background_and_cutout_keyed_is_not():
    # ruling 2026-12-10 (Neon 4.1): enhance.md, v2, replaces the copy of enhance_keyed.md
    assert H.PROMPT_FILE.is_file(), H.PROMPT_FILE
    text = H.PROMPT_FILE.read_text(encoding="utf-8")
    assert H.PROMPT_VERSION in text.splitlines()[0].split()
    assert "00ff00" not in text.lower()
    assert "green" not in text.lower()
    assert H.RESTORATION_LINE in text
    assert H.PROTO_PROMPT.is_file()  # the prototype's prompt stays as history
    assert not (H.PROMPT_FILE.parent / "enhance_keyed.md").exists()
    assert not (H.PROMPT_FILE.parent / "cutout_keyed.md").exists()


def test_f19_the_committed_workflow_is_comfyuis_api_format_with_load_save_seed_and_the_model():
    wf = _committed_workflow()
    assert isinstance(wf, dict) and wf
    for node_id, node in wf.items():
        assert isinstance(node, dict), node_id
        assert isinstance(node.get("class_type"), str) and node["class_type"], node_id
        assert isinstance(node.get("inputs"), dict), node_id
    kinds = set(H.nodes_of(wf).values())
    assert "LoadImage" in kinds
    assert "SaveImage" in kinds
    assert any(n in ("seed", "noise_seed") for _, _, n, _ in H.walk_inputs(wf))
    text = H.WORKFLOW_FILE.read_text(encoding="utf-8").lower().replace("-", "_")
    assert "qwen_image_edit_2511" in text


# --- the exchange with ComfyUI -------------------------------------------------------------------


@pytest.mark.loopback
def test_f19_edit_locally_uploads_queues_the_workflow_with_prompt_and_seed_polls_and_fetches(
    tmp_path, monkeypatch
):
    rng = np.random.default_rng(19)
    image = H.to_png(rng.random((48, 40, 3)))
    result = H.to_png(rng.random((96, 80, 3)))
    prompt = "Restore this photograph. f19-marker-prompt"
    with H.FakeComfyUI(result, pending_polls=2) as comfy:
        ctx, clock = _ctx(tmp_path, monkeypatch, comfy)
        start = clock.now()

        got = H.run_with_limit(lambda: _edit().edit_locally(ctx, image, prompt=prompt, seed=4242))

        assert got == result
        # every request went through the one client: upload, queue, then reads
        methods = ctx.http.methods()
        assert methods[:2] == ["post_file", "post_json"], methods
        assert set(methods[2:]) <= {"get", "get_json"}, methods
        assert all(url.startswith(comfy.endpoint) for _, url in ctx.http.calls)
        assert len(comfy.log) == len(ctx.http.calls)
        # uploaded: the image, unchanged, in the field `image`
        assert len(comfy.uploads) == 1
        assert comfy.uploads[0]["data"] == image
        uploaded = "f19-upload-0.png"
        # queued: the committed workflow, with the upload, the prompt and the seed
        assert len(comfy.prompts) == 1
        sent = comfy.prompts[0]["prompt"]
        assert H.nodes_of(sent) == H.nodes_of(_committed_workflow())
        loads = [
            v for _, kind, n, v in H.walk_inputs(sent) if kind == "LoadImage" and n == "image"
        ]
        assert loads == [uploaded]
        assert any(prompt in s for s in H.strings_in(sent))
        seeds = H.seeds_in(sent)
        assert seeds and all(s == 4242 for s in seeds)
        # polled until done, then fetched what the outputs named
        assert comfy.polls() >= 3
        views = comfy.views()
        assert any(q.get("filename") == ["f19-result-0.png"] for q in views), views
        # the order: upload, queue, history, view
        paths = [p for _, p, _ in comfy.log]
        assert paths.index("/upload/image") < paths.index("/prompt")
        first_history = next(i for i, p in enumerate(paths) if p.startswith("/history/"))
        assert paths.index("/prompt") < first_history < paths.index("/view")
    assert (clock.now() - start).total_seconds() > 0  # the polls waited on ctx.clock


@pytest.mark.loopback
@pytest.mark.parametrize("mode", ["prompt_error", "history_error"])
def test_f19_an_error_from_comfyui_is_edit_fallback_unavailable(mode, tmp_path, monkeypatch):
    image = H.to_png(np.full((32, 32, 3), 0.5))
    with H.FakeComfyUI(H.to_png(np.zeros((8, 8, 3))), mode=mode) as comfy:
        ctx, _ = _ctx(tmp_path, monkeypatch, comfy)
        with pytest.raises(_edit().EditFallbackUnavailable) as err:
            H.run_with_limit(lambda: _edit().edit_locally(ctx, image, prompt="p", seed=1))
    assert "edit fallback unavailable" in str(err.value).lower()
    assert comfy.views() == []


@pytest.mark.loopback
def test_f19_a_time_out_is_edit_fallback_unavailable(tmp_path, monkeypatch):
    image = H.to_png(np.full((32, 32, 3), 0.5))
    with H.FakeComfyUI(H.to_png(np.zeros((8, 8, 3))), mode="never_done") as comfy:
        limit = {"restore.edit_fallback.time_limit_s": 30.0}
        ctx, clock = _ctx(tmp_path, monkeypatch, comfy, limit)
        start = clock.now()
        with pytest.raises(_edit().EditFallbackUnavailable) as err:
            H.run_with_limit(lambda: _edit().edit_locally(ctx, image, prompt="p", seed=1))
        assert comfy.polls() >= 1
    assert "edit fallback unavailable" in str(err.value).lower()
    assert (clock.now() - start).total_seconds() >= 30.0  # waited out the limit, on ctx.clock
    assert comfy.views() == []


# --- the client's multipart upload, only at ComfyUI ----------------------------------------------


@pytest.mark.loopback
def test_f19_the_one_client_uploads_a_file_to_comfyui_by_post_file(tmp_path, monkeypatch):
    image = H.to_png(np.full((24, 20, 3), 0.3))
    with H.FakeComfyUI(None) as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        client = H.http_client(settings, env, H.fake_clock(), tmp_path)
        answer = H.run_with_limit(
            lambda: client.post_file(
                f"{comfy.endpoint}/upload/image",
                {"image": ("f19.png", image, "image/png")},
                {"overwrite": "true"},
            )
        )
        assert answer == {"name": "f19-upload-0.png", "subfolder": "", "type": "input"}
        assert len(comfy.uploads) == 1
        assert comfy.uploads[0]["data"] == image
        assert comfy.uploads[0]["filename"] == "f19.png"
        assert "overwrite" in comfy.uploads[0]["fields"]


@pytest.mark.loopback
def test_f19_post_file_is_refused_anywhere_but_the_comfyui_endpoint(tmp_path, monkeypatch):
    from portraits.net.client import HostNotAllowedError

    image = H.to_png(np.full((8, 8, 3), 0.3))
    with H.FakeComfyUI(None) as comfy, H.FakeComfyUI(None) as other:
        ov = {
            "models.comfyui.endpoint": comfy.endpoint,
            "models.local.endpoint": other.endpoint + "/v1",
        }
        settings, env = H.settings_and_env(tmp_path, monkeypatch, ov)
        client = H.http_client(settings, env, H.fake_clock(), tmp_path)
        for url in (
            f"{other.endpoint}/upload/image",  # the local model server: loopback, not ComfyUI
            "https://commons.wikimedia.org/w/api.php",  # an allowlisted source
            "https://example.org/upload/image",
        ):
            with pytest.raises(HostNotAllowedError):
                client.post_file(url, {"image": ("x.png", image, "image/png")})
        assert comfy.calls() == 0
        assert other.calls() == 0


# --- what the edit routes are sent (PIP-22) ------------------------------------------------------


def _route():
    from portraits.restore import route

    return route


def _client_ctx(settings, env, tmp_path):
    clock = H.fake_clock()
    http = H.http_client(settings, env, clock, tmp_path)
    return H.make_ctx(settings, env, clock=clock, http=http)


def _assert_model_png(data: bytes, original_bytes: bytes):
    info = H.png_info(data)
    assert info["format"] == "PNG"
    assert info["mode"] in ("L", "RGB"), info  # 8-bit
    assert max(info["width"], info["height"]) <= 1600, info
    assert data != original_bytes
    return info


@pytest.mark.loopback
def test_f19_the_edit_fallback_is_sent_the_descreened_original_as_a_png_never_the_original_file(
    tmp_path, monkeypatch
):
    rgb, cut, face = H.example()
    original_file = H.to_png(rgb)  # the original as a file
    with H.FakeComfyUI(None, mode="prompt_error") as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        ctx = _client_ctx(settings, env, tmp_path)
        H.run_with_limit(
            lambda: _route().make_copy(
                ctx,
                H.original(rgb, face),
                _route().CopyOptions(attempt=1),
                upscaler=H.stub_upscaler(),
                matter=H.stub_matter(cut),
            )
        )
        assert len(comfy.uploads) == 1
        sent = comfy.uploads[0]["data"]
    info = _assert_model_png(sent, original_file)
    h, w = rgb.shape[:2]
    assert (info["height"], info["width"]) == (h, w)  # the whole descreened original
    expected = H.descreened(rgb, face, settings)
    assert float(np.abs(H.grey_of(H.decode(sent)) - expected).mean()) <= 0.02


@pytest.mark.loopback
def test_f19_a_4000_by_5000_original_is_sent_as_a_reduced_working_region_png_at_most_1600_px(
    tmp_path, monkeypatch
):
    rgb, face = H.large_original()
    assert rgb.shape == (5000, 4000, 3)
    with H.FakeComfyUI(None, mode="prompt_error") as comfy:
        settings, env = H.settings_and_env(
            tmp_path, monkeypatch, {"models.comfyui.endpoint": comfy.endpoint}
        )
        ctx = _client_ctx(settings, env, tmp_path)
        H.run_with_limit(
            lambda: _route().make_copy(
                ctx,
                H.original(rgb, face),
                _route().CopyOptions(attempt=1),
                upscaler=H.stub_upscaler(),
                matter=H.stub_matter(np.ones((5000, 4000), np.float32)),
            ),
            120.0,
        )
        assert len(comfy.uploads) == 1
        sent = comfy.uploads[0]["data"]
    info = _assert_model_png(sent, b"")
    assert min(info["width"], info["height"]) >= 400  # a real picture of the region
    assert len(sent) < 5 * 1024 * 1024
