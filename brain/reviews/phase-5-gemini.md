# Gemini Neon Audit: Phase 5 (`phase/5-pipeline`, PR #6)

- **Branch reviewed:** `phase/5-pipeline` (`d01b82575932674e39eabf6f4c3afa51a8c48288`) against `main` (`eacb64dd8ae504b4a849236f2be1e9bd3757f0eb`)
- **Pull request:** `#6` (`F-11`, `F-24`, `F-23`, `F-25`, `F-58`, `F-05`, `F-28`, `F-48`, `F-45`, `F-59`, `F-22`, `F-26`)
- **Date:** 2026-12-12
- **Review packet:** `brain/reviews/phase-5.md` (`phase-5-notes.md`, `phase-5-json-samples.md`, `brain/rulings.md` Phase 5, `brain/spec/requirements.md`, `brain/contracts/`)
- **Already known / not re-reported:** All five items under "Left for later" in `brain/reviews/phase-5-notes.md` (F-23 unsupported-format retry & global settings read in `choose`, F-05 restart state & bad answer file, F-22 rights-log newline count, F-59 `not_shipped` pending `library-ship`, F-28 TRI-08 target measures) and the Phase 6 workstation items in `brain/reviews/phase-5.md`.

---

## Verdict

**Changes required before Phase 6 (workstation live run).**

| Severity | Count | Findings |
|---|---:|---|
| **Must-fix** | 9 | `5.1` – `5.9` |
| **Should-fix** | 8 | `5.10` – `5.17` |
| **Nit** | 3 | `5.18` – `5.20` |

### Headlines by review area

1. **CLI wiring / Phase 6 readiness:** **Blocker (`5.1`)** — no real `ctx_factory` was ever built; `portraits <command>` still defaults to `not_built_ctx` and fails immediately on every command outside tests. Wheel installs also break `portraits trial` because `trial_set.py` resolves `design/portraits/` relative to the source tree (`5.9`).
2. **Stopping & worker-card turns (`RUN-04`, `RUN-15`):** Three blockers (`5.5`, `5.6`, `5.7`) — `ModelAnswerInvalid` marks a teacher `done` (suppressed for 30 days), `gather_photographs()` omits `run_id` on `same_photo` (crashing cloud calls and escaping the local worker-card time budget), and turn-taking never yields to higher jobs mid-run, holds `busy.d/portraits` during `call-on` pauses and non-GPU nightly steps, omits `"enlarge"`, and leaves `trial`/`side_by_side` without `run_lock`, SIGTERM, `call-on`, or worker-card time budget.
3. **Delivery (`OUT-15`, package contract):** One major blocker (`5.2`) — every enriched teacher (`dates_from = "resolved_by_tool"`, ~110 of 182 teachers) and refused-QID teacher (`ids_from = "refused"`) violates `portraits-package.schema.json` and freezes `deliver_cursor`. Plus EXIF-rotated originals (`5.4`), accepted `webp`/`gif`/`jp2` originals (`5.8`), Commons records with `title = None` (`5.13`), and a crash window before `_done()` (`5.11`). Atomic sealing itself is solid.
4. **Library decisions & requests (`IN-06`, `IN-07`, `OUT-16`):** Outbox idempotency, cursor commits, and secret hygiene are solid; three real defects remain in request handling (`5.11`, `5.17`), `approve` package matching (`5.16`), and nightly report / request-job accounting (`5.10`).
5. **Failure policy (`PIP-11`..`PIP-17`):** Core set-aside vs. retry separation is clean in `teacher.py` and `offers.py`, except `try_link` blocks set-aside photos contrary to `PIP-12` and skips checking a cached failed pre-check (`5.11`), and `_another_original` skips `join_set_aside_matches()` (`5.17`).
6. **Nothing goes live by itself (`D-76`):** Checked and clean — nothing approves, ships, or touches `Outgoing/` during trials.
7. **`status` & `doctor` (`RUN-12`, `RUN-14`):** `status` is completely blind to `runs.kind = 'nightly'` (`5.3`) and misreports three `waiting` lists (`5.14`); `doctor` misses `draft_check.alternate` and fails `--network` on HTTP 410 stale cursor (`5.15`). When wiring the real `ctx_factory` (`5.1`), both commands must stay strictly read-only and non-creating.
8. **Weight:** Disciplined overall — no HTTP server, no background threads, no heavy dependencies. The only weight concern is four duplicated preview decoders (`5.12`, `5.19`) and three duplicated secret scrubbers (`5.19`).

---

## Must-fix Findings

### 5.1 — No production `ctx_factory` exists; every CLI command immediately exits with `not_built` outside tests

- **Severity:** `must-fix`
- **Area / Requirements:** CLI / install readiness (`RUN-05`, `RUN-12`, `RUN-13`, `RUN-14`, `F-27`)
- **Files & Lines:**
  - `pyproject.toml:27-28` (`portraits = "portraits.cli.__main__:main"`)
  - `src/portraits/__main__.py:5-8` (`sys.exit(main())`)
  - `src/portraits/cli/__main__.py:144-146`, `209-214` (`ctx_factory: CtxFactory = not_built_ctx`)
  - `src/portraits/context.py:181-200` (only `make_test_ctx()` exists; no live context builder anywhere in `src/`)
  - `src/portraits/cli/commands/{sync,survey,run,trial,deliver,poll,status,doctor}.py` (every command calls `ctx_factory()`)
