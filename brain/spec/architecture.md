# Architecture (v3, local on the AI workstation)

**Status (2026-12-09):**
- **Fixed:** it runs locally on the owner's AI workstation, not on a web server (D-75); portraits reach the library as packages the workstation ships, and the library's decisions come back by the tool polling (D-76); the owner's interface is a Portraits section in the nexus-ai app (D-77); Python 3.13+ and SQLite (D-78, D-81); local models first, the cloud only as a fallback (D-79); `library-ship` ships the packages (D-80); one shared `vision-model.service` (D-82).
- **Proposed** (Claude's choice; the owner can veto): everything else on this page.
- **Facts about the workstation** come from the AI-Workstation repo (commit `1dc5817`, 2026-12-09) and library-pipeline's branch `library-ai-handoff`. Anything not confirmed there is marked *to verify*. The workstation's own planning installs the tool, from [../handoffs/workstation.md](../handoffs/workstation.md).
- **Reconciled with features draft 6** (2026-12-09): module, function, table and setting names follow the cards ([../plan/features.md](../plan/features.md)); where this page and a card disagree on a name the card introduces, the card wins.

It replaces v2 (TypeScript on Northflank, Postgres, R2 buckets, a web API and an admin site), which is in git history.

## What it is

One Python package, `portraits`, installed once on the workstation:

- a command, `portraits <command> [--json]`, for everything the owner (through the nexus-ai app) or Claude Code asks of it;
- long runs as systemd units, started by a nightly timer or by the owner's tap in the app;
- one SQLite file for the records and the queue, and plain files on the archive drive for the portraits;
- local models on the workstation for the checks and the enhance step, with OpenRouter as an optional last resort.

It serves no web pages and listens on no port. It only makes outgoing connections, to the hosts on its list (SRC-01). It never uploads: shipping packages to the library is the workstation's job (OUT-15).

## Stack

| Piece | Choice | Why |
|---|---|---|
| Language | **Python**, the workstation's system Python 3 (3.13 or newer; library-pipeline's migration notes record 3.14.4, *to verify*; Q-31), in the tool's own venv | The prototype, library-pipeline, the nexus-ai app and the workstation's image tools are all Python (D-78). Tests run on 3.13 in Claude's cloud workspace |
| Records and queue | **SQLite** through the standard library's `sqlite3`, one file in WAL mode, with numbered plain-SQL migrations | One file, no server. Short commands (`status`, `poll`) can read while a run writes |
| Images | **OpenCV** (`opencv-python-headless`, 5.0 checked in the cloud workspace, with `cv2.FaceDetectorYN` and SIFT), **NumPy**, **Pillow** (decoding, ICC to sRGB, PNG out), **SciPy** (`scipy.ndimage`, where the recipe uses it) | Exactly what the prototype uses, so the recipe moves in unchanged |
| Face box and landmarks | YuNet, `models/face_detection_yunet_2023mar.onnx` (MIT, committed), through `cv2.FaceDetectorYN`, as the prototype | Free, local and the same every time (PIP-04) |
| Restoration and cut-out | **onnxruntime** running a Real-ESRGAN upscaler and BiRefNet from ONNX files named in settings, with their SHA-256s (which files is *to verify*, see the end). CPU by default; a GPU provider is a setting | Local, fixed and repeatable (D-79, PIP-25) |
| HTTP | **httpx**, wrapped in one client (`net/client.py`): host allowlist, redirects followed by hand and each target checked, User-Agent, per-source pacing, retries, cache, and record/replay for tests | One place to enforce rule 5 (SRC-01, SRC-09) |
| Contracts | **jsonschema** (draft 2020-12) checks every package manifest, every answer and every outbox page against the files in `../contracts/`, copied into the package (`src/portraits/contracts/`) | The contract test uses the published file itself |
| Models | One OpenAI-style client (`models/client.py`) for the local `llama-server` and, if switched on, OpenRouter; JSON schema forced on every request; a spend and time ledger (`models/ledger.py`) | Local first (D-79, PIP-24). See *Models* |
| Tests | **pytest**, offline by default (RUN-06) | |
| Style | **ruff** (lint and format) | One tool, no config debates |
| Machine settings | TOML read with the standard library's `tomllib` (`/etc/portraits/local.toml`) | No extra package |

## Packages

Installed by **F-01**, the only card that changes `pyproject.toml`. A card that needs anything else stops and explains in `BLOCKED.md`; planning adds it.

