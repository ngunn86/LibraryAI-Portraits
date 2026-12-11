# F-19 fixtures: a fake ComfyUI, canned edit answers, helpers

**Nothing here is recorded: every answer is hand-made.** F-19 reaches no source host; its two outside parties are ComfyUI (on loopback at the workstation) and OpenRouter's image model, and neither is reachable from Claude's cloud workspace (no ComfyUI, and the proxy blocks the hosts). On 2026-12-10 the shapes were written by hand from their documented APIs:

- **ComfyUI** (`f19_helpers.FakeComfyUI`, served on 127.0.0.1 at port 0 for the tests marked `loopback`): `POST /upload/image` (multipart, field `image`) answers `{"name", "subfolder", "type": "input"}`; `POST /prompt` (`{"prompt": <API-format workflow>}`) answers `{"prompt_id", "number", "node_errors"}`; `GET /history/<prompt_id>` answers `{}` until the prompt is done, then `{<prompt_id>: {"prompt", "outputs": {<node id>: {"images": [{"filename", "subfolder", "type": "output"}]}}, "status": {"status_str", "completed", "messages"}}}`; `GET /view?filename=&subfolder=&type=` answers the image bytes. It can also fail on `/prompt` (HTTP 500), never finish, or finish with status `error`.
- **OpenRouter's image model** (`f19_helpers.openrouter_image_answer`): a chat completion whose `choices[0].message.images[0].image_url.url` is a `data:image/png;base64,...` URL, with `usage.cost` in dollars (the shape of F-17's hand-made `openrouter_image_answer.json`).

When the workstation has a real ComfyUI with Qwen-Image-Edit-2511 (F-27), compare a real exchange with the fake; a difference that matters is a ruling in `brain/rulings.md` first, since the tests are locked.

## What's here

- `f19_helpers.py`: the example original (`charles-fillmore`, read in place through F-30's generator), F-30's synthetic copies as the edit model's answers (`tests/fixtures/f30/make_copies.py`, read-only: a copy 2.8x larger, sharpened, rescaled and shifted, or with the eyes and mouth moved by about 1.2 dot cells), a 4,000 x 5,000 original made from Holmes, settings and secrets in the test's folder (through F-51's readers; the fake OpenRouter key is built at run time), F-04's test context, F-06's one network client (`http_client`, through which the edit fallback reaches ComfyUI, ruling 2026-12-10) and `ClientSpy` (records each client method and URL), spies around F-56's stand-in upscaler and matter, `SizeMatter` (answers a synthetic copy's true figure by its size), `FakeComfyUI`, `RecordingHttp`, and `run_with_limit` (a real-time guard so a hung wait fails instead of hanging the suite).

No image files are committed: every picture is made in the test or read in place from `prototype/` and `tests/fixtures/f30/`.
