# Model gotchas

- 2026-12-10 · F-17 · A regular or first-pass cloud call needs a `run_id` (night and per-teacher caps); every step that can be routed to the cloud must pass one (F-62 for same-photo and note kind).
- 2026-12-10 · F-17 · Not verified: that llama-server accepts `response_format` of type `json_schema` with `strict`; check in F-27.
- 2026-12-10 · F-43 · Strict JSON-schema mode at the cloud wants every property in `required`.
- 2026-12-10 · F-19 · The ComfyUI workflow names three model files (the fp8 UNet, `qwen_2.5_vl_7b_fp8_scaled`, `qwen_image_vae`); their names and licences are to verify at install.
- 2026-12-10 · Neon B4a · Any error after a cloud request may have been sent is treated as billed (booked at the estimate; an image call is never resent) except connection-level failures and HTTP status errors. The cloud gets a copy of the schema without the keywords Anthropic's strict mode refuses; answers are checked against the full schema.
- 2026-12-10 · Neon B3b · `ChainResult.enhanced` is None when the copy isn't used; `ChainResult.copy` always holds it for the record.
- 2026-12-12 · R2 C5/C6 · Before sending vs sent: only `JSONDecodeError` and `UnicodeDecodeError` from a response count as a possibly billed request; `TypeError`, other `ValueError`s, `UnicodeEncodeError` (a non-ASCII header), `InvalidURL`, `UnsupportedProtocol` and `NoRecordingError` are not booked or retried. `make_copy` lets `CapReached` out. Image answers and ComfyUI bytes are decoded before they are cached.
