# Phase 4 notes: models (2026-12-10)

See [phase-1-notes.md](phase-1-notes.md) for how the night ran.

## What was built

| Card | Built | Acceptance tests |
|---|---|---|
| F-17 | The model client: local endpoint on loopback, optional cloud, JSON schema forced, the step cache, the time and spend ledgers, every budget checked before sending, the family rule, the stub | 52 |
| F-57 | Note kind | 9 |
| F-43 | Same-photograph tie-break (unsure counts as the same, D-50) | 12 |
| F-18 | Pre-check (a model "pass" can still fail by code) | 30 |
| F-21 | Draft check and compare-with-target, with the same-family rule | 21 |
| F-19 | Enhance and cut-out: local chain first, the Qwen edit fallback through ComfyUI, the cloud last | 31 |
| F-55 | Gate (verifier): one original through every model step locally, with schemas, ledgers and image limits; cloud off means nothing reaches OpenRouter; server down means `ModelUnavailable` | 6 |

Suite on the gate: 1,174 passed.

## What the reviews caught

- F-17: a cloud call with no run could skip the night and per-teacher caps.
- F-43: a schema field that strict mode at the cloud would refuse.
- F-19: with routes off, a re-run repeated the same 10-minute ComfyUI call.

## Rulings

ComfyUI goes through the one network client (`post_file`); candidates carry a `run_id`. Details in [../rulings.md](../rulings.md).

## Red runs that weren't the card's code

- **F-18 merged with one failing test.** F-17's late fix (refuse a cloud call with no run) broke one of F-18's locked tests. My merge helper piped the check through `tail`, which hid the failure, so F-18 and F-21 merged on a red suite. Caught on the next merge, ruled (candidates carry `run_id`), fixed by the test author and builder, and merged as a follow-up. The helper now stops on any failure.
- **F-04's two-connection migration test flaked once** ("database is locked") while about fifteen agents shared the workspace's two cores; one rerun passed. Queued for the cleanup card (a longer busy timeout in that test).

## Queued for Phase 4's cleanup (F-62)

- `same_photo_check` and `classify_note` send no `run_id`, so routing either step to the cloud would be refused, and their local time isn't counted against the run (F-55's verifier).
- `compare_with_target` takes no budget, so trial calls can't be charged to the trial budget yet (F-28 needs it).
- F-04's migration test's busy timeout.
