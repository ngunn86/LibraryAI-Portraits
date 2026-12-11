# Triage: Gemini Neon's audit of Phases 1–4 (2026-12-10)

Neon's audit ([phases-1-4-gemini.md](phases-1-4-gemini.md), pushed by the owner's Neon session as `Neon Review.md`, renamed here to the playbook's name) has **14 must-fix, 15 should-fix and 4 nits**. **All are accepted** except three parts, declined or put off with a reason below. **None needs the owner.** Two "real API" claims were checked: Anthropic's structured outputs don't accept `minimum`/`maximum`/string-length bounds or array bounds beyond 0–1 (confirmed in Anthropic's docs); Wikimedia's move of thumbnails to `thumb.wikimedia.org` is a real plan in Wikimedia's Phabricator (T427465, T431719), not confirmed rolled out, so the host is added and `upload.wikimedia.org` stays.

The fixes are built as **14 batches**, each like a card on `review/phase-N-gemini`: failing regression tests first, written by a test author and locked; then the fix by a builder; the test run in a clean venv; a fresh review. Phase 4's queued cleanup **F-62 is folded into batch B4c**. Each phase's batches merge into its phase branch, then the phase branches are merged forward (1 into 2, 3 and 4; 2 and 3 into 4).

| # | Sev | Finding (IDs) | Batch | The fix (Claude's choices marked *claude*) |
|---|---|---|---|---|
| 1.1 | must | Archive files written `0600`; `library-ship`/`hermes-app` can't read them (OUT-12, OUT-15, D-80) | B1a | `chmod 0640` before the rename; test |
| 1.2 | must | `System/reports/` refused (OUT-06) | B1a | `report_path()` and the parse case |
| 1.3 | should | Queue fencing opt-in; `BEGIN IMMEDIATE` inside a caller's transaction (RUN-02, RUN-07) | B1b | Refuse when `conn.in_transaction`; *claude*: `worker=` stays optional (F-04's locked tests call without it) and every product caller passes it (F-25's card says so) — making it required is **declined** |
| 1.4 | should | Secrets file mode check too loose; `paths.env_file` ignored; non-UTF-8 crash (IN-11, RUN-13) | B1c | `mode & ~0o640`; use `paths.env_file`; `UnicodeDecodeError` → `ConfigError` |
| 1.5 | should | Endpoint URLs not host-checked; two same-family pairs unchecked (SRC-01, PIP-09) | B1c | Parse with `urlsplit`: https, a host, no credentials, `openrouter.ai` for the cloud; check `draft_check.cloud_model` against the edit model and the local model against the cloud image model |
| 1.6 | should | `check_same_thread=False` everywhere; `migrate` creates its table outside `BEGIN IMMEDIATE` (the real cause of F-04's flake) | B1b | `check_same_thread` only in `open_test_db`; the table inside the immediate transaction; busy timeout before WAL |
| 1.7 | should | Offline guard: loopback lookups unguarded, secrets/proxies visible at collection, subprocesses (RUN-06) | B1d | Guard lookups behind the marker; clear in `pytest_configure` (and `FTP_PROXY`); subprocess note |
| 1.8 | should | F-53's scan reruns the whole suite (weight) | B1d | Scope the inner run to the secret-handling tests |
| 1.9 | nit | CLI errors unscrubbed; relative path in `validate_package_folder`; fixed temp name in `backup_db` | B1d, B1b | Scrub, `.resolve()`, `mkstemp` and `mkdir` |
| 2.1 | must | Allowlist bypasses: env proxies, parser differences, non-443 ports, external→loopback redirects (SRC-01) | B2a | `trust_env=False`; validate with `httpx.URL`, refuse credentials/backslashes/odd ports; refuse external→loopback redirects |
| 2.2 | must | `thumb.wikimedia.org`; no `redirects=1`; `NonFree`/`Restrictions` ignored (SRC-01, SRC-02, PIP-21) | B2a (host), B2c | Add the host (settings, client, Commons source, spec, hand-off); `redirects=1`; refuse `NonFree` or any `Restrictions` |
| 2.3 | must | Licence false-accepts (`PD-not-US`, …) and LoC advisory errors; LoC advisories are conjunctive (SRC-02) | B2b | Explicit safe PD tokens; refuse restriction words; strip LoC's boilerplate link before checking; LoC advisories joined (any restriction refuses) |
| 2.4 | must | CC BY/BY-SA credits without links pass (SRC-11, D-48) | B2b | Refuse a CC credit missing either link |
| 2.5 | must | LoC headings may be plain strings; IIIF entries dropped; Wellcome `max`, `accessConditions`, 410; LCNAF trailing period (SRC-03..06) | B2d | *claude*: accept both string and object headings; `if` not `elif`; `full/max`; refuse non-open access; 410 = gone; strip the period; http or https ids |
| 2.6 | should | Sync/enrich state: stale suggestion, `dates_from` stuck, list Q-id not fetched, refused Q-id not stored (IN-12, IN-13, SRC-06a) | B2e | All four, with *claude*: `ids_from = 'refused'` marks a refused list id (no new column), and survey skips it |
| 2.7 | should | Shared photographs overwrite the first teacher's match provenance (SRC-08) | B2e | Keep the first teacher's match fields |
| 2.8 | should | `fetch_person` always fetches works (politeness) | B2c | `include_works=False` by default; enrichment asks for them |
| 2.9 | nit | `get_json` on a 200 CAPTCHA; survey times not `utc_iso` | B2a, B2e | Raise a clean error; `utc_iso` |
| 3.1 | must | EXIF orientation; Pillow formats and bomb limit; `model_image` keeps alpha; `grey` on 2-D/RGBA (PIP-22, OUT-05) | B3a | `exif_transpose`; raster formats only; Pillow's limit set from settings; opaque RGB to models; `grey` handles both. *claude*: applying EXIF changes no parity test (the examples carry none) |
| 3.2 | must | YuNet path breaks on a normal install (PIP-04) | B3a | Package the model as package data, loaded by `importlib.resources`; read the active settings |
| 3.3 | should | ONNX checksum skipped when unset; CPU threads; BiRefNet output choice (PIP-25, RUN-15) | B3b | `doctor`/load refuses a model with no checksum unless it's a stand-in; thread cap setting; take the last output and squeeze; *claude*: the right output is confirmed on the real file in F-27 |
| 3.4 | should | NaN drift passes; empty inset box crashes; refused copy still marked unrefused (PIP-13) | B3b | `not isfinite or >`; empty box → infinite drift; `enhanced` cleared when not used |
| 3.5 | nit | Duplicate helpers in `same_photo.py`; upscale of an already crisp region | B3a | Use F-39's helpers; the upscale question is **put off** to F-27's benchmark (a measured choice, not a guess) |
| 4.1 | must | The edit/cloud prompt still asks for a pure green background (PIP-25, D-79) | B4b | New prompt version without the green background (keeps the natural one), and the requirement's wording updated |
| 4.2 | must | ComfyUI never checks the time budget; CPU steps billed to the GPU card (RUN-15) | B4b | `check_time` before ComfyUI and GPU model calls; CPU steps booked `backend='cpu'` and left out of the budget |
| 4.3 | must | Timeouts and retries can overspend; costs from try 1 dropped; bad costs; night cap per run (RUN-04, RUN-15) | B4a | Longer model timeouts; no retry on 4xx; time booked in `finally`; budget re-checked before a retry and no blind retry of a timed-out image call; totals across tries; finite non-negative costs; night = the run's night window, `>=` |
| 4.4 | must | Cloud draft check crashes on the same-family switch; targets break on a normal install (PIP-09) | B4c (+B1c for the config check) | The switch sends the local alternate with `route=local`; package the targets |
| 4.5 | must | Strict schemas carry bounds Anthropic refuses (PIP-24, AC-07) | B4a | Strip unsupported keywords from the wire copy; validate the full schema locally |
| 4.6 | should | A remake after the edit fallback reruns it; NaN drift; cache key too broad (PIP-10, RUN-03) | B4b | `previous_route`; finite check; key only the route's own models |
| 4.7 | should | Pre-check box geometry, caption names, score vs pass, compare's family (PIP-02, PIP-09) | B4c | All four (with F-62's budget on compare) |
| 4.8 | should | Same-photo cache key lacks model and route (RUN-03) | B4c | Key on the active route and model |
| 4.9 | should | ComfyUI not interrupted on timeout; fixed upload name; partial history (PIP-25) | B4b | `/interrupt` and queue delete; hashed name; keep polling until complete |
| F-62 | — | Queued: `run_id` on same-photo and note-kind requests; trial budget on compare; F-04's flaky test | B4c, B1b | As queued (the flaky test's real fix is 1.6) |

