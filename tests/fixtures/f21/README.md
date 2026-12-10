# F-21 fixtures: canned draft-check and compare answers

**Hand-made, not recorded.** F-21 never reaches a model or a source: the draft check and the compare mode answer through F-17's stub model client, or through F-17's real client over its `RecordingHttp` in llama-server's answer shape (F-17's fixtures, read-only). Written on 2026-12-09 from the answer shapes in `prototype/prompts/draftcheck.md` (v1) and `prototype/prompts/compare.md` (v1). Notes and scores are made up.

## Files

- `canned_answers.json`: a passing draft answer (`draft_pass`), passing and failing answers with the extra `try_again` criterion, and a passing and a failing compare answer. The tests build the other failing answers (one criterion failed, malformed) from `draft_pass`.
- `f21_helpers.py`: loads F-17's helpers, the canned answers, the draft (the prototype's `prototype/out/versions/<tid>/white-1000.png`, read in place), the original's viewing copy (F-39's `viewing_copy` of `design/portraits/originals/<tid>.*`), the owner's three targets (`design/portraits/targets/`), and the expected pictures on the page colour; plus a PNG header reader.

Images are read in place and never copied or changed. No file here is written by the tests.
