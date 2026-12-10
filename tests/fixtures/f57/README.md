# F-57 fixtures: canned note-kind answers

**Hand-made, not recorded.** F-57 makes no source requests and never reaches a real model, so there is nothing to record. The answers below were written by hand on 2026-12-09 in the shape `prototype/prompts/note_kind.md` (v2) asks for: `{"kind": ..., "summary": ...}`.

## Files

- `canned_answers.json`: one library `try_again` note per kind (`restoration`, `crop`, `outline`, `other`), each with the answer the stub model client (F-17's `stub_model_client`) gives for it. The first two are the card's main and failure examples ("the line cuts off the left ear" is `restoration`, a cut-out fault; "zoom in on the face" is `crop`).

The step-cache test also uses F-17's fixtures read-only (`tests/fixtures/f17/f17_helpers.py` and `llama_server_answer.json`): F-17's real client is given a recording HTTP port that answers in llama-server's shape, so no socket is opened and no model is called.
