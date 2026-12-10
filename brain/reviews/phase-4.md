# Review packet: phase 4, models (2026-12-10)

For Gemini Neon. A review proposes; save your notes beside this file as `phase-4-gemini.md`.

## What to review

The branch `phase/4-models`: compare https://github.com/ngunn86/LibraryAI-Portraits/compare/phase/3-imaging...phase/4-models (this also shows Phase 2, which Phase 4 builds on; the Phase 4 cards are F-17, F-57, F-43, F-18, F-21, F-19, F-55). It turns on the model client (the local vision model on loopback first, the cloud only when switched on), and the four model steps: pre-check, same-photograph tie-break, draft check and note kind, plus the enhance route (local chain, then the Qwen edit fallback through ComfyUI, then the cloud).

## The cards

See [phase-4-notes.md](phase-4-notes.md).

## How it was built and checked

As in Phase 1 ([phase-1.md](phase-1.md)). Every model answer in the tests comes from a stub or a loopback stand-in server; no real model was called.

## Look hard at

1. **Spend** (`src/portraits/models/client.py`, `ledger.py`; RUN-04, D-54): can a cloud call happen without its budget being checked first, or be booked twice or not at all?
2. **Cloud off means off** (`models/client.py`, `restore/route.py`; D-79, SRC-01): with `models.cloud.enabled` false, can anything reach OpenRouter?
3. **The same-family rule** (`models/draft_check.py`; PIP-09): can a draft made by the Qwen edit fallback be checked by a Qwen model?
4. **Verdicts** (`models/precheck.py`, `draft_check.py`, `same_photo_check.py`; PIP-02, PIP-09, D-50): can a model's "pass" let through what code should refuse? Is "unsure" always "same"?
5. **ComfyUI** (`restore/edit_fallback.py`, `net/client.py` `post_file`): only on loopback, only through the one client?
6. **Weight:** anything heavier than the owner asked for.

## Known and already queued

- F-62 (Phase 4 cleanup, not built yet): `run_id` on same-photo and note-kind requests, the trial budget on compare, F-04's flaky migration test.
- Not verified until the workstation: llama-server's strict JSON-schema support; the ComfyUI workflow's model file names and licences.
