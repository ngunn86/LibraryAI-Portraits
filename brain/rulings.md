# Rulings

Written during the build by the conductor (the Claude session that runs the build, `reference/build-process.md`). Each ruling is a judgment call on a card, within the owner's decisions and this project's rules: for example, a locked test changed beyond a plain mistake, or a card's `Owns` widened for a fix. **A ruling is never an owner decision:** anything that needs the owner is brought to the owner in chat, and what the owner settles is recorded in `decisions.md`.

Format: `- YYYY-MM-DD HH:MM · <card> · <ruling> · <why>`

## Rulings

Phase 1–4 build, night of 2026-12-09/10 (times omitted; the order is the order they were made):

- 2026-12-09 · F-02 · `parse_authors` takes `str | bytes` (bytes strict UTF-8); key works use parentheses for years, as the real authors.csv does (card said "bracketed").
- 2026-12-09 · F-04 · `cache_key` takes `route=None` (keyword-only), since RUN-03 puts the route in the cache key; `packages` is created in `0001_init.sql` (card wins over architecture; F-58's migration only adds columns). `FakeClock` offers `monotonic()` and `time()` besides `now()` and `sleep()`, so `ctx.clock` can drive F-06's client.
- 2026-12-09 · F-06 · the local model endpoint's setting is `models.local.endpoint` (as F-51 built it), not `models.local.base_url`; F-06's test helper changed by its test author.
- 2026-12-09 · F-07 · a CC BY-SA 1.0 file dual-licensed with GFDL is held.
- 2026-12-09 · F-51 · the family rule compares the alternate against each generative edit model in use and the cloud check models against the cloud image model; Gemma and Gemini are different families. "Scratch clean-up's limits" are photo-scratch limits (architecture).
- 2026-12-09 · all · import order in locked tests (ruff I001) is a plain mistake, fixed by the test author with `ruff check --fix --select I`; F-01's ruff settings name `portraits` as first-party so every worktree sorts the same.
- 2026-12-09 · F-08 and later source cards · recorded responses are hand-made (the cloud workspace's proxy blocks the sources' hosts), with made-up item ids; the README of each fixture folder says so. Real recordings, if ever made, replace them by ruling.
- 2026-12-09 · F-09 · previews are at most 1,600 px on both sides (PIP-21), so tall files get a narrower standard width.
- 2026-12-09 · F-31 · GitHub's contents answer has no commit id: `commit` is the file's blob `sha`; eligibility is reported, not stored (no column, no migration in F-31).
- 2026-12-09 · F-01 · its test of "not built yet" uses a stand-in commands package, so it doesn't break as real commands are built.
- 2026-12-09 · F-17 · a local call writes `worker_time`, not `spend` (the card over RUN-04's wording); the no-thinking field is sent as `chat_template_kwargs.enable_thinking: false` with no setting.
- 2026-12-09 · F-51 · `restore.edit_fallback.enabled` may be set in the local settings file (the install sets it false until ComfyUI is installed); its committed default stays true. `worker_card.max_minutes_per_night` is a budget, so not in the local file. Values the specs don't give are marked "proposed default" in config.py.
- 2026-12-09 · F-15 · the outline is one connected line on a figure inside the square; where the automatic crop cuts the figure at the square's edge, breaks are allowed only at that edge. `check_cutout_limits` takes optional `figure=` and `face_box=`; the face-box limit is 90% of the box inside the figure (proposed; examples measure 96–98%).
- 2026-12-09 · F-37 · a portrait id must start with its teacher id (`<teacher_id>-<n>`), checked by the path helpers. `temp_archive_store` stays in product code (features.md names "F-37's temporary archive store" as a helper later cards' tests may use).
- 2026-12-09 · F-10 · contributors (who made a picture) don't count as name matches; `fetch_by_id` takes LoC item ids; a pasted `loc.gov/resource/<id>` link is F-45's to resolve (ruling then).
- 2026-12-09 · F-04 · `open_db` connects with `check_same_thread=False` (the queue and model client run work in worker threads; F-17's loopback tests need it). Queue writes require a running job and an optional matching worker.
- 2026-12-09 · F-09 · a held file keeps F-07's licence name and kind with tier None; a refused file has all three None (the executable test wins; the docstring is corrected by the test author).
- 2026-12-09 · F-32 · SRC-08's `medium` and `bytes` are kept: F-32's Owns widens to a migration `src/portraits/db/schema/0002_f32_rights_fields.sql` adding both columns to `candidates`, and `RightsEntry` takes them. A row keeps its first `teacher_id`; a changed licence replaces licence, kind and URL with the verdict; `source` is checked against commons, loc, wellcome.
- 2026-12-09 · F-56 · F-30's locked names win: `EnhancedCopy.rgb` (not `.image`), `.alignment.correlation`; `run_chain` takes `clock=`; the mask counts as figure above 0.5.
- 2026-12-09 · F-30 · `map_mask_back` takes `original_shape=`; `local_drift` takes the copy's grey before warping, as in the prototype.
- 2026-12-09 · F-43 · F-43 keeps its own pair cache keyed by the two sorted SHA-256s, in F-04's step cache table.
- 2026-12-09 · F-07 · negated or hedged public-domain statements are refused (not, no longer, never, non-, neither, cannot, any n't word, may be, possibly, probably, unlikely, "public domain: no"); the clause ends at '. ' or ';'.
- 2026-12-09 · F-31 · F-31's Owns widens to a migration `src/portraits/db/schema/0003_f31_teacher_notes.sql` adding `notes` to `teachers` (IN-01, IN-12 are fixed); an author with a row problem stays on the list; ids match only when accepted.
- 2026-12-09 · F-35 · enrichment is opt-in (`sync_teachers(..., enrich=False)`) so F-31's locked tests stand; F-25's nightly run passes `enrich=True`.
- 2026-12-09 · F-41 · `check_bw` lives in `imaging/versions.py` (the card over STY-08's Verify line); `render_portrait` takes F-51's `Settings`.
- 2026-12-10 · F-34 · on Wellcome, as on the LoC (F-10), contributors (who made the picture) don't count as matches: only subjects and the work's own heading do. F-34's test author changes the tests; the card gets a ruling sentence.
- 2026-12-10 · F-21 · `passed` comes from the criteria alone; compare mode runs under the `draft_check` step.
- 2026-12-10 · F-18 · a model 'pass' with heavy damage fails the pre-check.
- 2026-12-10 · F-19 · the edit fallback's ComfyUI requests go through net/client.py (one network client): F-19's Owns widens to add a loopback-only multipart upload (`post_file`) to the client.
- 2026-12-10 · F-11 · a recorded SHA-256 must match a later download of the same original, else `OriginalChanged` and nothing stored.
- 2026-12-10 · F-24 · `Draft` is defined in `pipeline/portrait.py`; a portrait id is reserved (committed) before any file is written.
- 2026-12-10 · F-61 · Phase 2 cleanup card added: held originals stay held without a credit (found by F-54's verifier); F-01's loopback test can't hang the suite.

Fixes for Gemini Neon's audit of Phases 1–4 ([reviews/phases-1-4-gemini-triage.md](reviews/phases-1-4-gemini-triage.md)), 2026-12-10. A batch is named for its row in the triage:

- 2026-12-10 · Neon B1B · `open_db` also retries the switch to WAL until `BUSY_TIMEOUT_S`: SQLite fails `PRAGMA journal_mode = WAL` with "database is locked" at once, without calling the busy handler (measured by the batch's test author). Within B1B's Owns.
- 2026-12-10 · Neon B1D · F-01's `test_f01_every_kind_of_name_lookup_is_refused` stops expecting an unmarked test to look up localhost (Neon 1.7). F-53's inner run is scoped to the tests that build fake secrets (`CONSTRUCTIONS`), and B1D's hardening and scrub tests join it.
- 2026-12-10 · Neon B2A · `thumb.wikimedia.org` joins the exact host lists in F-09's registry test, F-51's settings test and F-54's allowlist test (Neon 2.2). Spaces stay allowed in URLs (F-54 replays recorded searches with spaces; httpx percent-encodes them and the host comes from httpx's own parse).
- 2026-12-10 · Neon B2C · F-08's test reads works with `include_works=True`; F-09, F-38 and F-54's hand-made recordings get `redirects=1` URLs and lose the P50 work lookups (Neon 2.2, 2.8).
- 2026-12-10 · Neon B2D · F-34's Wellcome image links are `full/max` (Neon 2.5). B2D also wraps `original_credit` in `loc.py`, so a CC credit without its links leaves credit None, as in commons.py and wellcome.py. A sized IIIF entry competes with the plain files; unsized ones are the fallback, so F-10's no-info.json rule holds.
- 2026-12-10 · Neon B2E · F-31's refused-id test expects `ids_from = 'refused'` (Neon 2.6).
- 2026-12-10 · Neon B3A · F-12's unit test of the YuNet path follows the packaged model; 3.5's SIFT part stays (F-39's helper can't keep F-42's feature caching and mirror check), only grey and dhash are shared.
- 2026-12-10 · Neon B3B · new settings `restore.allow_unchecked_models` (off; not settable in the local file; F-56's tests turn it on for stand-in models) and `restore.cpu_threads` (default 4); B3B's Owns widens to `config.py` for them. `ChainResult.copy` always keeps the copy (PIP-13); `enhanced` is None when not used, and `route.py` takes the record copy from `ChainResult.copy` (a one-line follow-up on B4B's branch).
- 2026-12-10 · Neon B4A · the night caps (spend and worker-card time) belong to the night window, not the run (Neon 4.3): F-17's ledger and client tests now say another run in the same night shares the budget and a run in another night has its own. The night window is the 24 hours from `schedule.hour`:00 UTC holding the run's start (claude); a run with no start on record uses the window holding now. F-17's cloud test and F-18's pre-check test expect the stripped wire schema in the cloud request (Neon 4.5); the full schema is still checked locally. A failed try books its time only when it took more than 0 s (F-55's fake clock).
- 2026-12-10 · Neon B4B · the enhance prompt becomes `models/prompts/enhance.md` version `v2`, named `enhance`, with no green background (Neon 4.1): F-19's tests follow it; the prototype's `enhance_keyed.md` stays in `prototype/` as history. B4B's Owns widens to `check_time` in `models/ledger.py` (excluding `backend='cpu'`), `restore/cloud_edit.py`'s prompt name and F-19's unit test. F-55's ledger line accepts enhance rows booked `cpu` or `local` (Neon 4.2), changed by F-55's verifier.
- 2026-12-10 · Neon B4C · B4C's Owns widens to `ModelRequest.route` and `_plan` honouring `route="local"` in `models/client.py`; the packaged targets are the same files as B3A's, and the package-data line is B3A's (`**/*.png`).

Fixes for Gemini Neon's round 2 audit ([reviews/phases-1-4-round2-triage.md](reviews/phases-1-4-round2-triage.md)), 2026-12-12, built as batches C1–C7 on `fixes-round-2`:

- 2026-12-12 · R2 C2 · B2D's CC BY LoC test (`test_b2d_a_cc_by_loc_item_is_refused_for_its_missing_credit_instead_of_raising`) and F-09's builder unit test for a file without a title expect a refusal naming the credit: any credit `ValueError` refuses the candidate (R2-10 supersedes B2D's "credit None, still tier 2").
- 2026-12-12 · R2 C3 · B3A's decode test accepts GIF and JPEG 2000 (R2-3); its `model_image` test expects a picture with alpha composited onto white (R2-9).
- 2026-12-12 · R2 C4 · C4's test author takes `suggestion` from `f35_helpers` in its own test (B2E's helpers don't export it); no product change.
- 2026-12-12 · R2 C5 · B4A's unit test models a 2xx without JSON as `json.JSONDecodeError`, what the client really raises; a plain `ValueError`, `TypeError`, `UnicodeEncodeError`, `httpx.InvalidURL` or `UnsupportedProtocol` is an error before sending: not booked, not retried.
- 2026-12-12 · R2 C6 · F-19's cap test expects `CapReached` to propagate out of `make_copy`, one request sent (R2-6). The compare prompt is the package's own `models/prompts/compare.md`, version 2 ("pass means 4 or 5"); F-21's two prompt tests compare against it; `prototype/prompts/compare.md` stays as history. A remake carrying a library note may use the local edit route again after an edit-route draft, only while the cloud is off (*claude*).
- 2026-12-12 · R2 C7 · One URL check, `net.client.check_endpoint_url(url, *, loopback)`, used by `config.py` and `models/client.py`: it refuses backslashes, control characters, credentials, other schemes, ports outside 1–65535, and, for a non-loopback endpoint, anything but https on 443. A refused endpoint's message shows only scheme, host and port.
