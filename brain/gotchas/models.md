# Model gotchas

- 2026-12-10 · F-17 · A regular or first-pass cloud call needs a `run_id` (night and per-teacher caps); every step that can be routed to the cloud must pass one (F-62 for same-photo and note kind).
- 2026-12-10 · F-17 · Not verified: that llama-server accepts `response_format` of type `json_schema` with `strict`; check in F-27.
- 2026-12-10 · F-43 · Strict JSON-schema mode at the cloud wants every property in `required`.
- 2026-12-10 · F-19 · The ComfyUI workflow names three model files (the fp8 UNet, `qwen_2.5_vl_7b_fp8_scaled`, `qwen_image_vae`); their names and licences are to verify at install.
