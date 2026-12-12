"""The last resort (PIP-25): the cloud image model through F-17's client, `call_image`."""

from __future__ import annotations

from portraits.models.client import ImageAnswer, ModelRequest

STEP = "enhance"
PROMPT_NAME = "enhance"  # models/prompts/enhance.md (Neon 4.1)


def ask_cloud(
    ctx,
    image: bytes,
    *,
    prompt: str,
    attempt: int,
    prompt_version: str = "v1",
    note: str | None = None,
    teacher_id: str | None = None,
    run_id: int | None = None,
) -> ImageAnswer:
    """One `call_image` request; the answer with its cost. F-17's client checks the setting and
    the caps, books the cost and the seconds, and caches; nothing is booked here."""
    request = ModelRequest(
        step=STEP,
        prompt_name=PROMPT_NAME,
        prompt_version=prompt_version,
        text=prompt,
        schema=None,
        images=(bytes(image),),
        teacher_id=teacher_id,
        run_id=run_id,
        attempt=int(attempt),
        note=note,
    )
    return ctx.models.call_image(request)


def edit_in_cloud(ctx, image: bytes, *, prompt: str, attempt: int, **kw) -> bytes:
    """The cloud image model's copy of `image` (PNG bytes), as image bytes. `kw`: `ask_cloud`'s
    optional fields (`prompt_version`, `note`, `teacher_id`, `run_id`)."""
    return ask_cloud(ctx, image, prompt=prompt, attempt=attempt, **kw).image