## Batches

| Batch | Phase | Findings | Owns |
|---|---|---|---|
| B1a | 1 | 1.1, 1.2 | `src/portraits/files.py` |
| B1b | 1 | 1.3, 1.6, 1.9 (backup) | `src/portraits/db/` |
| B1c | 1 | 1.4, 1.5, 4.4's config check | `src/portraits/config.py` |
| B1d | 1 | 1.7, 1.8, 1.9 (CLI, contract path) | `tests/conftest.py`, `tests/acceptance/test_f53_no_secrets.py` (by ruling), `src/portraits/cli/__main__.py`, `src/portraits/delivery/contract.py` |
| B2a | 2 | 2.1, 2.2 (host), 2.9 (CAPTCHA) | `src/portraits/net/client.py`, the host list in `config.py` (after B1c) and `sources/registered/commons.py` |
| B2b | 2 | 2.3, 2.4 | `sources/licences.py`, `sources/credits.py`, `sources/loc.py` (advisories only) |
| B2c | 2 | 2.2 (Commons), 2.8 | `sources/commons.py`, `sources/wikidata.py` |
| B2d | 2 | 2.5 | `sources/loc.py`, `sources/wellcome.py`, `sources/loc_names.py` |
| B2e | 2 | 2.6, 2.7, 2.9 (survey) | `teachers/sync.py`, `teachers/enrich.py`, `sources/rights_log.py`, `pipeline/survey.py` |
| B3a | 3 | 3.1, 3.2, 3.5 | `imaging/io.py`, `imaging/yunet.py`, `imaging/face.py`, `imaging/same_photo.py`, `pyproject.toml` (package data) |
| B3b | 3 | 3.3, 3.4 | `restore/upscale.py`, `restore/matte.py`, `restore/chain.py`, `imaging/align.py`, `imaging/recipe.py` |
| B4a | 4 | 4.3, 4.5 | `models/client.py`, `models/ledger.py`, `net/client.py` (timeouts, after B2a) |
| B4b | 4 | 4.1, 4.2, 4.6, 4.9 | `restore/route.py`, `restore/edit_fallback.py`, `models/prompts/`, `restore/workflows/` |
| B4c | 4 | 4.4, 4.7, 4.8, F-62 | `models/draft_check.py`, `models/precheck.py`, `models/same_photo_check.py`, `models/note_kind.py`, `pyproject.toml` (targets) |