- **Concrete failing case:**
  Install the package on the workstation (or run `portraits status --json` / `portraits doctor --network --json` / `portraits sync --json` as Phase 6's `F-27` and `nexus-ai` do). Every single command calls `main()` with no `ctx_factory` argument, which invokes `not_built_ctx()` and immediately returns exit code `1` with:
  ```json
  {"ok": false, "command": "status", "error": {"code": "not_built", "message": "the context: not built yet"}}
  ```
  All 2,377 tests — including `test_f22_doctor.py`, `test_f59_commands.py`, and the Phase 5 gate `test_f26_end_to_end.py` — passed an explicit `ctx_factory=lambda: ctx` in-process, so the default entrypoint was never exercised.
- **Suggested fix:**
  1. Add a real context builder (e.g., `open_ctx(*, read_only: bool = False, require_db: bool = True) -> Ctx` in `src/portraits/context.py`) that wires `load_settings()`, `read_env()` (using `PORTRAITS_ENV_FILE` / `paths.env_file`), `paths(settings, os.environ)`, `SystemClock()`, `logging.getLogger("portraits")`, `make_http_client(settings, env)`, `make_model_client(...)`, `ArchiveStore(p.archive_root)`, and the SQLite connection, and close the DB / HTTP client cleanly when a command exits.
  2. **Preserve the read-only guarantee for `doctor` and `status` (`RUN-12`, `RUN-14`):** `open_db()` (`db/store.py:38-45`) creates a missing DB file and switches it to WAL, and `migrate()` writes schema rows. For `status` and `doctor`, open SQLite strictly read-only (`sqlite3.connect(f"file:{p.db}?mode=ro", uri=True)`), apply **no** migrations, create **no** directories, and — for `doctor` specifically — tolerate a missing DB file or malformed/unreadable secrets file so `run_doctor()` can report `database` / `secrets_file` as failed checks rather than crashing before checks run (keeping `ConfigError` on bad settings handled by `cli/commands/doctor.py:23-25`). Note that `make_http_client` also defaults `cache_dir` to `<work>/http-cache`, so ensure it does not create directories on construction when `doctor` runs without `--network` or `status` runs.
  3. Set `main()`'s default `ctx_factory` to the real builder (passing command metadata or letting `doctor`/`status` request the read-only factory), and add an acceptance test that executes `main(["status", "--json"])` and `main(["doctor", "--json"])` **without** passing a custom `ctx_factory` (configured solely via `PORTRAITS_*` environment variables).

---

### 5.2 — Enriched teachers (`dates_from = "resolved_by_tool"`) and refused-QID teachers (`ids_from = "refused"`) violate the package contract and freeze `deliver_cursor`

- **Severity:** `must-fix`
- **Area / Requirements:** Delivery (`OUT-15`, `IN-13`, `SRC-06a`, `portraits-package.schema.json`)
- **Files & Lines:**
  - `src/portraits/delivery/package.py:165-175`, `227-230`, `109-116`
  - `src/portraits/teachers/enrich.py:26`, `212-220` (`TOOL = "resolved_by_tool"` written to `teachers.dates_from`)
  - `src/portraits/teachers/sync.py:18`, `262-263` (`REFUSED = "refused"` written to `teachers.ids_from`)
  - `brain/contracts/portraits-package.schema.json:83-84`
- **Concrete failing case:**
  The package contract defines:
  - `teacher.ids_from`: `enum: ["list", "resolved_by_tool", "none"]`
  - `teacher.dates_from`: `enum: ["list", "wikidata_and_loc", "none"]`

  When `IN-13` enrichment resolves birth/death years for any of the ~110 teachers who lack dates in `authors.csv`, `teachers/enrich.py:215` writes `teachers.dates_from = "resolved_by_tool"`. When `portraits deliver` (or the nightly `deliver_step`) builds a package for that teacher's portrait, `delivery/package.py:169-172` copies `row["dates_from"]` verbatim into `manifest["teacher"]`. `check_against_contract("manifest", manifest)` (`package.py:227`) rejects the manifest with:
  `teacher/dates_from: 'resolved_by_tool' is not one of ['list', 'wikidata_and_loc', 'none']`.
  `make_packages()` (`package.py:109-116`) catches `DeliveryRefused`, sets `held = True`, and stops advancing `deliver_cursor` on every subsequent run until manually repaired. The exact same failure occurs if a teacher with an already-published portrait later has a bad list Q-id rejected by `SRC-06a` (`teachers.ids_from = "refused"`), because `"refused"` is also outside `ids_from`'s contract enum.
- **Suggested fix:**
  In `delivery/package.py:_teacher()`, map database provenance values to the contract's vocabulary before building `manifest["teacher"]`:
  - `dates_from`: map `"resolved_by_tool"` → `"wikidata_and_loc"` (and `None`/empty → `"none"`). (Or align `enrich.py` to write `"wikidata_and_loc"` directly — note `sync.py:284` already treats any value outside `(None, "list", "none")` as tool-enriched — while still normalizing defensively in `_teacher()`.)
  - `ids_from`: map `"refused"` → `"none"` (since `wikidata_qid` is `NULL` when refused).
  Add a delivery test covering an enriched teacher (`dates_from = "resolved_by_tool"`) and a teacher whose list Q-id was refused (`ids_from = "refused"`).

---

### 5.3 — `portraits status` is completely blind to nightly runs (`runs.kind = 'nightly'`)

- **Severity:** `must-fix`
- **Area / Requirements:** `status` & nexus-ai interface (`RUN-14`, `OUT-06`, `IN-02`)
- **Files & Lines:**
  - `src/portraits/pipeline/nightly.py:156` (`RunSession(ctx, opts, kind="nightly")`)
  - `src/portraits/control.py:101-102` (`_running`: `WHERE kind = 'run' AND ended IS NULL`)
  - `src/portraits/control.py:117-119` (`_last_run`: `WHERE kind = 'run' AND ended IS NOT NULL`)
- **Concrete failing case:**
  In normal workstation operation, `portraits-nightly.timer` invokes `portraits run --nightly`, which inserts a row in `runs` with `kind = 'nightly'`.
  1. While the nightly is actively running, `portraits status --json` sees the run lock held, queries `WHERE kind = 'run' AND ended IS NULL`, finds no row, and reports `running.run_id = null` and `running.since = null`.
  2. After the nightly finishes, `portraits status --json` queries `WHERE kind = 'run' AND ended IS NOT NULL`, ignores every nightly run, and returns `last_run = null` (or an old manual run) and `waiting.row_problems = []` — hiding all `authors.csv` row problems reported by the nightly sync!
  (This slipped past `F-26` only because `test_f26_end_to_end.py` ran a manual `portraits run --teachers ...` with `kind = 'run'` before checking `status`.)
- **Suggested fix:**
  Change both queries in `src/portraits/control.py:101` and `118` from `WHERE kind = 'run'` to `WHERE kind IN ('run', 'nightly')`, and add a test in `test_f22_status.py` / `test_f59_commands.py` asserting that a finished nightly run populates `last_run` and `waiting.row_problems`, and an in-progress nightly populates `running.run_id` and `running.since`.

---

### 5.4 — Any 90°/270° EXIF-rotated original crashes `publish_portrait()` with `ValueError` after passing all checks

- **Severity:** `must-fix`
- **Area / Requirements:** Pipeline / imaging safety (`PIP-22`, `OUT-03`, `OUT-11`)
- **Files & Lines:**
  - `src/portraits/pipeline/teacher.py:492` (`decode_image(data, ...)` applies `ImageOps.exif_transpose()`)
  - `src/portraits/pipeline/portrait.py:131-143` (`_check_draft` opens `draft.original` via raw `Image.open()`, checking `np.shape(draft.mask) != (height, width)`)
  - `src/portraits/pipeline/portrait.py:190-192` (`_size` opens raw `Image.open()` without EXIF transpose or format/megapixel guard)
- **Concrete failing case:**
  Download a real JPEG or TIFF portrait with EXIF Orientation `6` (90° CW) or `8` (270° CW) and raw pixel dimensions `1200 x 1600` (upright `1600 x 1200`).
  1. `teacher.py:492` decodes it with `imaging.io.decode_image()`, which transposes it upright to `(1200, 1600, 3)` (`H=1200, W=1600`).
  2. Enhance, matte, render, and draft check all succeed, producing `copy.mask` with upright shape `(1200, 1600)`.
  3. `publish_portrait()` calls `_check_draft()` (`portrait.py:131-143`), which opens the original bytes with raw `Image.open()` (no `exif_transpose`), reads `width, height = (1200, 1600)` (swapped), and raises:
     `ValueError: the mask must be the original's size (1600, 1200): (1200, 1600)`.
  4. The unhandled `ValueError` fails the entire teacher job after spending model calls, leaves nothing published, and repeats on every run.
  5. Additionally, `portrait.py:131` and `191` call `Image.open()` without `formats=FORMATS` or a pixel-count limit, bypassing `PIP-22`'s decoder hardening on the original bytes.
- **Suggested fix:**
  In `portrait.py`, read the original's format and **upright** dimensions using `Image.open(io.BytesIO(data), formats=...)` plus EXIF orientation handling (applying `ImageOps.exif_transpose` or swapping `(width, height)` for EXIF orientation tags 5–8) with `max_decode_megapixels` enforced, so `_check_draft()` and `_size()` match `decode_image()`'s upright coordinate space. Keep the original's untouched raw bytes on disk (`OUT-11`), and document/verify that `mask.png` and `original.<ext>` dimensions align with upright display. Add a unit test publishing an EXIF-orientation-6 JPEG.

---

### 5.5 — `ModelAnswerInvalid` during a teacher job marks the teacher `done` (suppressed for 30 days) instead of retrying next run

- **Severity:** `must-fix`
- **Area / Requirements:** Stopping & queue integrity (`PIP-24`, `RUN-02`, `RUN-03`)
- **Files & Lines:**
  - `src/portraits/pipeline/run.py:307-317` (`_RunModels._call` catches `CapReached`, `TimeBudgetReached`, `ModelUnavailable`, but **not** `ModelAnswerInvalid`)
  - `src/portraits/pipeline/teacher.py:83-88`, `610-614` (`process_teacher` catches `ModelAnswerInvalid` and returns `TeacherRunResult(stopped_by="model_answer_invalid")`)
  - `src/portraits/pipeline/run.py:532-556` (`_after_job` checks `"model_unavailable"`, `"cap_reached"`, `"time_budget_reached"`, ignoring `"model_answer_invalid"`; `_run_job` then executes the `else:` branch!)
- **Concrete failing case:**
  On a teacher's first run, the local model (or cloud model) returns two malformed JSON responses on a `precheck` or `draft_check` call (`ModelAnswerInvalid`).
  1. `_RunModels._call` (`run.py:307-317`) does not catch `ModelAnswerInvalid`, so `self._job_halted` stays `False` and `self._job_skip` stays `None`.
  2. `process_teacher` (`teacher.py:610-614`) catches `ModelAnswerInvalid` and cleanly stops work on the teacher, returning `TeacherRunResult(stopped_by="model_answer_invalid")`.
  3. `RunSession._after_job` (`run.py:543-556`) does not have a branch for `said == "model_answer_invalid"` and returns without setting `_job_skip` or `_job_halted`.
  4. `_run_job` (`run.py:532-536`) enters the success `else:` branch: stamps `heartbeat_at = now` (which `teachers_due()` treats as `searched`), marks the job **`done`**, and appends the teacher to `report.teachers_done` — with zero entry in `report.skipped` or `report.errors`.
  5. The teacher is skipped for the entire `schedule.search_interval_days` (30 days) with no portrait and no alert.
- **Suggested fix:**
  In `run.py:_RunModels._call`, catch `ModelAnswerInvalid` and call `session.skip(f"model_answer_invalid: {e}")` (mirroring `ModelUnavailable`), **and** handle `said == "model_answer_invalid"` in `_after_job()` (`self.skip(detail)`). Also ensure `except ModelAnswerInvalid` in `_run_job()` (`run.py:518`) skips cleanly when raised out of a `request` job (putting it in `skipped`, not an unhandled traceback error). Add a test in `test_f25_stops.py` asserting that `ModelAnswerInvalid` leaves the teacher out of `teachers_done`, records it in `skipped`, and keeps the teacher due on the next run.

---

### 5.6 — `gather_photographs()` omits `run_id` and `teacher_id` on `same_photo`, crashing cloud runs and bypassing the local worker-card time budget

- **Severity:** `must-fix`
- **Area / Requirements:** Stopping, budgets & worker-card time (`RUN-04`, `RUN-15`, `PIP-20`)
- **Files & Lines:**
  - `src/portraits/sources/candidates.py:217-225`, `277` (`group_by_photograph(copies, unclear_resolver(ctx))`)
  - `src/portraits/pipeline/teacher.py:533` (`gather_photographs(ctx, self.teacher)`)
  - `src/portraits/pipeline/requests.py:322` (`gather_photographs(ctx, _teacher(ctx.db, tid))`)
  - `src/portraits/models/client.py:183` (cloud requires `run_id` on regular budget), `505` (local skips `check_time()` when `run_id is None`)
- **Concrete failing case:**
  A teacher has two previews whose visual hash falls in the `unclear` band, triggering `same_photo` via `unclear_resolver(ctx)` (`candidates.py:277`):
  - **With `models.steps.same_photo.route = "cloud"`:** `ModelClient.call_json()` (`models/client.py:183`) raises `ModelRequestRefused("a regular cloud call needs its run_id")`. Because `ModelRequestRefused` is not in `teacher.py:_STOPS`, the teacher job (or `another_original` request job) crashes as an unhandled error.
  - **With `models.steps.same_photo.route = "local"`:** `run_id=None` causes `ModelClient` (`models/client.py:505`) to skip `check_time()`, so `same_photo` calls continue past `worker_card.max_minutes_per_night`, and every `worker_time` row is recorded with `run_id = NULL` and `teacher_id = NULL`, omitting those seconds from the run report's `worker_seconds` (`run.py:579`).
- **Suggested fix:**
  Add `*, run_id: int | None = None` to `gather_photographs(ctx, teacher, *, run_id=None)` in `src/portraits/sources/candidates.py`, pass `unclear_resolver(ctx, run_id=run_id, teacher_id=teacher_id)` on line 277, and thread `run_id=self.run_id` from `teacher.py:533` and `run_id=run_id` from `requests.py:322`.

---

### 5.7 — Worker-card turn-taking (`RUN-15`) never yields mid-run, holds `busy.d/portraits` during `call-on` pauses and non-GPU nightly steps, omits `"enlarge"`, and `trial`/`side_by_side` skip `run_lock`, SIGTERM, `call-on`, and time budget

- **Severity:** `must-fix`
- **Area / Requirements:** Stopping & workstation sharing (`RUN-15`, `TRI-07`, `brain/handoffs/workstation.md:81-94`)
- **Files & Lines:**
  - `src/portraits/pipeline/turns.py:13` (`HIGHER = ("sermon", "music", "library")` — omits `"enlarge"`)
  - `src/portraits/pipeline/run.py:426-443` (`checkpoint()` sleeps on `call-on` without releasing `busy.d/portraits` and never re-checks `holder(ctx)`)
  - `src/portraits/pipeline/nightly.py:159-163` (`worker_card_turn` wraps all 7 steps including `sync`, `poll`, `queue`, `deliver`, `backup`, `rights_log`)
  - `src/portraits/pipeline/trial.py:139`, `539` & `src/portraits/pipeline/side_by_side.py:285` (no `run_lock`, no SIGTERM handler, no `call-on` / `need_card` hook, and `trial.py:139` forces `run_id=None`)
  - `src/portraits/cli/schemas/app-calls.json:96-102` (advertises `trial-stop`: *"stop the trial cleanly"*)
- **Concrete failing cases:**
  1. **Higher-priority job arrives mid-run:** `portraits run --nightly` starts at 02:00 and writes `busy.d/portraits`. At 02:15 a `sermon`, `music`, `library`, or `enlarge` job starts (`workstation.md:83` explicitly lists `enlarge` as higher priority than `portraits`). `checkpoint()` never checks `holder(ctx)` between jobs or portraits, and `HIGHER` omits `"enlarge"`, so Portraits keeps occupying the GPU for the entire remaining night.
  2. **`call-on` pause keeps GPU marker held:** While a voice call is active (`busy.d/call-on`), `checkpoint()` (`run.py:434-440`) sleeps in a loop **while still holding `busy.d/portraits`**, blocking other workstation checks that inspect `busy.d/`.
  3. **Nightly holds GPU marker during non-GPU work and skips backups on `NoTurn`:** Wrapping all 7 steps in `worker_card_turn()` (`nightly.py:159-161`) holds `busy.d/portraits` throughout network-only `sync`/`poll` and disk-only `deliver`/`backup`/`rights_log`. Worse, if a higher job occupies the card for `max_wait_minutes`, `NoTurn` skips `sync`, `poll`, `deliver`, `backup`, and `rights_log` completely even though none of them uses the worker card.
  4. **`portraits trial` / `--side-by-side` races with `portraits run`, ignores `trial-stop` (SIGTERM) & `call-on`, and escapes the worker-card time budget:** Because `trial.py:539` and `side_by_side.py:285` never acquire `run_lock(ctx)`, an owner tap on `trial` while `portraits run` is active runs both simultaneously on the GPU and overwrites/deletes each other's `busy.d/portraits` marker on exit. Because neither installs a SIGTERM handler (`app-calls.json:96-102` sends SIGTERM via `portraits-trial.service` stop), stopping a trial kills Python abruptly without running `finally:` (leaving `busy.d/portraits`, `trial_runs.ended = NULL`, and no partial `result.json`/`board.json`). And `Budgeted._named()` (`trial.py:139`) sets `run_id=None`, which causes `ModelClient` (`models/client.py:505`) to skip `check_time()` so a local trial never stops at `worker_card.max_minutes_per_night` (contrary to `F-52` in `features.md:1422`: *"over more than one night if the worker card's time runs out"*).
- **Suggested fix:**
  1. Add `"enlarge"` to `HIGHER` in `turns.py:13` (verify whether any locked test in `test_f25_turns.py` asserts exact contents of `HIGHER`; if so, record a ruling).
  2. In `nightly.py:159-161`, wrap only `run_step` (the GPU/model work) in `worker_card_turn`, leaving `sync`, `poll`, `queue`, `deliver`, `backup`, and `rights_log` outside it so they neither hold the GPU marker nor get skipped on `NoTurn`.
  3. In `run.py:checkpoint()`, when `should_pause(ctx)` or `holder(ctx)` is non-None, temporarily remove `busy.d/portraits`, wait via `wait_for_turn(ctx, stopping=self.stopping)` (which also re-checks `call-on` and higher holders, or raises `NoTurn` past `max_wait_minutes`), and re-write `busy.d/portraits` before resuming.
  4. In `trial.py` and `side_by_side.py`, acquire `run_lock(ctx)` (returning exit code `75` on `RunBusy`, as `app-calls.json` documents), install the same SIGTERM handler + `checkpoint` + `need_card` hook as `RunSession`, and enforce `worker_card.max_minutes_per_night` (e.g., pass a real `runs` row `run_id` or call `check_time(..., run_id=None)` between items/calls) so `trial` stops cleanly on SIGTERM, `call-on`, or worker-card budget and writes a partial `result.json` + `board.json` with `stopped_by` set.

---

### 5.8 — Accepted `WEBP`, `GIF`, and `JPEG2000` (`jp2`) originals fail download or publishing

- **Severity:** `must-fix`
- **Area / Requirements:** Sources & imaging formats (`SRC-05`, `PIP-22`, `OUT-11`, `portraits-package.schema.json:197`)
- **Files & Lines:**
  - `src/portraits/sources/candidates.py:311-319` (`_extension()` accepts only JPEG, PNG, TIFF)
  - `src/portraits/pipeline/portrait.py:38-41` (`ORIGINAL_FORMATS` accepts JPEG, PNG, TIFF, GIF, WEBP — omits `JPEG2000`)
  - `src/portraits/sources/commons.py:25` (`ALLOWED_MIMES` includes `image/webp`, `image/gif`)
  - `src/portraits/sources/loc.py:21` (`ALLOWED_MIMES` includes `image/gif`, `image/jp2`)
  - `brain/contracts/portraits-package.schema.json:197` (`format` enum: `["jpeg", "png", "tiff", "webp", "gif"]` — omits `jp2`)
- **Concrete failing case:**
  *(Distinct from the known F-23 nit about setting aside truly unsupported formats — here the formats are explicitly accepted by the source adapters and `imaging/io.py`.)*
  1. Commons returns a public-domain `image/webp` or `image/gif` portrait (`commons.py:25`), or LoC returns an `image/gif` or `image/jp2` master (`loc.py:21`). It passes licence checks, preview download, and pre-check.
  2. `download_original()` calls `candidates.py:_extension(data)` (`candidates.py:311-319`), which only recognizes JPEG, PNG, and TIFF magic bytes and raises `ValueError("the original is not a JPEG, PNG or TIFF file")`.
  3. Even after `_extension()` is extended, any LoC `image/jp2` original fails `portrait.py:132-133` (`ORIGINAL_FORMATS` lacks `"JPEG2000"`) and would fail `portraits-package.schema.json:197`.
- **Suggested fix:**
  1. Extend `candidates.py:_extension()` to recognize `GIF` (`b"GIF87a"` / `b"GIF89a"` → `"gif"`) and `WEBP` (`data[:4] == b"RIFF" and data[8:12] == b"WEBP"` → `"webp"`).
  2. For `image/jp2`: either drop `image/jp2` from `loc.py:ALLOWED_MIMES` (preferring LoC's JPEG/TIFF/PNG service URLs, which keeps the frozen package contract unchanged) **or** add `"JPEG2000": ("jp2", "jp2")` to `portrait.py:ORIGINAL_FORMATS`, recognize JP2 magic bytes (`\x00\x00\x00\x0cjP  \r\n\x87\n`) in `_extension()`, and update the package contract in coordination with the library. The former (dropping `image/jp2` in `loc.py` when a JPEG/TIFF/PNG URL is preferred) requires no contract change.

---

### 5.9 — `trial_set.py` resolves `design/portraits/` relative to the source checkout and crashes on a wheel install

- **Severity:** `must-fix`
- **Area / Requirements:** Packaging & trial (`RUN-01`, `TRI-02`, `TRI-08`)
- **Files & Lines:**
  - `src/portraits/pipeline/trial_set.py:14-15` (`DESIGN_FOLDER = Path(__file__).resolve().parents[3] / "design" / "portraits"`)
  - `pyproject.toml:33-37` (only files under `src/portraits/` are included in the wheel)
- **Concrete failing case:**
  On the workstation (installed into a venv via `pip install .` rather than editable `-e .`), `Path(__file__).resolve().parents[3]` points to `<venv>/lib/python3.13`, so `DESIGN_FOLDER` resolves to `<venv>/lib/python3.13/design/portraits`, which does not exist. Running `portraits trial`, `portraits trial --examples`, or `portraits trial --side-by-side` immediately fails with `FileNotFoundError` when `load_examples()` runs. (This is the same packaging bug class fixed in Round 1 `3.2` and `4.4`.)
- **Suggested fix:**
  Bundle the three example originals and targets as package data under `src/portraits/` (e.g., `src/portraits/pipeline/examples/` or `src/portraits/models/examples/`, updating `pyproject.toml` `package-data` to include `**/*.jpg`/`**/*.jpeg` as needed) and locate them via `importlib.resources.files(...)` (with a fallback or setting override if desired). Add a test confirming `load_examples()` works without relying on a repo checkout layout.

---

## Should-fix Findings

### 5.10 — `RunReport` always reports `packages: []` on nightly runs, omits in-run `requests_refused`, and corrupts request job status on `CapReached`

- **Severity:** `should-fix`
- **Area / Requirements:** Reporting, delivery & queue (`OUT-06`, `RUN-14`, `IN-06`)
- **Files & Lines:**
  - `src/portraits/pipeline/nightly.py:110-115` (`deliver_step()` discards `make_packages()` output from `session.packages`)
  - `src/portraits/pipeline/run.py:456`, `510-536`, `592-593`, `677`
  - `src/portraits/pipeline/requests.py:467-468`
  - Visible in `brain/reviews/phase-5-json-samples.md:397-444` (9 packages made in step `deliver`, yet `report.packages == []`)
- **Concrete failing case:**
  1. **Nightly `packages` always empty:** `nightly.py:114` returns `dataclasses.asdict(make_packages(session.ctx))` without recording the created package names/answers onto `session.packages`. Both `run-<id>.json` and `status.last_run.summary.packages` always show `0` packages on every nightly run.
  2. **In-run refused requests missing:** `session.requests_refused` is only populated in `session.poll()` (`run.py:456`), which only captures immediate `bad_link` refusals. Every request refused during `session.work()` (`crop_note`, `outline_note`, `licence_refused`, `licence_held`, `precheck_failed`, `draft_failed`, `no_candidates`, `cap_reached`) is omitted from `report.requests_refused`.
  3. **`CapReached` on a request job corrupts job state:** When `handle_request()` catches `CapReached` (`requests.py:467-468`) and settles the request as `refused` (`cap_reached`), `_RunModels._call` (`run.py:309-311`) already ran `session.cap_reached(e)`:
     - On `teacher_run`: `_job_skip` is set, so `run.py:529-531` marks the completed request job **`failed`** (causing it to linger in `status.waiting.stuck_jobs`) and appends `{"teacher_id": None, "reason": ...}` to `report.skipped` (rendered as `  None: ...` in `report_text`, `run.py:677`).
     - On `night`/`month`/`first_pass`: `_job_halted` is set, so `run.py:523-524` requeues the already-settled request job while halting the run.
- **Suggested fix:**
  1. In `nightly.py:deliver_step()`, extend `session.packages` with `result.made` (and/or `result.answers`, matching `run.schema.json`).
  2. In `run.py:_after_job()`, when `job.kind == request_job.KIND` and `getattr(result, "status", None) == "refused"`, append `{"item_id": result.request_id, "reason": result.refused_reason}` to `self.requests_refused`.
  3. In `run.py:_run_job()`, when a `request` job returns a settled `RequestOutcome` (`status in ("done", "refused")`), finish the job cleanly (`finish(db, job.id, worker=worker)`) rather than failing or requeuing it (preserving `self.stopped_by` if a run-wide cap halted the rest of the run). When a request job genuinely skips on `ModelUnavailable`, include `request_id` (or the request's `teacher_id`) rather than `teacher_id: None`.

---

### 5.11 — Request-handling bugs: cached failed pre-check bypassed on `try_link`, `try_link` blocks set-aside photos contrary to `PIP-12`, and crash window before `_done()` seals a wrong `-v1` permanently

- **Severity:** `should-fix`
- **Area / Requirements:** Library requests & failure policy (`PIP-02`, `PIP-12`, `PIP-18`, `OUT-15`)
- **Files & Lines:**
  - `src/portraits/pipeline/teacher.py:634-642` (`draft_original` checks `if pre is None:` without checking `pre["passed"]`)
  - `src/portraits/pipeline/requests.py:418-422` (`_try_link` refuses any photograph with `set_aside_reason IS NOT NULL`)
  - `src/portraits/pipeline/requests.py:116-122`, `140-168`, `430-436` & `src/portraits/delivery/package.py:146-155`
- **Concrete failing cases:**
  1. **Failed pre-check bypassed:** A candidate was previously pre-checked and failed (`candidates.precheck` stores `{"passed": false, "reasons": ["two people"], ...}`). Later, a `try_link` points to that same candidate. `teacher.py:637-642` loads `pre` (non-`None`), skips `if pre is None:`, and proceeds directly to download and draft the rejected two-person photo.
  2. **`try_link` refuses set-aside photos contrary to `PIP-12`:** `PIP-12` explicitly states: *"A set-aside photograph is never tried again, except: as a clearly better copy (PIP-17); or through a library `try_link`."* Yet `requests.py:419-422` refuses any `try_link` whose `photograph_id` has a `set_aside_reason` with `no_candidates` (no locked test in `test_f45_requests.py` requires refusing a set-aside photo on `try_link`).
  3. **Crash/deliver race between `publish_portrait()` and `_done()`:** For `try_link` (which sets `replaces` / `replaces_waiting` in `_done()`) and `try_again` (which copies library-corrected `approx_date` / `best_known` in `_done()`), `publish_portrait()` commits `portraits` (`status='waiting'`) and `changes(kind='published')` *before* `_done()` patches those fields. If the process stops or a manual `portraits deliver` runs in between, `package.py` seals `-v1` missing `replaces`/`replaces_waiting` or library corrections and advances `deliver_cursor`. When `_done()` later finishes on restart, `_end()` (`requests.py:116-122`) updates `portraits` and rewrites `record.json` but inserts only `changes(kind='answered')`, never a new `published` change — so `-v2` is never generated.
- **Suggested fix:**
  1. In `teacher.py:638`, check `if pre is not None and not pre.get("passed"): return DraftOutcome(None, "pre-check: " + "; ".join(pre.get("reasons") or ["failed"]))` (or re-run precheck if stale).
  2. Remove the `if aside is not None:` refusal in `requests.py:419-422` so owner-supplied `try_link` honors `PIP-12` (still enforcing licence, pre-check, and draft-check).
  3. Pass carried `approx_date`/`best_known` (and `replaces`/`replaces_waiting`, using a separate `is_remake: bool` flag on `DraftOptions` so `try_link` keeps attempt 1) into `draft_original` **before** `publish_portrait()`, and/or have `package.py:_not_deliverable()` hold any portrait whose `request_id` is not yet in `('done', 'refused')` and have `_end()` emit a `published` change whenever `also()` modifies a portrait row.

---

### 5.12 — Four duplicate unhardened `Image.open` preview decoders regress `PIP-22`, and one corrupt survey file crashes the whole trial / side-by-side

- **Severity:** `should-fix`
- **Area / Requirements:** Imaging safety & trials (`PIP-22`, `TRI-02`, `AC-07`)
- **Files & Lines:**
  - `src/portraits/sources/candidates.py:139-149`
  - `src/portraits/pipeline/offers.py:137-147`
  - `src/portraits/pipeline/requests.py:216-227`
  - `src/portraits/pipeline/trial.py:313-322`, `466-467`, `478`
  - `src/portraits/pipeline/side_by_side.py:200`
- **Concrete failing case:**
  1. All four preview decoders call bare `Image.open(io.BytesIO(data))` instead of `imaging.io.decode_image()`, re-introducing the exact `PIP-22` gaps fixed in Phases 1–4 (Round 1 `3.1`, Round 2 `R2-9`): no `formats=FORMATS` restriction (enabling non-raster Pillow plugins on remote previews), no `max_decode_megapixels` check (decompression bomb risk), no `ImageOps.exif_transpose()` (rotated previews fail `same_photo` / face detection), `I;16 -> L` truncating 16-bit greyscale instead of scaling, and transparent PNGs dropping alpha without white-background compositing.
  2. In `trial.py:466, 478` and `side_by_side.py:200`, `preview_array()` and `original_for()` (`decode_image`) run outside `try/except`, so a single corrupt, unsupported, or oversized survey image aborts the entire 20–30 item trial or side-by-side run without writing `result.json` or `board.json`.
- **Suggested fix:**
  Replace all four preview decoders with one shared helper built on `imaging.io.decode_image()` (with `max_decode_megapixels` from settings, `formats=FORMATS`, EXIF transpose, and safe resize). Wrap `preview_array()` and `original_for()` in `trial.py` and `side_by_side.py` so a single unreadable/oversized item is recorded as a per-item failure and the remaining items proceed.

---

### 5.13 — Real Commons files without an `ObjectName` (`title=None`) fail contract validation on publish

- **Severity:** `should-fix`
- **Area / Requirements:** Sources & delivery contract (`SRC-08`, `SRC-11`, `OUT-04`, `portraits-package.schema.json:173`)
- **Files & Lines:**
  - `src/portraits/sources/commons.py:225` (`title = _text(meta, "ObjectName")` — frequently `None` on real Commons files)
  - `src/portraits/pipeline/portrait.py:212-213`, `397-399` (`_source(cand)` copies `cand["title"]` verbatim before `_check_contract()`)
  - `brain/contracts/portraits-package.schema.json:173` (`"title": { "type": "string", "minLength": 1 }`)
- **Concrete failing case:**
  Many Wikimedia Commons files lack an `ObjectName` field in `extmetadata`. `commons.py:225` sets `title = None` while `credits.py` falls back to `teacher_name`, so the candidate still passes `commons.py` with `verdict="tier1"`. After downloading, enhancing, rendering, and passing the draft check, `publish_portrait()` runs `_check_contract(record)` (`portrait.py:399`), which fails `source.title` (`None is not of type 'string'`), raises `RecordRefused`, wastes all model calls, and sets the candidate aside.
- **Suggested fix:**
  In `sources/commons.py:225`, fall back from `ObjectName` to the cleaned Commons filename (stripping `"File:"` and the extension, replacing `_` with spaces) when `ObjectName` is empty, and in `pipeline/portrait.py:_source()` ensure `title` is never `None`/blank (falling back to `source_id` or refusing before expensive drafting in `teacher.py`).

---

### 5.14 — `status.waiting` hides refused-QID teachers who have dates, never clears resolved failed jobs from `stuck_jobs`, and over-reports `packages_not_made` after a held cursor

- **Severity:** `should-fix`
- **Area / Requirements:** `status` & nexus-ai "Waiting for you" panel (`RUN-14`, `SRC-06a`, `OUT-15`)
- **Files & Lines:**
  - `src/portraits/control.py:189-197` (`_teachers_to_identify`)
  - `src/portraits/control.py:200-208` (`_stuck_jobs`)
  - `src/portraits/control.py:221-228` (`_packages_not_made`)
  - `src/portraits/pipeline/run.py:98-103`, `530`
- **Concrete failing cases:**
  1. **Refused-QID teacher silently invisible:** A teacher in `authors.csv` has both `born` and `died`, plus a wrong Wikidata Q-id that `SRC-06a` refused (`ids_from = 'refused'`, `wikidata_qid = NULL`, `suggestion = NULL`). `run.py:100` rightly refuses to search them (`_eligible` returns `False`), yet `control.py:193-195` omits `ids_from = 'refused'` because `born` and `died` are non-null. The teacher is never searched and never appears in `waiting.teachers_to_identify`.
  2. **Resolved failed jobs stay in `stuck_jobs` forever:** Whenever a teacher is temporarily skipped by `ModelUnavailable` or `teacher_run` cap, `run.py:530` marks that job row `status = 'failed'`. On the next night a fresh job for the same teacher succeeds (`status = 'done'`). Because `control.py:204` selects every historical `WHERE status = 'failed'` row unconditionally, `waiting.stuck_jobs` grows forever with resolved historical skips.
  3. **`packages_not_made` includes already-delivered items:** When one change fails contract validation, `package.py:113` sets `held = True` and keeps processing later changes (making their packages) while holding `deliver_cursor`. `control.py:225-226` returns every `changes` row with `change_id > cursor`, listing portraits and answers whose packages were already successfully written.
- **Suggested fix:**
  1. Add `OR ids_from = 'refused'` to `_teachers_to_identify()` (`control.py:193-195`).
  2. In `_stuck_jobs()`, exclude failed jobs for a teacher or request that has a newer `done` job (or settled request) — i.e., report only unresolved failures where no later job with the same `kind` and target (`teacher_id` / `request_id`) has `status = 'done'`.
  3. In `_packages_not_made()`, filter out `published` changes whose portrait already has a `packages` row matching its current record (or created at/after the change) and `answered` changes whose `item_id` already has an `'answer'` row in `packages`.

---

### 5.15 — `doctor` does not verify `draft_check.alternate` on the local model server, and fails `--network` on HTTP 410 stale cursor

- **Severity:** `should-fix`
- **Area / Requirements:** Install health check (`RUN-12`, `PIP-09`, `OUT-16`)
- **Files & Lines:**
  - `src/portraits/doctor.py:214-226` (`_local_server` checks only `models.local.model`)
  - `src/portraits/doctor.py:311-331` (`_library` sends `after=<stored_cursor>` and fails on HTTP 410)
- **Concrete failing cases:**
  1. **Missing alternate draft-check model goes undetected:** `RUN-12` requires `doctor` to verify the local server *"serves the expected model ids"* (plural). `PIP-09` requires `models.steps.draft_check.alternate` (`gemma-4-31b`) to independently check portraits enhanced via `edit_fallback`. If `vision-model.service` serves `qwen3.8-27b` but is missing `gemma-4-31b`, `portraits doctor` reports all green, and the first edit-fallback portrait fails at runtime.
  2. **Stale outbox cursor fails `doctor --network`:** After a gap longer than the library's outbox retention window, `stored_cursor(ctx.db)` holds an expired cursor. `doctor.py:320-330` sends `?limit=1&after=<old>`, receives HTTP `410` (`cursor_too_old`), and fails `network.library` even though the library and key are healthy (`OUT-16` treats 410 as a normal prompt to re-read without `after`).
- **Suggested fix:**
  1. In `doctor.py:_local_server()`, also require `models.steps.draft_check.alternate` in `ids` whenever `restore.edit_fallback.enabled` is true (and `models.steps.draft_check.route == "local"`, or whenever an alternate local model id is configured).
  2. In `doctor.py:_library()`, on HTTP `410`, retry once without `after` (read-only, without mutating the stored cursor) before failing the check.

---

### 5.16 — `approve` decision never checks that `item["package"]` matches the portrait's ID or an actually-sent version

- **Severity:** `should-fix`
- **Area / Requirements:** Library decisions (`IN-07`, `OUT-16`)
- **Files & Lines:**
  - `src/portraits/delivery/outbox.py:284-292` (`_decision_conflict`)
- **Concrete failing case:**
  The outbox sends an `approve` item with `portrait_id: "alice-01"` and `package: "bob-01-v1"` (wrong portrait) or `package: "alice-01-v99"` (a version never sent, or sent when no package row exists at all). Both pass the outbox JSON schema regex (`^[a-z0-9-]+-v[1-9][0-9]*$`). `_decision_conflict()` splits only on `-v`, extracts `version = 1` or `99`, checks only `newest is not None and newest > version`, and approves `alice-01` instead of recording a `conflict`.
- **Suggested fix:**
  In `outbox.py:287-292`, verify that `item["package"].rsplit("-v", 1)[0] == p["portrait_id"]`, look up `newest` from `packages WHERE kind = 'package' AND portrait_id = ?`, and record a conflict unless `newest is not None and version == newest` (or if approving a package with no recorded delivery is allowed only in unit fixtures, at minimum check the portrait-ID prefix and reject `version > newest`). Note: check whether any locked test in `test_f45_decisions.py` approves a waiting portrait without first inserting a `packages` row before requiring `newest is not None`.

---

### 5.17 — `_another_original` skips `join_set_aside_matches()`, tries only `copies[0]`, and ignores `PIP-16` date spread

- **Severity:** `should-fix`
- **Area / Requirements:** Failure policy & photograph choice (`PIP-12`, `PIP-16`, `PIP-17`)
- **Files & Lines:**
  - `src/portraits/pipeline/requests.py:315-338` (`_another_original`)
- **Concrete failing case:**
  1. **Set-aside photograph comes back from another source:** A teacher's portrait from Commons was turned down (`not_this_teacher`), setting aside its `photograph_id`. Later, the library sends `another_original`. Because `_another_original` (`requests.py:322`) calls `gather_photographs()` without calling `join_set_aside_matches()`, an identical copy of that turned-down photograph found on LoC or Wellcome gets a brand-new `photograph_id` and is drafted and submitted again!
  2. **Second copy never tried:** If `photo.copies[0]` fails download or has heavy damage/fails draft check, `_another_original` (`requests.py:330-338`) only tries `photo.copies[0]` and immediately calls `record_failure()` on the entire photograph without trying `photo.copies[1]`.
  3. **Date spread ignored:** When a teacher already has two live portraits from 1895 and 1898, `_another_original` sorts solely by `(best_known, licence_tier, pixels)` rather than using `choose.py` to prefer a photograph from a different decade (`PIP-16`).
- **Suggested fix:**
  In `_another_original`: call `join_set_aside_matches(ctx, teacher, gathered, since=since, run_id=run_id)` after `gather_photographs()` (just as `teacher.py:534` does), filter out photographs whose `set_aside_reason` is now set, order remaining photographs with `choose.py` (taking existing live portraits' dates into account), and iterate copies within a photograph using the same download/copy fallback rule as `teacher.py`.

---

## Nit Findings

### 5.18 — `Draft.cost_usd` omits cloud `precheck` and `draft_check` spend

- **Severity:** `nit`
- **Area / Requirements:** Reporting / portrait record (`OUT-04`, `RUN-04`)
- **Files & Lines:** `src/portraits/pipeline/teacher.py:335`, `src/portraits/pipeline/portrait.py:385`
- **Concrete failing case:** When enhance runs locally (`$0.00`) while `precheck` or `draft_check` runs in the cloud (`$0.03`), `record.json` and `manifest.json` record `portrait.made_with.cost_usd: 0.0` (only `copy.cost_usd` is stored, although the `spend` ledger and run report totals are accurate).
- **Suggested fix:** Sum the cloud spend from `precheck`, `copy.cost_usd`, and `draft_check` (or query the portrait's `spend` delta for this draft) into `Draft.cost_usd`.

### 5.19 — Duplicated preview decoders and secret scrubbers add avoidable weight and drift risk

- **Severity:** `nit`
- **Area / Requirements:** Weight & maintainability (`IN-11`, `PIP-22`)
- **Files & Lines:**
  - Preview decoders: `src/portraits/sources/candidates.py:139-149`, `src/portraits/pipeline/offers.py:137-147`, `src/portraits/pipeline/requests.py:216-227`, `src/portraits/pipeline/trial.py:313-322`
  - Secret scrubbers: `src/portraits/cli/__main__.py:165-176`, `src/portraits/control.py:265-279`, `src/portraits/doctor.py:344-349`
- **Concrete failing case:** Four copies of the preview decoder drifted away from `imaging/io.py:decode_image()` simultaneously (causing `5.12`), and three copies of secret scrubbing differ slightly in what they scrub (plain strings vs. nested dicts).
- **Suggested fix:** Consolidate into one safe preview helper in `imaging/io.py` and one shared `scrub_secrets()` helper in `config.py`.

### 5.20 — `app-calls.json` description for `run` inaccurately says *"the queue, then packages"*

- **Severity:** `nit`
- **Area / Requirements:** Nexus-ai hand-off accuracy (`RUN-14`)
- **Files & Lines:** `src/portraits/cli/schemas/app-calls.json:67`
- **Concrete failing case:** `app-calls.json` defines the `run` call as `argv: ["run", "--json"]` (not `--nightly`) and describes it as *"make portraits: the queue, then packages"*, which can mislead the workstation UI into expecting `portraits run` to create packages without calling `portraits deliver`.
- **Suggested fix:** Change the description to *"make portraits from the queue (run deliver afterward to make packages); teachers or a count, a spend limit, an end time (UTC HH:MM)"*.

---

## Checked and Sound

- **Atomic delivery & immutability (`delivery/package.py`, `OUT-15`):** Files are written via temp files (`ArchiveStore.put`), SHA-256 verified against the archive before writing, and `manifest.json` is written last via atomic rename. Already-sealed packages are never modified (`_versions` creates `-v2` on any body change), leftover temp files from an interrupted run are cleaned before finishing an unsealed folder, and `check_sealed()` independently re-hashes every sealed package.
- **Outbox idempotency & cursor safety (`delivery/outbox.py`, `IN-08`, `OUT-16`):** Every item is applied inside a single SQLite write transaction with unique `decision_id` / `request_id` checks; duplicates are ignored without re-applying; the cursor advances only after the page's transaction commits; HTTP 410 resets cursor safely; and an unreachable library or missing key degrades cleanly without crashing a run.
- **No self-approval or auto-shipping (`D-76`):** Nothing in `src/portraits/` approves portraits, sets `main`, or ships packages. `trial.py` and `side_by_side.py` write exclusively under `trial/<trial_run_id>/` and `trial_runs` / `trial_items` and never touch `portraits`, `candidates`, `photographs`, `changes`, or `Outgoing/`.
- **Secret hygiene (`IN-11`):** `LIBRARY_PORTRAITS_KEY`, `GITHUB_TOKEN`, and `OPENROUTER_API_KEY` are never written into DB rows, logs, manifests, run reports, `status`, or `doctor` output, and `doctor` + `control` + `cli/__main__` actively mask secret values from error strings.
- **Lock-free `status` check (`control.py:76-95`):** Reading `/proc/locks` with `%02x:%02x:<ino>` avoids the `flock` race with a starting nightly run, and `control.status()` performs zero DB writes and zero network calls.
- **Overall weight:** Appropriately lean — no embedded web server, no background threads, plain SQLite WAL + `flock`, and small, readable modules throughout.
