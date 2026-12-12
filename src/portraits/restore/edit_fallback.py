"""The edit fallback (PIP-25): Qwen-Image-Edit-2511 through ComfyUI's API on loopback."""

from __future__ import annotations

import copy
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlencode

import httpx

from portraits.net.client import HostNotAllowedError, HttpStatusError

WORKFLOW = Path(__file__).with_name("workflows") / "qwen_image_edit_2511.json"
# placeholders in the committed workflow, filled in for each request
IMAGE_SLOT = "{{image}}"
PROMPT_SLOT = "{{prompt}}"
POLL_S = 2.0  # proposed: the wait between two looks at ComfyUI's history

# what ComfyUI not answering, or answering badly, looks like through the one client
_FAILURES = (HttpStatusError, HostNotAllowedError, httpx.HTTPError, OSError, ValueError, KeyError)


class EditFallbackUnavailable(Exception):
    """ComfyUI didn't make the copy: an error, no answer, no image, or the time limit passed."""

    def __init__(self, why: str) -> None:
        super().__init__(f"edit fallback unavailable: {why}")


@lru_cache(maxsize=8)
def _read(path: str, size: int, mtime_ns: int) -> bytes:
    return Path(path).read_bytes()


def _workflow_bytes() -> bytes:
    """The workflow file as it is now: read again whenever its path, size or mtime changes."""
    st = WORKFLOW.stat()
    return _read(str(WORKFLOW), st.st_size, st.st_mtime_ns)


def _committed() -> dict:
    return json.loads(_workflow_bytes().decode("utf-8"))


def workflow_tag() -> str:
    """The workflow's file name and the first 12 hex characters of its contents' SHA-256, for
    the cache keys: an edited workflow is never served a stored copy (RUN-03, Neon R2-11)."""
    try:
        digest = hashlib.sha256(_workflow_bytes()).hexdigest()[:12]
    except OSError:
        digest = "unreadable"  # edit_locally then fails as unavailable; nothing is stored
    return f"{WORKFLOW.name}@{digest}"


def build_workflow(image_name: str, prompt: str, seed: int) -> dict:
    """The committed workflow with the uploaded image's name, the prompt and the seed."""
    workflow = copy.deepcopy(_committed())
    for node in workflow.values():
        inputs = node.get("inputs") or {}
        for name, value in inputs.items():
            if value == IMAGE_SLOT:
                inputs[name] = image_name
            elif value == PROMPT_SLOT:
                inputs[name] = prompt
            elif name in ("seed", "noise_seed"):
                inputs[name] = int(seed)
    return workflow


def _finished(entry: dict) -> bool:
    """Whether a history entry is finished: an error is, `status.completed` false isn't yet."""
    status = entry.get("status") or {}
    return status.get("status_str") == "error" or status.get("completed") is not False


def _cancel(ctx, base: str, prompt_id: str) -> None:
    """Best effort: stop the timed-out job on the worker card and drop it from ComfyUI's queue.
    ComfyUI answers both with an empty body; nothing here may hide the time-out."""
    for path, body in (
        ("/interrupt", {"prompt_id": prompt_id}),
        ("/queue", {"delete": [prompt_id]}),
    ):
        try:
            ctx.http.post_json(f"{base}{path}", body)
        except Exception:  # noqa: BLE001 - an empty answer or an error changes nothing
            pass


def _finished_image(entry: dict, workflow: dict) -> dict:
    """The output image a finished prompt names (the SaveImage node's first, if it has one)."""
    status = entry.get("status") or {}
    if status.get("status_str") == "error":
        raise EditFallbackUnavailable("ComfyUI reported an error running the workflow")
    outputs = entry.get("outputs") or {}
    save = [k for k, v in workflow.items() if v.get("class_type") == "SaveImage"]
    for node_id in [*save, *outputs]:
        images = (outputs.get(node_id) or {}).get("images") or []
        if images:
            return images[0]
    raise EditFallbackUnavailable("the finished workflow named no image")


def edit_locally(ctx, image: bytes, *, prompt: str, seed: int) -> bytes:
    """Upload `image` (PNG bytes) to ComfyUI, queue the workflow with `prompt` and `seed`, wait
    for its history and fetch the result, within `restore.edit_fallback.time_limit_s` on
    `ctx.clock`. Every request goes through `ctx.http`. Raises EditFallbackUnavailable."""
    base = str(ctx.settings.value("models.comfyui.endpoint")).rstrip("/")
    limit = float(ctx.settings.value("restore.edit_fallback.time_limit_s"))
    deadline = ctx.clock.monotonic() + limit
    digest = hashlib.sha256(bytes(image)).hexdigest()[:12]
    try:
        uploaded = ctx.http.post_file(
            f"{base}/upload/image",
            # a name per image, so two jobs never share (or overwrite) an upload
            {"image": (f"portraits-enhance-{digest}.png", bytes(image), "image/png")},
            {"overwrite": "true"},
        )
        workflow = build_workflow(str(uploaded["name"]), prompt, seed)
        queued = ctx.http.post_json(f"{base}/prompt", {"prompt": workflow})
        if queued.get("node_errors"):
            raise EditFallbackUnavailable("ComfyUI refused the workflow (node errors)")
        prompt_id = str(queued["prompt_id"])
        while True:
            history = ctx.http.get_json(f"{base}/history/{quote(prompt_id, safe='')}")
            entry = (history or {}).get(prompt_id)
            if entry and _finished(entry):
                found = _finished_image(entry, workflow)
                break
            left = deadline - ctx.clock.monotonic()
            if left <= 0:
                _cancel(ctx, base, prompt_id)
                raise EditFallbackUnavailable(
                    f"no result within restore.edit_fallback.time_limit_s ({limit:g} s)"
                )
            ctx.clock.sleep(min(POLL_S, left))
        query = urlencode(
            {
                "filename": found["filename"],
                "subfolder": found.get("subfolder", ""),
                "type": found.get("type", "output"),
            }
        )
        resp = ctx.http.get(f"{base}/view?{query}")
        if not resp.ok or not resp.body:
            raise EditFallbackUnavailable(f"ComfyUI's /view answered HTTP {resp.status}")
        return bytes(resp.body)
    except EditFallbackUnavailable:
        raise
    except _FAILURES as e:
        raise EditFallbackUnavailable(f"{type(e).__name__}: {e}") from e