Batches that share a file are built one after the other (B2b then B2d on `loc.py`; B1c then B2a on `config.py`; B2a then B4a on `net/client.py`; B3a then B4c on `pyproject.toml`).

## How it went

All 14 batches are merged (2026-12-10), each built like a card: a test author's locked regression tests first (each failing for its finding's reason), a builder, a fresh reviewer, and a second look at any fix commits; then the full suite in a clean venv before the merge.

| Batch | Into | Review | Merge |
|---|---|---|---|
| B1a | phase/1 | signed off | c2ff5c2 |
| B1c | phase/1 | signed off | 667b32b |
| B1b | phase/1 | signed off (one ruling: retry the WAL switch) | 36fe93c |
| B1d | phase/1 | two should-fix (the offline guard read the wrong argument for asyncio's lookups; the scrub missed a secrets file set in local settings), fixed, second look signed off | af92f18 |
| B2e | phase/2 | signed off | d199883 |
| B2c | phase/2 | signed off | 89409d0 |
| B2b | phase/2 | two must-fix (more licence false-accepts: a bare "PD" negated, Unicode dashes, claims after LoC's "no known restrictions"), fixed; second look found the LoC tail needed an allowlist, fixed, signed off | 099aa5b |
| B2a | phase/2 | signed off (spaces in URLs checked: no bypass) | 8983aee |
| B2d | phase/2 | one should-fix (a sized IIIF entry lost to thumbnails), fixed, signed off | 6e9cf65 |
| B3b | phase/3 | signed off | 454c8b7 |
| B3a | phase/3 | signed off (packaged files byte-identical; wheel checked) | f4eaccb |
| B4b | phase/4 | signed off; one-line follow-up after B3B's merge (`route.py` reads `ChainResult.copy`) | aa26655 |
| B4c | phase/4 | signed off (the `pyproject.toml` package-data conflict with B3a resolved to B3a's line) | 3684eb1 |
| B4a | phase/4 | two should-fix (an ambiguous network error booked at $0 and retried; a run with no start counted alone), fixed, signed off | f78bfe9 |

Phase 1 was merged forward into phases 2 and 3, and phases 2 and 3 into phase 4. **Final full suites:** phase/1 346 passed; phase/2 969 passed; phase/3 731 passed; phase/4, holding everything, **1,681 passed** (1 deselected: the live mark).

**What it taught:**
- **Reviews keep paying for themselves.** Four of the fourteen batches had real problems after their builder said done, two of them in licence and spend code, where a false accept costs most. A second reviewer on licence parsing found what the first and the builder missed: a word list can't close an "anything else is refused" rule; an allowlist can.
- **The flaky F-04 test was a real race,** as Neon said, and deeper than its accepted fix: SQLite fails the switch to WAL at once, without its busy handler. The test author measured it before the builder started.
- **Batches that share a file must go one after another,** and so must batches whose changes meet in a test: B3B's `ChainResult` change broke one of F-19's tests only once both were on phase 4. The full suite before each merge caught it, as it did the old F-04 race on B4B's first try.
- **Memory:** two cores and 7 GB hold about six agents running targeted tests, plus one full suite. Builders and reviewers ran only their own and related tests; the full suite ran once per merge.

**Left for later** (nits from the reviews; none blocks the merge):
- Phase 5's run creator must set `started` when it inserts a run (the night window falls back to now otherwise, and `route.py`'s `check_time` doesn't pass `now`).
- `enrich_teacher` has no refused-id guard of its own (its only caller skips refused teachers); F-45 must decide what a re-issue does for a teacher whose list id was refused after a first package.
- `restore.cpu_threads` accepts a float or bool and truncates it; `run_yunet` with no path falls back to module settings.
- An empty userinfo (`https://@host/`) passes the allowlist (harmless); a malformed `Location` header raises `httpx.InvalidURL`, which sync and survey don't catch.
- The enhance cache key still drops local outcomes when cloud settings change (errs safe); the CLI's scrub reuses `config`'s private helpers.
- A Commons PD template not on the safe list (for example `PD-old-70-expired`) is refused; "For more information, see …" after LoC's phrase is refused (both refuse too much, never too little).