- **Runtime:** `numpy`, `scipy`, `opencv-python-headless` (5.0 or newer), `pillow`, `onnxruntime`, `httpx`, `jsonschema` (4.18 or newer).
- **Development** (`[project.optional-dependencies] dev`): `pytest`, `ruff` and `onnx` (only to build tiny stand-in models in F-56's tests).
- **Build backend:** `setuptools`.
- Everything else comes from the standard library: `sqlite3`, `tomllib`, `csv`, `json`, `hashlib`, `argparse`, `fcntl`, `logging`, `socket`.

`pyproject.toml` (F-01) holds:
- `name = "nexus-portraits"`, import name `portraits`, `requires-python = ">=3.13"`, a `src/` layout;
- the entry point `[project.scripts] portraits = "portraits.cli.__main__:main"` (and `python -m portraits` works);
- package data: `*.sql`, `*.md` and `*.json` under `src/portraits/` (the migrations, the prompts, the contracts, the command schemas, the ComfyUI workflow);
- `[tool.pytest.ini_options]`: `testpaths = ["tests"]`, the markers `live` and `loopback`, and `-m "not live"` by default; and `[tool.ruff]`.

F-01 also writes `requirements.lock`: the exact versions it tested with (`pip freeze` from a clean venv). The workstation installs from that file, and its rule holds: no package version newer than about 7 days (AI-Workstation `brain/security.md`). There is no `onnxruntime` GPU package in the list; a GPU build is the workstation's choice after *Things to verify*.

## The workstation layout

What the workstation's planning installs (RUN-13), following its conventions. All of it is *proposed* until that planning confirms it in [../handoffs/workstation.md](../handoffs/workstation.md).

**The account.** A system account `portraits`: no login shell, no `sudo`, no `docker`, like `library` (AI-Workstation `scripts/create-service-users.sh`, `brain/security.md`, access table). No read access to `/archive/library/` (SRC-10).

**Paths.**

| What | Where | Protected by |
|---|---|---|
| Code (git checkout) | `/fast/projects/libraryai-portraits` | `fast/projects` snapshots, restic, GitHub |
| venv | `/fast/services/portraits/venv` (the package installed from the checkout with `requirements.lock`) | re-creatable |
| Database | `/fast/db/portraits/portraits.db` (+ `-wal`, `-shm`) | `fast/db` snapshots and restic; a consistent copy nightly into `System/` (RUN-16) |
| Work files (previews, downloads in progress, images sent to models, the HTTP cache, the run lock) | `/scratch/portraits-work` | none; can be remade |
| Portraits, packages, trial, records | `/archive/portraits/` (a new dataset `archive/portraits`) | archive snapshots (hourly 24 h, daily 30 d, monthly 12 mo), the backup pool's `REPLICATE` list, the off-site copy (RUN-16) |
| Machine settings | `/etc/portraits/local.toml` (root:portraits, 640) | restic (`/etc`) |
| Secrets | `/etc/portraits/env` (root:portraits, 640), placed by the owner | Bitwarden |
| Model files for onnxruntime | `/fast/models/portraits/` (read-only to `portraits`; SHA-256s recorded in settings) | re-downloadable |

The three main paths come from settings and can be overridden by `PORTRAITS_DB`, `PORTRAITS_ARCHIVE` and `PORTRAITS_WORK` (tests point them at temporary folders; F-51's `paths()`).

Inside `/archive/portraits/` (F-37's `ArchiveStore`):

```
portraits/<teacher_id>/<portrait_id>/        the files of OUT-11 and record.json (OUT-12)
Outgoing/<teacher_id>/<portrait_id>-v<N>/    one delivery package: its files, manifest.json last (OUT-15)
Outgoing/_answers/<item_id>.json             the tool's answer to one outbox item (OUT-15, OUT-16)
Shipping/                                    written only by the ship job: what it has shipped (read by the tool for status)
trial/<trial_run_id>/                        the trial's and the side-by-side's files: board.json, result.json, images (TRI-09)
System/                                      nightly database copies, run reports, rights-log.csv, suggested-authors.csv
```

**Network egress** (nftables, per account, IPv4 and IPv6; AI-Workstation `brain/security.md`; O-18). The firewall allows the `portraits` account only:
- the sources: `www.wikidata.org`, `commons.wikimedia.org`, `upload.wikimedia.org`, `thumb.wikimedia.org`, `www.loc.gov`, `loc.gov`, `tile.loc.gov`, `id.loc.gov`, `api.wellcomecollection.org`, `iiif.wellcomecollection.org`;
- `api.github.com` (the teacher list, IN-12);
- the library's API host, for the decisions poll (Rev1 plans `library.newthoughtnexus.net`, *to verify*; setting `library.api_base`, overridden by `LIBRARY_API_URL`);
- `openrouter.ai`, only while `models.cloud.enabled` is on;
- loopback, only to the local model server and ComfyUI ports (set at install).

`net/client.py` enforces the same list in code (SRC-01), so a missing firewall rule fails loudly in a test, not quietly on the box.

**systemd units** (written by the workstation's planning, never by a card; the tool provides the commands):

| Unit | Runs | Notes |
|---|---|---|
| `portraits-run.service` | `portraits run --nightly`, or `portraits run` with the options the app's tap passes (`--teachers`, `--limit`, `--max-usd`, `--until`) | The nightly work (see *A night's run*) |
| `portraits-nightly.timer` | starts `portraits-run.service` at the set hour (RUN-08) | Installed **off** until F-47 switches it on. If the app later gets a routine for it, the routine replaces the timer, as for the library |
| `portraits-survey.service` | `portraits survey` | Network only, no worker card; long because of the sources' pacing |
| `portraits-trial.service` | `portraits trial` (with `--side-by-side` or `--examples` as tapped) | Phase 6 |
| `portraits-poll.service` + `portraits-poll.timer` | `portraits poll` | Hourly, and after each run; short, no worker card (OUT-16) |
| `vision-model.service` | the workstation's shared model server (proposed: `llama-server`, ROCm build, Qwen3.8-27B + vision file on the worker card, 127.0.0.1 only; also library-pipeline's) | Not the tool's unit. The tool only calls it (PIP-24) |
| shipping | the workstation's ship job (proposed: the existing `library-ship` account, Q-30) copying new packages and answers from `Outgoing/` to the intake bucket under `portraits/`, files first and manifests last, never overwriting (`rclone copy --immutable --checksum`) | Not the tool's code. Started by the owner's tap or after a run (OUT-15) |

Every long unit carries the workstation's low-priority settings, as `rev1-run.service` and `library-daily.service` do:
- `PartOf=workstation-heavy.target workstation-bulk.target`: stopped on UPS battery (`workstation-on-battery`) and on the metered backup internet;
- `ExecCondition=+/usr/local/sbin/ws-quiet-check`: not started during a call or a deep job (skipped, not dropped);
- processor half B at the lowest priority: `AllowedCPUs=8-15,24-31`, `CPUWeight=10`, `Nice=19`, `IOSchedulingClass=idle`, with `MemoryHigh` and `MemoryMax` set at install;
- `KillMode=mixed` and a stop timeout: on `SIGTERM` the run finishes or abandons its current step, saves its records and exits (RUN-03 resumes it).

**Sharing the worker card** (RUN-15; F-25's `pipeline/turns.py`). The worker card is GPU 3 in the USB4 dock (permanent id `GPU-32913b49577f7ed3`, as the library's plan names it). The sermon worker, music, the video enlarger and the library already take turns on it through markers in `/run/workstation/busy.d/`:
- **Portraits come last:** before loading a model or starting a GPU step, the run waits while `busy.d/sermon`, `busy.d/music` or `busy.d/library` exists with a live process (a marker whose process is gone is ignored, as `ws-music-gate` does). Whether the video enlarger's marker (`busy.d/enlarge`) counts too is *to verify*.
- While it holds the card, the run writes `/run/workstation/busy.d/portraits` with its process id (`worker_card_turn(ctx)`), and removes it when it lets go, also after `SIGTERM`. A marker also keeps the Monday restart window away, so the run never holds it while idle.
- When another job's marker appears, the run finishes its current step, removes its marker and waits.
- **Calls:** before each step the run checks `/run/workstation/call-on` (set by `ws-callactive`) and waits while it exists (`should_pause(ctx)`). The call-active throttle also lowers the low-priority group's share.
- **Giving up:** after `worker_card.max_wait_minutes` without a turn, the run ends with "no turn tonight" and spends nothing (exit 75).
- **Desk mode:** the run waits while `ws-mode heavy-ok` says no (*to verify* that library-pipeline does the same).
- **Time budget:** at most `worker_card.max_minutes_per_night` of card time (proposed 240) and never past the run's end time; the time ledger counts it (see *Models*).
- The marker folder and the call marker are paths in settings, so tests use a temp dir. Who may write to `busy.d` (a group for the `portraits` account) is *to verify*.

## Modules

The package layout every card uses (`src/portraits/`), with the card that makes each file:

```
__init__.py · __main__.py   version; `python -m portraits` (F-01)
config.py            settings: SETTINGS (frozen; the recipe block, the models block, the rest), RECIPE_VERSION,
                     RECIPE_HASHES, recipe_hash(), load_settings() (+ /etc/portraits/local.toml), read_env() (the
                     secrets file), paths() (F-51; F-60 changes only the models block, F-50 only the recipe block)
context.py           Ctx (db, env, settings, paths, clock, log; ports http, models, store), SystemClock, FakeClock,
                     make_test_ctx() (F-04)
db/schema/*.sql      numbered SQL migrations: 0001_init.sql (F-04), 0100_f17_worker_time.sql (F-17),
                     0101_f58_packages.sql (F-58), 0102_f28_side_by_side.sql (F-28),
                     0103_f64_added_teachers.sql (F-64), 0104_f65_preferences.sql (F-65)
db/store.py          open_db (WAL, foreign keys, busy timeout), migrate (schema_migrations), open_test_db,
                     backup_db (SQLite's backup API, for the nightly copy) (F-04)
db/queue.py          enqueue, claim (priority, then oldest, BEGIN IMMEDIATE), heartbeat, set_step, finish, fail,
                     reclaim_stale (F-04)
db/cache.py          cache_key, get_cached, put_cached: the step cache (RUN-03) (F-04)
files.py             ArchiveStore (put, get, exists, path, check; write-once; no delete); portrait_path, record_path,
                     trial_path, outgoing_path, answer_path, system_path (F-37)
contracts/           byte-for-byte copies of ../contracts/portraits-package.* and portraits-outbox.* (F-03)
delivery/contract.py check_against_contract(kind, doc) for "manifest", "answer", "outbox", "error";
                     validate_package_folder(path) (F-03)
cli/__main__.py      main, load_commands (every module in cli/commands defining COMMAND), Command, --json, emit,
                     exit codes (F-01)
cli/commands/<name>.py   one file per command, each owned by the card that adds it: sync (F-31), survey (F-38),
                     run (F-25), trial (F-28), deliver (F-58), poll (F-45), status and doctor (F-22)
cli/schemas/         <command>.schema.json for every command's --json answer, status.schema.json, and
                     app-calls.json: what the app may call, owner_tap or read_only (F-59)
control.py           status(ctx): what the nexus-ai app shows (RUN-14) (F-59)
doctor.py            run_doctor(ctx) (F-22)
net/client.py        make_http_client(...): allowlist, User-Agent, pacing, retries, cache, record and replay
                     (SRC-01, SRC-09) (F-06)
net/record.py        `python -m portraits.net.record F-NN`: records a card's fixture responses (F-06)
teachers/authors.py  parse_authors, parse_dates: authors.csv and its row checks (IN-01..IN-05) (F-02)
teachers/github.py   fetch_authors_csv: authors.csv through the GitHub API (IN-12) (F-31)
teachers/sync.py     sync_teachers: added, renamed, left the list (F-31; F-35 adds the enrich step)
teachers/enrich.py   enrich_teacher, export_suggestions_csv: Wikidata with the LoC name authority (IN-13) (F-35)
teachers/added.py    the owner's added teachers: add, edit, remove, import (IN-14, IN-15) (F-64)
preferences.py       the owner's preferred portrait per use; preferred.json (RUN-17) (F-65)
browse.py            teachers_list, teacher_detail, download_name: what the app browses (RUN-18) (F-66)
pipeline/owner_queue.py  queue_teachers, queued_teachers, unqueue: the owner's "tonight" (RUN-19) (F-67)
sources/licences.py  classify_licence, adaptation_licence (SRC-02) (F-07)
sources/credits.py   original_credit, adaptation_credit (SRC-11) (F-07)
sources/rights_log.py   record_original, find_refusal, list_held, export_rights_csv (SRC-12) (F-32)
sources/registry.py  FoundCandidate, load_sources(): every module in sources/registered defines SOURCE
                     (name, hosts, find, fetch_by_id) (F-09)
sources/registered/<name>.py   commons (F-09), loc (F-10), wellcome (F-34)
sources/wikidata.py  fetch_person, check_id, search_people (SRC-06) (F-08)
sources/commons.py   commons_candidates: R1, R2 (F-09)
sources/loc.py       loc_candidates: R3 (F-10)
sources/wellcome.py  wellcome_candidates: R3 (F-34)
sources/loc_names.py fetch_name, search_names: the LoC name authority (F-35)
sources/candidates.py   gather_photographs (gather, previews, group, order), download_original (F-11)
imaging/io.py        decode_image, encode_png, grey, viewing_copy (OUT-05), model_image (PIP-22) (F-39)
imaging/ops.py       the prototype's exact OpenCV and SciPy calls, one function each (median_filter_15,
                     find_transform_ecc, optical_flow, sift_ransac_inliers, dhash, ...) (F-39)
imaging/yunet.py     run_yunet: YuNet's raw output, model file checked by SHA-256 (F-39)
imaging/face.py      find_face, landmarks_from_box (PIP-04) (F-12)
imaging/crop.py      crop_transform, crop_square, working_region (PIP-23) (F-12)
imaging/descreen.py  detect_screen, descreen (PIP-05) (F-13)
imaging/tone.py      tone_to_coverage (F-14)
imaging/halftone.py  threshold_map, halftone, halftone_stats (F-14)
imaging/mask.py · outline.py · compose.py   smooth_mask; draw_outline; make_master (F-15)
imaging/checks.py    check_master (STY-06), check_cutout_limits (PIP-19) (F-15)
imaging/align.py     key_mask, align_enhanced, local_drift: aligning a copy and the drift check (F-30)
imaging/blend.py     blend_enhanced, map_mask_back (PIP-13) (F-30)
imaging/versions.py  bw_version, small, check_bw (STY-08, STY-09) (F-41)
imaging/recipe.py    render_portrait: the whole code recipe in one call (F-41)
imaging/same_photo.py   fingerprint, feature_points, compare_photos, group_by_photograph (PIP-20) (F-42)
restore/upscale.py   Upscaler (Real-ESRGAN through onnxruntime, tiled), StubUpscaler (F-56)
restore/matte.py     Matter (BiRefNet through onnxruntime), StubMatter (F-56)
restore/chain.py     clean_up, run_chain: the local enhance chain with the drift check (PIP-25) (F-56)
restore/route.py     make_copy: which route makes the copy, and its record (F-19)
restore/edit_fallback.py   edit_locally: Qwen-Image-Edit-2511 through ComfyUI's API (F-19)
restore/workflows/   qwen_image_edit_2511.json, the committed ComfyUI workflow (F-19)
restore/cloud_edit.py      edit_in_cloud: the OpenRouter image model, last resort (F-19)
models/client.py     ModelRequest, ModelAnswer, ModelClient (call_json, call_image), make_model_client (F-17)
models/stub.py       stub_model_client, for every later card's tests (F-17)
models/ledger.py     record_spend, record_time, check_caps, check_time, CapReached, TimeBudgetReached (F-17)
models/prompts/*.md  precheck.md (F-18), enhance.md v2 (F-19; no green background), draftcheck.md and compare.md v2 (F-21; pass means 4 or 5),
                     same_photo.md (F-43), note_kind.md (F-57), copied from prototype/prompts/
models/precheck.py   precheck, PRECHECK_SCHEMA (F-18)
models/draft_check.py   draft_check, compare_with_target (F-21)
models/same_photo_check.py   same_photo_check, unclear_resolver (F-43)
models/note_kind.py  classify_note, NOTE_KIND_SCHEMA (F-57)
pipeline/teacher.py  process_teacher, make_draft, draft_original (F-23; F-48 adds the offers)
pipeline/choose.py   choose_photographs (PIP-16) (F-23)
pipeline/failures.py record_failure, is_set_aside (PIP-10..PIP-12) (F-23)
pipeline/portrait.py next_portrait_id, publish_portrait, portrait_record, write_record_json (OUT-11, OUT-12) (F-24)
pipeline/run.py      teachers_due, plan_run, run_queue (F-25; F-45 adds the poll step)
pipeline/nightly.py  nightly: the night's steps in order (F-25; F-45 adds the poll, F-58 the deliver step)
pipeline/turns.py    worker_card_turn, should_pause (RUN-15) (F-25)
pipeline/jobs/       the job registry (__init__.py: every module exports KIND and run); teacher.py (F-25),
                     request.py (F-45)
pipeline/requests.py handle_request: the library's requests (F-45)
pipeline/offers.py   better_copy_offers, full_slots_offer (PIP-17) (F-48)
pipeline/survey.py   run_survey (SRC-14) (F-38)
pipeline/trial_set.py   pick_trial_set (F-28)
pipeline/trial.py    run_trial, choose_winner (TRI-01..TRI-09) (F-28)
pipeline/side_by_side.py   run_side_by_side (AC-07) (F-28)
pipeline/board.py    write_board: board.json and its images (TRI-05) (F-28)
delivery/package.py  make_packages, write_package, write_answer (OUT-15) (F-58)
delivery/outbox.py   poll_outbox, apply_item (OUT-16) (F-45)
```

Outside `src/portraits/`:

```
tools/library_standin.py   LibraryStandin: a fake intake and a fake outbox on loopback, for tests and the
                           end-to-end gate; imports only portraits.delivery.contract (F-05)
docs/nexus-ai-interface.md the app's calls and what the section shows, in plain words, for the workstation (F-59)
tests/               pytest; conftest.py (F-01); acceptance tests tests/acceptance/test_<slug>_*.py (locked),
                     fixtures tests/fixtures/<slug>/, builders' tests tests/unit/, live tests tests/live/ (Phase 6)
prototype/           the reference, unchanged (see The prototype)
models/              YuNet, committed
```

## Data flow for one teacher

```
teacher (synced from authors.csv; id and dates checked or found, IN-12, IN-13)
  1 → candidates by R1, R2, R3 (+ the library's try_link) → licence filter (SRC-02;
      CC BY-SA 1.0 held here) → merge exact duplicates                       [rights log]
  2 → fetch previews ≤ 1,600 px, at most 24; note SHA-256 and the original's w × h   [/scratch]
  3 → group copies of one photograph: fingerprints and feature matching in code;
      the model only to break a tie (PIP-20) → order copies (SRC-07)
  4 → frequency check in code (printed screen or not) → PRE-CHECK (local vision model)
      on the preview of each photograph's best copy, at most 12              [cache]
      (fails for damage → next copy; face box → pixels, min_face_px in code)
  5 → choose for open slots: best-known first, then spread across life (PIP-16)
  6 → download the full original of each chosen copy (SHA-256)                [archive, rights log]
  → face landmarks (YuNet on a ≤ 640 px copy, PIP-04) → crop square            (code)
  → originals over 2,000 px: working region, crop square + 25% (PIP-23)       (code)
  → descreen + edge-preserving blur                                           (code)
  → THE COPY (make_copy, PIP-25), on the worker card or the processor         [cache]
      damage below restore.edit_fallback.damage_threshold, first attempt, no note:
        LOCAL CHAIN: scratch clean-up (code) → Real-ESRGAN → back to working size
      heavy damage, a remake, a try_again note, or the chain's matte failing PIP-19:
        EDIT FALLBACK: Qwen-Image-Edit-2511 through ComfyUI (prompt enhance.md v2)
      the edit fallback unavailable or refused, and the cloud switched on:
        CLOUD EDIT (OpenRouter), under the caps
  → align + drift check (the prototype's align_enhanced, drift inside the inner face)
      refused → the descreened original is used alone
  → BiRefNet matting on the copy in use (never a generative cut-out)
  → mask mapped back to the original (through the alignment and the working region's offset
    and scale) → mask.png                                                     (code)
  → crop → blend 50% → tone → halftone → mask → code outline                  (code)
  → cut-out limits (PIP-19) → white master check (STY-06)                     (code)
  → DRAFT CHECK (local vision model; the alternate model for an edit-fallback copy, PIP-09):
      original view, draft, three examples                                    [cache]
  → pass: black-and-white version, 500 px copies, viewing copy, files and record.json (OUT-11, OUT-12)
          → status waiting → a `changes` entry → delivery package in Outgoing/ (OUT-15)
  → fail: one remake with the next route (PIP-10), then set aside (PIP-11)
```

Steps 1–6 are PIP-21. Nothing in a step needs something a later step makes. Since the local chain gives the same copy every time, "a fresh copy" for a remake (PIP-10) means the next route: the edit fallback, then the cloud if it's switched on.

## A night's run

`portraits run --nightly` (from `portraits-run.service`, `nightly(ctx)`) does, in order:
1. **Wait for a turn** on the worker card (RUN-15).
2. **Sync** the teacher list (IN-12).
3. **Poll** the library's outbox and apply what's new (OUT-16); requests become priority jobs (RUN-02).
4. **Queue** the teachers due a search (RUN-08).
5. **Work the queue**, requests first, one teacher at a time, until the queue is empty, the end time or a budget is reached, or it's stopped. Every `run_queue` also polls first, so a run started by the owner's tap gets the latest requests.
6. **Deliver:** make the packages and answers not yet made (OUT-15), behind `delivery.after_nightly` (on).
7. **Copy the database** into `System/` (RUN-16).

Then the workstation's `portraits-poll.service` runs once more (it runs after each run, and hourly). The run report is written as the run ends (OUT-06).

Only one run at a time: a lock (`fcntl`) in the work folder. A second `run` says so and exits with code 75.

## Database

SQLite at `/fast/db/portraits/portraits.db`, WAL mode, `foreign_keys = ON`, a busy timeout. The tables follow the records of T-07 ([../topics/T-07-records.md](../topics/T-07-records.md)), written as SQL migrations in `src/portraits/db/schema/`:

- `teachers`
- `candidates` (the rights log; never deleted)
- `photographs`
- `portraits`
- `files`
- `portrait_events` (the history; append-only)
- `library_decisions` (append-only; the outbox item's id is unique, so it's applied once)
- `requests` (the library's asks; unique id as above)
- `changes`: what needs the library, in order: a portrait published, an outbox item answered. Written by F-24 and F-45 in the same transaction as the change; read by F-58's `make_packages` from its cursor. Internal only: no feed is served
- `packages`: one per package made: its name (`<portrait_id>-v<N>`), teacher, portrait or request, kind (package or answer), `supersedes`, when made, the manifest's SHA-256 (F-58's migration `0101_f58_packages.sql`)
- `runs` (each run's report; the survey's too, kind `survey`)
- `spend`: one line per model call: run, teacher, candidate or portrait, step, model, where (`local` or `cloud`), dollars (0 for local), seconds on the worker card, whether the cost is estimated, and **budget** (`trial`, `trial_examples`, `side_by_side`, `first_pass` or `regular`). The month cap counts only `regular` dollars
- `worker_time`: the time ledger, one line per local step: run, teacher, step, backend, model, seconds, when (F-17's migration `0100_f17_worker_time.sql`)
- `jobs` (the queue)
- `step_cache`, keyed on the SHA-256s of the images sent, the step, the model, the prompt version, any note and the attempt (RUN-03); never on the recipe version
- `trial_runs` and `trial_items` (TRI-09), and `side_by_side_items` (F-28's migration `0102_f28_side_by_side.sql`): never written into `portraits`, `candidates`, `changes` or `packages`
- `added_teachers`: the owner's own teachers (IN-14), with the authors list's fields, `status` (`active` or `removed`), when added and the `teacher_id` it became (F-64's migration `0103_f64_added_teachers.sql`, which also records on `teachers` which lists each is on)
- `preferences`: one row per teacher and use (`original`, `halftone`, `cutout`): the preferred portrait and when it was set (RUN-17; F-65's migration `0104_f65_preferences.sql`)
- `app_settings`: small stored values: `first_pass_state` (`not_started`, `active`, `done`; RUN-04), `outbox_cursor` (OUT-16) and `deliver_cursor` (OUT-15)

Withdrawn with v2: `api_keys`, `sessions`. Each step's route is a setting in `config.py`, not a stored value (see *Models*).

**Migrations.** Every command opens the database through `db/store.py`, which applies each new migration once, in order, and records it in `schema_migrations`. **Additive from the first install:** add tables and columns; never drop, rename or rewrite in place.

**The queue.** A job is claimed in one `BEGIN IMMEDIATE` transaction, highest priority first, then oldest, with a heartbeat; a job whose heartbeat is older than its limit is claimed again (`reclaim_stale`), so a killed run's teacher resumes at its last finished step (RUN-03).

## Settings

The committed settings live in **`src/portraits/config.py`** (`SETTINGS`, frozen, no keys; F-51). **`/etc/portraits/local.toml`** (or `PORTRAITS_LOCAL_SETTINGS`) overrides them on the workstation, but only the keys allowed to change there: the paths, the model files and endpoints, the library's API address, the providers and whether the cloud fallback is on, never the recipe or a budget. `load_settings()` checks every value and raises `ConfigError` naming the setting. Tests use temporary files.

The names (the recipe keeps the prototype's `snake_case` names; everything else is dotted):
- **`recipe.`** the values of `prototype/recipe.py`'s `SETTINGS` and `BOX_LANDMARKS`, recipe 0.5.0, under their own names (`enhance_blend`, `enhance_min_align`, `enhance_max_drift_cells`, `drift_box_inset`, `min_face_px`, …). `RECIPE_VERSION` (`"0.5.0"`), `RECIPE_HASHES` (version → hash) and `recipe_hash()` (SHA-256 of the recipe block as canonical JSON) sit beside it. A test fails if the recipe changes without a new `RECIPE_VERSION` (STY-05). The trial's winner is written into the recipe block, under a new version, by F-50 (TRI-06).
- **paths:** the database, the archive root, the work folder, the YuNet file, the model files' folder, the secrets file (default `/etc/portraits/env`), the marker folder (`/run/workstation/busy.d/`) and the call marker (`/run/workstation/call-on`).
- **the sources:** their hosts, pacing and the allowlist (SRC-01, SRC-09); the library-pipeline repo's owner and name (IN-12).
- **`library.api_base`**, overridden by `LIBRARY_API_URL`, and the poll's page size (OUT-16).
- **`models.`**: the local endpoint (on loopback; anything else is refused), the check model and its family; **`models.steps.<step>.route`** (`local` or `cloud`) for each step: `precheck`, `same_photo`, `draft_check`, `note_kind`, `enhance`; **`models.steps.draft_check.alternate`** (Gemma 4 31B, for drafts whose copy came from the Qwen edit fallback, PIP-09); **`models.cloud.enabled`** (default `false`), the cloud model ids, families and prices; the ComfyUI address; the retries and image limits. F-60 changes only this block.
- **`restore.`**: the upscaler's and the matting model's ONNX files under `/fast/models/portraits/` with optional SHA-256s; the upscaler's scale factor, `tile_px`, `tile_overlap_px` and `upscale_input_max_px`; BiRefNet's `matte_input_px`, normalisation and whether its output is logits; the onnxruntime providers; the clean-up's `scratch_max_width_px` and `scratch_min_length_px`; **`restore.edit_fallback.damage_threshold`**; the edit fallback's time limit.
- **the budgets:** dollars (RUN-04: $100 first pass, $10 a night, $30 a month, $2 per teacher per run; `trial` $27, `trial_examples` $3, `side_by_side` $10) and **`worker_card.max_minutes_per_night`** (240) with `worker_card.max_wait_minutes` (RUN-15).
- **the schedule:** `research_full_teachers` (on), the monthly search interval (RUN-08); `delivery.after_nightly` (on).
- **limits:** `check_page_rgb = [28, 30, 38]` (PIP-09), `preview_px = 1600` (PIP-21), `max_working_px = 2000` (PIP-23), `max_model_image_px = 1600` (PIP-22), `max_decode_megapixels`, `min_spread_years = 10` (PIP-16), `max_candidates_per_teacher = 24` (PIP-21) and `allowed_media` (PIP-02).

## Secrets

All in `/etc/portraits/env` (root:portraits, 640), placed by the owner in their own terminal (IN-11, RUN-13). `config.py`'s `read_env()` reads the file itself (`KEY=value` lines, as systemd's `EnvironmentFile`), so the units and the short commands the app runs see the same values. A file readable by other users is refused. Nothing is ever printed, logged, packaged or put in a JSON answer; `Env`, `doctor` and `status` say only whether each is present.

| Variable | What | Needed |
|---|---|---|
| `GITHUB_TOKEN` | Read-only, fine-grained, library-pipeline contents only (D-32, O-9) | yes |
| `LIBRARY_PORTRAITS_KEY` | The library's portraits key, made in Rev1's Keys screen, for the outbox poll (O-11) | yes, for the poll |
| `USER_AGENT_CONTACT` | Not a secret: the contact address in the User-Agent (O-10, SRC-09). Tests use a placeholder | yes |
| `OPENROUTER_API_KEY` | Only for the cloud fallback and the side-by-side test (O-4). With `models.cloud.enabled` on and no key, start-up stops, naming it | optional |
| `LIBRARY_API_URL` | Not a secret: overrides `library.api_base` | optional |

The intake bucket's key is **not** here: it belongs to the ship job (OUT-15, Q-30).

## Models

**Endpoints** (PIP-24, D-79):

| Name in settings | What | Where |
|---|---|---|
| local | the workstation's shared `vision-model.service`: `llama-server` (llama.cpp, ROCm build) with **Qwen3.8-27B** and its vision file (`mmproj`), "thinking" off (proposed) | the worker card; `http://127.0.0.1:<port>/v1`, port set at install |
| alternate | **Gemma 4 31B** with its vision file, on the same server type (`models.steps.draft_check.alternate`) | loaded in place of the first when it's needed (*to verify* whether both fit) |
| comfyui | ComfyUI's API, with **Qwen-Image-Edit-2511** | the worker card; `http://127.0.0.1:<port>`, set at install |
| onnx | a Real-ESRGAN upscaler and BiRefNet, in-process through onnxruntime, from the files named in settings | the processor by default; GPU optional |
| cloud | OpenRouter's chat API, only while `models.cloud.enabled` is on and a key is present | `openrouter.ai` |

**Which model for which step:**

| Step | Code first | Local | Cloud, only if switched on |
|---|---|---|---|
| Printed screen or not | the frequency check (`detect_screen`) | — | — |
| Pre-check (PIP-02) | face found by YuNet, size limits | Qwen3.8-27B | the D-52 checker (Claude Haiku 5.5) |
| Same photograph (PIP-20) | fingerprints, SIFT + RANSAC | Qwen3.8-27B, only for a tie | Claude Sonnet 5.5 |
| Enhance (PIP-13, PIP-25) | descreen, scratch clean-up | Real-ESRGAN; then Qwen-Image-Edit-2511 (ComfyUI) as the edit fallback | the OpenRouter image model (`google/gemini-3-pro-image`), last resort |
| Cut-out (PIP-03) | — | BiRefNet, always, on the copy in use | — (no generative cut-out) |
| Draft check (PIP-09) | the master checks (STY-06), cut-out limits | Qwen3.8-27B; Gemma 4 31B for an edit-fallback copy | Claude Sonnet 5.5 |
| Note kind (the library's try-again notes) | — | Qwen3.8-27B | Claude Haiku 5.5 |

Each check step's route is one value in settings, `models.steps.<step>.route`: `local` or `cloud`. The cloud ids and prices are checked by `doctor` (D-52); they are only used if the cloud is switched on.

**Every request:**
- forces the answer's shape with a JSON schema (`response_format` of type `json_schema`; llama-server turns it into a grammar), and the answer is checked against the same schema with `jsonschema`;
- turns thinking off (llama-server: `chat_template_kwargs.enable_thinking: false`; *to verify* on the installed server);
- sends images as 8-bit sRGB PNG within PIP-22's limits (F-39's `model_image`; the client refuses anything else).

**When something fails:** a malformed answer is asked again once, then `ModelAnswerInvalid`. A server that doesn't answer gives `ModelUnavailable` after the settings' retries. Either stops the teacher cleanly: finished portraits stay published, nothing is set aside, and the teacher waits for the next run; the report says why. **Never a silent switch to the cloud:** a cloud route runs only when `models.cloud.enabled` is on and the step's route (or, for the enhance, the last-resort edit) allows it, under the caps; every cloud call is logged and shown in the run report and in `status`. Nothing is published on a guess (OUT-04).

**Adopting local** (AC-07): each step stays local unless F-60's side-by-side on about 30 portraits shows the cloud clearly better. F-60 writes each step's `models.steps.<step>.route` into `config.py`'s models block, reaching `main` with Phase 6's milestone. Until then the routes in `config.py` are all `local`, and nothing is delivered (delivery starts at F-47, after F-60). If the owner gives no OpenRouter key, F-60 is parked and every step stays local (proposed).

**Budgets:**
- **Cloud dollars** (RUN-04): $100 for the first pass, then $10 a night and $30 a calendar month, and $2 per teacher per run (proposed). The trial's $30 (`trial` $27, `trial_examples` $3; TRI-07). The side-by-side's own budget, `side_by_side` $10 (F-60). Before each cloud call the client checks the spend so far plus the call's estimated maximum against every cap (`check_caps`); each call's actual cost is logged (`"usage": {"include": true}`), or the settings' estimate, marked estimated.
- **Worker-card time** (RUN-15): every local call and every enhance step records its seconds (`record_time`); a run stops taking the card at `worker_card.max_minutes_per_night` (proposed 240) or its end time (`check_time`, `TimeBudgetReached`).

**Not to be used, for their licences** (D-79): CodeFormer, RMBG-2.0, the 4x-UltraSharp upscalers, FLUX.1 Kontext [dev]. No file, setting or dependency names them (F-19's check). Each model's licence is checked on its official card at download (the workstation's rule: official publishers only, checksums recorded; O-17).

## Delivery and the decisions poll

**Packages** (OUT-15; contract `../contracts/portraits-package.schema.json`, "nexus portraits package 1", with its sample and [plain-words page](../contracts/portraits-package.md)):
- `delivery/package.py`'s `make_packages` reads the `changes` entries after `deliver_cursor`. For each portrait published, `write_package` writes `/archive/portraits/Outgoing/<teacher_id>/<portrait_id>-v<N>/` with the portrait's files (always `original.<ext>`, `white-1000.png`, `white-500.png`, `bw-1000.png`, `bw-500.png`; and `original-view.png`, `enhanced.png` and `mask.png` when present) and **`manifest.json` written last**, checked by `check_against_contract` first. A manifest that fails is never written; the cursor stops at that entry.
- `N` (1, 2, …) counts re-issues of the same portrait. A package is **never changed** once it has its manifest (F-37's `PackageSealedError`). A re-issue (a corrected record, possibly with the same files) is the next version, naming the earlier folder in `supersedes`. A new draft is a new portrait, `v1`.
- The manifest carries the portrait's record without its status or `main` (the library keeps those), with `replaces` or `replaces_waiting` (never both) and `request_id` when it answers a request.
- For each outbox item settled, `write_answer` writes `Outgoing/_answers/<item_id>.json` ("nexus portraits answer 1"), never rewritten.
- The tool never uploads. The ship job (proposed: `library-ship`, Q-30) copies new packages to the library's intake bucket as `portraits/<teacher_id>/<portrait_id>-v<N>/` and answers as `portraits/_answers/<item_id>.json`, files first and manifests last, and records what it shipped in `/archive/portraits/Shipping/`, which the tool reads for `status`.

**The decisions poll** (OUT-16; contract `../contracts/portraits-outbox.*`):
- `delivery/outbox.py`'s `poll_outbox` asks the library, with `LIBRARY_PORTRAITS_KEY` as a bearer token, for what's new after `outbox_cursor` (proposed for Rev1: `GET <library.api_base>/api/v2/portraits/outbox?after=<cursor>&limit=<n>`, oldest first, following `next_cursor` while `more` is true).
- Each item has a library-made id and is applied once (`apply_item`): the item and the new cursor are saved in the same transaction.
- **Decisions:** `approve`, `turn_down` (with its reason), `set_main`, `correct`. **Requests:** `try_again` (with a note, whose kind `classify_note` reads), `another_original`, `try_link`; each is queued as a `request` job (`pipeline/requests.py`'s `handle_request`, priority over teachers; IN-06).
- A 410 (`cursor_too_old`) makes it ask again from the start, skipping applied ids. A 401, 403 or a library that can't be reached changes nothing, keeps the cursor and is reported; the next poll tries again. The library never reaches the workstation.

What Rev1 must build is in [../handoffs/library-api.md](../handoffs/library-api.md). `tools/library_standin.py` (F-05) plays the library's side in tests and the end-to-end gate.

## The nexus-ai interface

The Portraits section of the nexus-ai app copies the library section's design (AI-Workstation `plan/library-pipeline-in-hermes.md`; library-pipeline's `Migration plan.md`, part 3) (RUN-14, D-77).

**The tool's side** (built here; F-01, F-22, F-59):
- Every command takes `--json` and answers with one JSON object on stdout, `{"ok": true, "command": …, "result": {…}}` or `{"ok": false, "command": …, "error": {"code": …, "message": …}}`; logs go to stderr. Exit codes: `0` done, `1` error, `2` usage error, `75` busy (try later).
- Each command's answer has a schema in `src/portraits/cli/schemas/<command>.schema.json`. `app-calls.json` there lists what the app may call: `owner_tap` (starts, spends or ships: `run`, `trial`, `survey`, `deliver`, `poll`, the units each tap starts or stops, the nightly timer on or off, shipping) or `read_only` (`status --json`, `doctor --json`, `run --dry-run --json`); Hermes may use only the `read_only` ones. `docs/nexus-ai-interface.md` says the same in plain words for the workstation's planning.
- `portraits status --json` (`control.status(ctx)`) answers quickly from stored counts, making no network call and writing nothing: whether a run is going (the run, the teacher in progress, since when, the marker); the last run (when, what it did, how it ended); cloud on or off; spend tonight, this month and in the first pass, against the caps; worker-card time tonight against its budget; packages made and not yet shipped; the recipe and code versions; and **"waiting for you"**: teachers to identify (IN-13), held originals (SRC-02), bad rows in the authors list (IN-02), stuck jobs, outbox conflicts and invalid items, packages that failed the validator, and the latest trial or side-by-side with the path of its `board.json`.

**The commands:**

| Command | What it does | Long? |
|---|---|---|
| `sync` | Reads the teacher list and updates the teachers (IN-12, IN-13) | short |
| `survey [--teacher ID]` | The coverage survey (SRC-14) | long: `portraits-survey.service` |
| `run [--teachers ID[,ID…]] [--limit N] [--max-usd N] [--until HH:MM] [--dry-run] [--nightly]` | Works the queue; `--nightly` is the night's run (above) | long: `portraits-run.service` |
| `trial [--side-by-side] [--examples] [--count N]` | The recipe trial (TRI-01..TRI-09), the side-by-side (AC-07), or the owner's examples (TRI-08) | long: `portraits-trial.service` |
| `deliver` | Makes any packages and answers not yet made (OUT-15) | short |
| `poll` | Polls the library's outbox and applies what's new (OUT-16) | short |
| `status` | The status above | short |
| `doctor [--network]` | Checks the install (below) | short |

`doctor` (`run_doctor(ctx)`) checks, spending nothing and writing nothing: the settings load; each secret present by name; the paths exist and are writable by this account (the database folder, the work folder, the archive, the marker folder); the database opens in WAL and its migrations are current; the local server answers `/v1/models` with the set model; ComfyUI answers when the edit fallback is on; YuNet and the onnxruntime model files are present with the SHA-256s in settings, and onnxruntime and `cv2.FaceDetectorYN` load; with `--network`, each source and the library's outbox answer (a read only, no item applied, the cursor unchanged), and OpenRouter only when the cloud is on.

**The workstation's side** (built by the workstation's planning; in the hand-off):
- A small root-owned helper, `portraits-control`, kept apart from `ws-control` and `library-control`, on a socket only the app's account (`hermes-app`) can open. It accepts a fixed list, from `app-calls.json`: `status`, `start [teachers] [max-usd] [until]`, `stop`, `schedule on|off|<time>`, `ship`, `poll`, the survey and the trial. Short ones run as the `portraits` account; long ones start or stop their unit; anything else is refused and logged.
- **Hermes reads status only.** Starting runs, shipping and spending are the owner's taps.
- The trial's board is `board.json` and its images under `/archive/portraits/trial/<trial_run_id>/`, shown by the app on the dark page colour (TRI-05); there is no HTML page.
- Approving portraits stays in the library's own queue (Rev1).

## Backups

(RUN-16)
- **`/archive/portraits/`** is a dataset on the `archive` pool (encrypted, mirrored): its snapshots (hourly 24 h, daily 30 d, monthly 12 mo), the nightly copy to the `backup` pool (added to `REPLICATE` in `workstation-backup-nightly`, as `archive/library` is), and the off-site copy as the library's: for now the Google Drive copy, Hetzner later (D-75).
- **The database** lives on `fast/db` (snapshots, restic). Because a live SQLite file can be caught mid-write, the nightly run also writes a consistent copy with SQLite's backup API (`backup_db`): `/archive/portraits/System/portraits-<date>.db`, keeping 14. The workstation's nightly controller may call the same copy before restic (*to verify*).
- What can't be rebuilt: the originals' rights log and the history. Everything else can be made again from the rights log and the recipe, except the enhanced copies of a generative route.

## The prototype

The prototype's code is **moved into the package and tidied**, not ported (D-78):
- `prototype/recipe.py` is split into `imaging/descreen.py`, `face.py`, `crop.py`, `tone.py`, `halftone.py`, `mask.py`, `outline.py`, `compose.py`, `align.py`, `blend.py`, `checks.py` and `recipe.py` (`render_portrait`); its exact library calls go to `imaging/ops.py`;
- `versions.py` → `imaging/versions.py`; `same_photo.py` → `imaging/same_photo.py`; `common.py` → `imaging/io.py`, `imaging/yunet.py` and `imaging/face.py`;
- `prototype/prompts/` → `models/prompts/`, with new versions for the local models where needed (`cutout_keyed.md` isn't copied: there is no generative cut-out).

`prototype/` itself stays as the reference, unchanged; no module under `src/portraits/` imports from it. `prototype/parity/` (per-operation results, `index.json` with each call and tolerance) and `prototype/out/` (the reference outputs) are what F-39 and F-16 check the moved code against:
- the white master: figure overlap ≥ 0.98 and mean alpha difference ≤ 0.02 against `prototype/out/`;
- the black-and-white version, by the same measures;
- the dot pitch, 110 ± 1 across;
- YuNet's results within 1 px of `parity/results.json`.

Since the same libraries run the same calls, results should match almost exactly; the tolerances stay for different library versions. **The v2 porting traps no longer apply:** the 15 × 15 median in `detect_screen` is `scipy.ndimage.median_filter` (reflect border) as in the prototype, so the 8-bit `medianBlur` problem found by `export_parity.py` never arises; likewise the DFT scaling, YuNet's box format and its raw outputs are handled by the same Python calls as the prototype. YuNet runs through `cv2.FaceDetectorYN` with the prototype's 2023mar file.

## Things to verify on the workstation

Checked by `doctor`, the install, or F-27 and F-60 in Phase 6:
- **Vision on llama-server's ROCm build:** image input works with Qwen3.8-27B's vision file on the worker card (library-pipeline's plan notes image input misbehaving on Vulkan for this model family; test ROCm and Vulkan); whether Gemma 4 31B fits beside it or is swapped in; that `vision-model.service` is shared with library-pipeline as proposed.
- **Model speeds:** seconds per pre-check and draft check on the worker card, to size `worker_card.max_minutes_per_night`; the USB4 link only slows loading (about 8 s for 25 GB).
- **Thinking off and JSON schema** on the installed llama-server (`response_format` and `enable_thinking`).
- **Which Real-ESRGAN and BiRefNet files:** the workstation already runs Real-ESRGAN `realesr-general-x4v3` through PyTorch for the sermon enlarger and BiRefNet's portrait model (`BiRefNet-portrait-epoch_150.onnx`) for the speaker cut-out, not x4plus or the HR matting model as ONNX. Which files go in `/fast/models/portraits/` (exported or downloaded as ONNX), and their SHA-256s, are settled at install; the code takes whatever settings name. Also the time per portrait on processor half B through onnxruntime, and whether an onnxruntime GPU provider (MIGraphX or ROCm) works on gfx1201 with ROCm 10.1.
- **ComfyUI on gfx1201:** a manual install on AMD's ROCm PyTorch for gfx1201 (AMD's pages, per the workstation's notes); started with `--disable-mmap` because of the box's history of crashes reading memory-mapped model files on ZFS (*to verify* the flag and the need); whether it is shared with the music and image work.
- **Qwen-Image-Edit-2511's licence:** Apache-2.0 per D-79, but the workstation's notes say newer Qwen-Image releases may be non-commercial or API-only: read the model card before downloading.
- **The ship job:** whether `library-ship` also ships portraits with its existing key (proposed), and whether an R2 key can be limited to the `portraits/` prefix or only to the bucket (Q-30).
- **Markers and groups:** that the `portraits` account can write `busy.d/portraits` and read `call-on`; whether `busy.d/enlarge` counts; desk mode's `ws-mode heavy-ok`.
- **The library's API host** for the poll, and the firewall rule for it.
- **The sources** (unchanged from v2): the Commons API for depicts search (`haswbstatement:P180=<Q-id>`) and `imageinfo` with `extmetadata`; Wikimedia's standard thumbnail widths; the loc.gov JSON fields for names, dates, LoC name ids, rights advisory and image links; Wellcome's licence and contributor fields (marked *confirm* in [../topics/T-11-picture-sources.md](../topics/T-11-picture-sources.md)).
- **The cloud** (only if switched on): the OpenRouter model ids and prices (D-52), the image-edit request shape, and that answers include the cost when `usage.include` is sent.
