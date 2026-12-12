# F-17 fixtures: canned model answers

**These answers are hand-made, not recorded.** F-17 needs no source recording: its tests never reach a real model. On 2026-12-09 the answers were written by hand from the documented response shapes of llama.cpp's `llama-server` (its OpenAI-compatible `/v1/chat/completions`, with its extra `timings` block) and of OpenRouter's chat completions (with `"usage": {"include": true}`, which adds `usage.cost` in dollars; image models return `choices[0].message.images[].image_url.url` as a `data:image/png;base64,...` URL). Ids and numbers are made up. When the workstation has a real `llama-server` (F-27), compare a real answer's shape with `llama_server_answer.json`; a difference that matters is a ruling in `brain/rulings.md` first, since the tests are locked.

## Files

- `llama_server_answer.json`: a llama-server chat completion. The tests replace `choices[0].message.content` with each case's text.
- `openrouter_answer.json`: an OpenRouter chat completion with `usage.cost` (the tests change or remove the cost).
- `openrouter_image_answer.json`: an OpenRouter image-model answer; the tests put their own PNG into the data URL.
- `f17_helpers.py`: settings and secrets in the test's folder (through F-51's readers), a fake clock, `RecordingHttp` (an F-04 `HttpPort` that records each call and answers from a function, or passes calls on to F-06's real client), `RecordingLog`, `StandInLlamaServer` (an OpenAI-style stand-in on 127.0.0.1, port 0, for the tests marked `loopback`; the answer `"drop"` closes the connection unanswered), the canned-answer builders, PNG makers, and the `teachers` and `runs` rows the ledgers refer to. Every F-51 setting name and F-04 table these tests use is named in this one file. Later cards may import it read-only.

The fake OpenRouter key is built at run time (`fake_openrouter_key()`); no secret-shaped text is committed.
