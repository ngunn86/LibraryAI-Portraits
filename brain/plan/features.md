# Feature cards (build order)

**Status: draft 6 (Claude, 2026-12-09), with Phase 5b added 2026-12-12 (F-63..F-69, D-89),** for the local Python tool on the owner's AI workstation (D-74..D-79), still in **format 1**. Draft 5 was for the hosted TypeScript app and the Coding Harness; draft 6 keeps each card's ID where its substance stays, withdraws the web and harness cards (F-36, F-44, F-46, F-49) and adds F-56..F-60.
- Claude builds them one at a time, or in waves of cards that don't share files, **in the order of the overview table**, each once every card in its *Depends on* is merged, by the process in [../reference/build-process.md](../reference/build-process.md) (D-74). IDs are permanent, so the build order isn't numeric.

**How checks run** ([build-plan.md §4–5](build-plan.md)):
- **Tests first:** a fresh test author writes each card's acceptance tests in `tests/acceptance/test_<slug>_*.py` (slug `f07` for F-07; test functions `test_<slug>_…`), with fixtures in `tests/fixtures/<slug>/`, and they're locked before a fresh builder builds. The card's checks are run with `pytest tests/acceptance/test_<slug>_*.py`, then the whole suite, in a clean venv in Claude's cloud workspace.
- **Each card says what it creates** (module paths and function names, commands) in its `Goal`, so the tests and the code meet. Exact types are the builder's, within those names.
- **Shared fixtures and helpers:** a later card's tests may import an earlier, merged card's fixtures read-only. Helpers a builder may need to extend live in the product's code (F-04's `open_test_db()` and `make_test_ctx()`, F-03's `check_against_contract()`, F-17's stub model client, F-37's temporary archive store, F-56's stub upscaler and matter).
- **Offline by default:** no network, no keys, a fake clock, recorded source responses (`tests/fixtures/<slug>/record.json` lists the exact URLs; the builder forms its requests the same way, and replay matches on the normalised URL).
- **`ctx`** in any card is F-04's `Ctx` (`src/portraits/context.py`).
- **Live checks** happen only in Phase 6, on the workstation after its install (`tests/live/test_<slug>_*.py`, marked `@pytest.mark.live`), run by the owner from the nexus-ai app or by the workstation's Claude Code.
- **Packages:** only F-01 changes `pyproject.toml` (and `tests/conftest.py`); it installs every package in `brain/spec/architecture.md`'s list. A card that finds it needs another package writes `BLOCKED.md`.
- **Every card also owns its builder's unit tests** (`tests/unit/test_<slug>_*.py`) without listing them. **Migrations:** F-04 makes every table (`0001_init.sql`); a later card that needs a change adds its own numbered file and names it in *Owns*.
- **Shared folders without overlap:** commands (`src/portraits/cli/commands/<name>.py`), job kinds, sources (`src/portraits/sources/registered/<name>.py`) are one file each, loaded from their folder.

## Card format (format 1)

```
### F-NN: Title
- Phase:         1–6
- Goal:          one observable result, with its main example and its failure example,
                 and what it creates (module paths and function names, commands)
                 ("Prove it" for a card that shows something already works)
- Covers:        the requirement IDs it delivers (IDs only)
- Defers:        requirement IDs it leaves for a later card, and which, or "none"
- Depends on:    cards that must be merged first, or "none"
- Owner input:   owner inputs (O-n) the card can't be built without, or "none"
- Owns:          the files and folders it may change; nothing outside them
                 (never the acceptance tests or their fixtures: those come from the test author)
- Reads:         the spec sections and contracts its brief needs, beyond CLAUDE.md
- Checks:        one per line, each starting with its marks:
                 "blocking" or "report"; "live" (on the workstation, Phase 6 only);
                 "needs O-n" (that check waits for the input)
- Test data:     the fixtures it needs, and any recording ("record: python -m portraits.net.record F-NN")
- Side effects:  none | network (the recording only) | migration | live (on the workstation) |
                 paid (≤ $N) | external write
- Parkable:      yes | no (if it's stuck, can the build go on without it?)
- Size:          S | M | L
- Stop if:       optional: reasons to stop and ask
```

Each phase ends with a **gate card** (F-53, F-54, F-16, F-55, F-26, F-47), where a fresh verifier adds its tests; each gate is also the phase's milestone (one pull request for the owner, after a Gemini Neon audit).

## Overview, in build order

| # | F | Title | Phase | Depends on | Owner input | Side effects | Parkable | Format |
|---|---|---|---|---|---|---|---|---|
| 1 | F-01 | Repo, Python toolchain, offline tests and the command frame | 1 | none | none | none | no | 1 |
| 2 | F-51 | Settings and secrets | 1 | F-01 | none | none | no | 1 |
| 3 | F-04 | SQLite records, queue and step cache | 1 | F-01, F-51 | none | none | no | 1 |
| 4 | F-37 | The archive file store | 1 | F-01, F-51 | none | none | no | 1 |
| 5 | F-03 | The delivery package contract in code | 1 | F-01 | none | none | no | 1 |
| 6 | F-53 | Phase 1 gate | 1 | F-03, F-04, F-37 | none | none | no | 1 |
| 7 | F-02 | Authors list reader and row checks | 2 | F-01 | none | none | no | 1 |
| 8 | F-06 | Outbound client | 2 | F-01, F-51 | none | none | no | 1 |
| 9 | F-08 | Wikidata: fetch, check, find ids | 2 | F-06 | none | network (the recording only) | no | 1 |
| 10 | F-31 | Teacher sync through GitHub | 2 | F-02, F-04, F-06, F-08 | none | none | no | 1 |
| 11 | F-07 | Licence classifier and credit lines | 2 | F-06 | none | network (the recording only) | no | 1 |
| 12 | F-32 | Rights log | 2 | F-04, F-07 | none | none | no | 1 |
| 13 | F-09 | Commons: P18 and depicts | 2 | F-07, F-08 | none | network (the recording only) | no | 1 |
| 14 | F-10 | Library of Congress pictures | 2 | F-07, F-09, F-32 | none | network (the recording only) | yes | 1 |
| 15 | F-34 | Wellcome Collection | 2 | F-07, F-09, F-32 | none | network (the recording only) | yes | 1 |
| 16 | F-35 | Finding missing dates and ids | 2 | F-08, F-31 | none | network (the recording only) | yes | 1 |
| 17 | F-38 | Coverage survey | 2 | F-09, F-31 | none | network (the recording only) | no | 1 |
| 18 | F-61 | Phase 2 cleanup | 2 | F-01, F-32 | none | none | no | 1 |
| 19 | F-54 | Phase 2 gate | 2 | F-32, F-38, F-61 | none | none | no | 1 |
| 20 | F-39 | Imaging foundations: the prototype moved into the package | 3 | F-01, F-51 | none | none | no | 1 |
| 21 | F-12 | Face landmarks and crop | 3 | F-39 | none | none | no | 1 |
| 22 | F-13 | Descreen and edge-preserving blur | 3 | F-12 | none | none | no | 1 |
| 23 | F-14 | Tone and halftone | 3 | F-39 | none | none | no | 1 |
| 24 | F-15 | Mask, code outline, master and cut-out limits | 3 | F-12, F-14 | none | none | no | 1 |
| 25 | F-30 | Enhanced copy: alignment, drift check, blend and the green key | 3 | F-12, F-13 | none | none | no | 1 |
| 26 | F-41 | Black-and-white, 500 px and the whole recipe | 3 | F-15, F-30 | none | none | no | 1 |
| 27 | F-42 | Same photograph or different (code layers) | 3 | F-39 | none | none | no | 1 |
| 28 | F-56 | The local enhance chain | 3 | F-13, F-15, F-30 | none | none | no | 1 |
| 29 | F-16 | Parity with the prototype | 3 | F-13, F-15, F-30, F-41, F-42, F-56 | none | none | no | 1 |
| 30 | F-17 | The model client: local endpoint, optional cloud, ledgers and budgets | 4 | F-04, F-06 | none | migration | no | 1 |
| 31 | F-18 | Pre-check | 4 | F-17, F-41 | none | none | no | 1 |
| 32 | F-19 | Enhance and cut-out: local chain first, edit fallback, cloud last | 4 | F-17, F-30, F-41, F-56 | none | none | no | 1 |
| 33 | F-21 | Draft check and compare-with-target | 4 | F-17, F-15, F-41 | none | none | no | 1 |
| 34 | F-43 | Same-photograph tie-break | 4 | F-17, F-42 | none | none | no | 1 |
| 35 | F-57 | Note kind | 4 | F-17 | none | none | no | 1 |
| 36 | F-62 | Phase 4 cleanup | 4 | F-43, F-57, F-21 | none | none | no | 1 |
| 37 | F-55 | Phase 4 gate | 4 | F-18, F-19, F-21, F-43, F-57 | none | none | no | 1 |
| 38 | F-11 | Candidates: gather, previews, group, order | 5 | F-09, F-32, F-37, F-42, F-43 | none | none | no | 1 |
| 39 | F-24 | Publishing a portrait locally | 5 | F-03, F-04, F-07, F-37, F-41 | none | none | no | 1 |
| 40 | F-23 | One teacher end to end, and the failure policy | 5 | F-11, F-16, F-18, F-19, F-21, F-24 | none | none | no | 1 |
| 41 | F-25 | Queue, schedule, turns on the worker card and run reports | 5 | F-23, F-31 | none | none | no | 1 |
| 42 | F-48 | Later runs: better copies, turn-downs, corrections | 5 | F-23, F-25 | none | none | no | 1 |
| 43 | F-58 | Delivery packages | 5 | F-03, F-24, F-25 | none | migration | no | 1 |
| 44 | F-45 | The library's decisions and requests: poll and apply | 5 | F-03, F-09, F-23, F-25, F-57, F-58 | none | none | no | 1 |
| 45 | F-05 | Library stand-in | 5 | F-03, F-45 | none | none | no | 1 |
| 46 | F-28 | The trial and the side-by-side, offline | 5 | F-21, F-23, F-25, F-38, F-57 | none | migration | no | 1 |
| 47 | F-59 | The nexus-ai interface | 5 | F-25, F-28, F-31, F-38, F-45, F-58 | none | none | no | 1 |
| 48 | F-22 | Commands, `status` and `doctor` | 5 | F-17, F-19, F-45, F-59 | none | none | yes | 1 |
| 49 | F-26 | End-to-end offline run | 5 | F-05, F-22, F-48 | none | none | no | 1 |
| 49a | F-63 | The cut-out photo | 5b | F-26 | none | none | no | 1 |
| 49b | F-64 | The tool's own added teachers, and importing a list | 5b | F-26 | none | migration; network (the recording only) | no | 1 |
| 49c | F-65 | Preferred versions | 5b | F-26 | none | migration | no | 1 |
| 49d | F-67 | Queue teachers for tonight | 5b | F-26 | none | none | yes | 1 |
| 49e | F-66 | Browsing the teachers and their portraits | 5b | F-63, F-64, F-65, F-67 | none | none | no | 1 |
| 49f | F-68 | The app's Portraits section, extended | 5b | F-66 | none | none | no | 1 |
| 49g | F-69 | Phase 5b gate | 5b | F-68 | none | none | no | 1 |
| 50 | F-27 | First live run on the workstation | 6 | F-26, F-69 | O-9, O-10, O-16, O-17, O-18, O-19 | live (on the workstation) | no | 1 |
| 51 | F-60 | Local versus cloud models, side by side | 6 | F-27 | O-4 | live (on the workstation); paid (≤ $10) | yes | 1 |
| 52 | F-52 | The recipe trial | 6 | F-60 | none | live (on the workstation); paid (≤ $27) | no | 1 |
| 53 | F-50 | The trial's winner in the settings | 6 | F-52 | none | none | no | 1 |
| 54 | F-29 | The examples against the hand-made targets | 6 | F-50 | none | live (on the workstation); paid (≤ $3) | yes | 1 |
| 55 | F-47 | First delivery and the schedule on | 6 | F-27, F-50 | O-11, O-15, O-19 | live (on the workstation); external write (packages shipped to the library's intake by the workstation); paid (the first pass, ≤ $100, only when the cloud fallback is on) | no | 1 |
| — | F-36 | ~~Deploys and the health check~~ | — | — | — | — | — | *withdrawn* (D-75) |
| — | F-49 | ~~Jobs started over the web~~ | — | — | — | — | — | *withdrawn* (D-75) |
| — | F-44 | ~~API: reads, change feed, files, keys~~ | — | — | — | — | — | *withdrawn* (D-76) |
| — | F-46 | ~~Admin site~~ | — | — | — | — | — | *withdrawn* (D-77) |

## Phase 1: Foundations

### F-01: Repo, Python toolchain, offline tests and the command frame
- Phase: 1
- Goal: A Python package (`src/portraits/`, Python 3.13 or newer) that installs into a venv with one command, whose tests run offline and whose command frame answers in JSON. Main example: in a clean venv, `pip install -e ".[dev]"` then `pytest` runs every test with every outbound connection refused and reports how many ran. Failure example: a test that opens a connection to `1.1.1.1:443` fails at once with `NetworkRefused`. This is a setup card: its checks are the commands themselves, so it skips the tests-first step. It lists every package the plan needs in `pyproject.toml`, so no other card changes it. It creates:
  - `pyproject.toml`: project `nexus-portraits`, imported as `portraits`; build backend setuptools, `src` layout, `requires-python = ">=3.13"`; runtime packages `numpy`, `scipy`, `opencv-python-headless` (5.0 or newer, which has `cv2.FaceDetectorYN`), `pillow`, `onnxruntime` (CPU; a GPU build is the workstation's choice at install), `httpx` and `jsonschema` (4.18 or newer); dev extra `pytest`, `ruff` and `onnx` (only to build tiny stand-in models in tests, F-56);
  - `requirements.lock`: the exact versions installed in the cloud workspace's clean venv (`pip freeze`), which the workstation's install uses; package data `*.sql`, `*.md` and `*.json` under `src/portraits/`; the console script `portraits = "portraits.cli.__main__:main"`; pytest settings (`testpaths = ["tests"]`, markers `live` and `loopback`, and `-m "not live"` by default); ruff settings;
  - the package skeleton: `src/portraits/__init__.py` (`__version__`), `src/portraits/__main__.py` (so `python -m portraits` works), and an empty `__init__.py` in every subpackage of the layout: `db/`, `cli/`, `cli/commands/`, `net/`, `teachers/`, `sources/`, `sources/registered/`, `imaging/`, `restore/`, `models/`, `pipeline/`, `delivery/`, and `contracts/` (so the contract files ship as package data, F-03);
  - the command frame in `src/portraits/cli/__main__.py`: `main(argv=None) -> int`; `load_commands(package="portraits.cli.commands") -> dict[str, Command]`, which loads every module in that package defining `COMMAND`; the `Command` type (`name`, `describe`, `add_arguments(parser)`, `run(args, ctx_factory) -> dict`); a global `--json` flag; and `emit(result, as_json)`. With `--json`, a command prints exactly one JSON object on stdout, `{"ok": true, "command": …, "result": {…}}` or `{"ok": false, "command": …, "error": {"code": …, "message": …}}`, and logs go to stderr. Exit codes: 0 done, 1 error (including "not built yet"), 2 usage error, 75 busy, try later (the worker card or another run holds the lock; used from F-25 on);
  - `tests/conftest.py`: every test runs with outbound connections refused (TCP and UDP; Unix-domain sockets allowed; loopback only for a test marked `loopback`), no secrets in the environment (`GITHUB_TOKEN`, `LIBRARY_PORTRAITS_KEY`, `OPENROUTER_API_KEY` and `USER_AGENT_CONTACT` removed), `PORTRAITS_ENV_FILE` and `PORTRAITS_LOCAL_SETTINGS` pointing at files that don't exist, and `PORTRAITS_DB`, `PORTRAITS_ARCHIVE` and `PORTRAITS_WORK` pointing into the test's temporary folder.
- Covers: RUN-06
- Defers: RUN-05 (each command comes with its own card; F-22 finishes them), RUN-14 (each command's JSON answer is documented and checked in F-59)
- Depends on: none
- Owner input: none
- Owns: `pyproject.toml`, `requirements.lock`, `.python-version`, `.gitignore` (adding `.venv/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`), `src/portraits/__init__.py`, `src/portraits/__main__.py`, the subpackages' `__init__.py` files listed above, `src/portraits/cli/__main__.py`, `tests/conftest.py`, `tests/test_setup.py`
- Reads: `brain/spec/architecture.md` (Stack, Package layout); `brain/plan/build-plan.md` §5; `/home/claude/library-ai---rev1/brain/reference/build-process.md`
- Checks:
  - blocking: in a fresh venv, `pip install -e ".[dev]"` installs every package listed above, `pip install -r requirements.lock` gives the same versions, and `python -c "import cv2; cv2.FaceDetectorYN"` works with OpenCV 5.0 or newer
  - blocking: `ruff check src tests` passes
  - blocking: `pytest` passes with no keys set and every outbound connection refused; a test that connects to `1.1.1.1:443` fails at once with `NetworkRefused`, and a `loopback`-marked test may reach `127.0.0.1`
  - blocking: `pytest tests/test_setup.py -v` names each case, all passing (the form of a card's test command, `pytest tests/acceptance/test_<slug>_*.py`)
  - blocking: `pytest` never runs a test marked `live`
  - blocking: `portraits --help` and `python -m portraits --help` list `sync`, `survey`, `run`, `trial` (with `--examples`), `deliver`, `poll`, `status` and `doctor` (with `--network`), and no other command; a command with no module in `cli/commands/` yet prints "not built yet" and exits 1, and with `--json` prints `{"ok": false, …, "error": {"code": "not_built", …}}`
  - blocking: `load_commands()` picks up a new module that defines `COMMAND` without any other file being edited (tested with a stand-in package)
  - blocking: with `--json`, a stand-in command's answer is one JSON object on stdout and its log lines are on stderr; a command that raises prints `{"ok": false, …}` naming the error's type, without a traceback, and exits 1
- Test data: none
- Side effects: none
- Parkable: no
- Size: S
- Stop if: the test setup can't refuse outbound connections in every test file


### F-51: Settings and secrets
- Phase: 1
- Goal: Committed, checked settings, and secrets read from the workstation's secrets file. Main example: recipe 0.5.0's settings load, the secrets file `/etc/portraits/env` (root:portraits, 640) is read, and start-up goes ahead. Failure example: a setting of the wrong type, or a recipe change without a new `RECIPE_VERSION`, stops start-up and names it; a secret's value never appears in any output. It creates, in `src/portraits/config.py`:
  - `RECIPE_VERSION` (`"0.5.0"`) and `SETTINGS` (frozen; the recipe block holds the prototype's `SETTINGS` and `BOX_LANDMARKS` under their own snake_case names);
  - `load_settings(overrides: dict | None = None, local_file: Path | None = None) -> Settings`, which applies the workstation's local settings file (`PORTRAITS_LOCAL_SETTINGS` or `/etc/portraits/local.toml`, read with `tomllib`; only the keys settings allow it to change: the paths, the model files and endpoints, the library's API address `library.api_base`, the providers and whether the cloud fallback is on, `models.cloud.enabled`, never the recipe), then checks every value and raises `ConfigError` naming the setting;
  - `read_env(path: Path | None = None, environ: Mapping | None = None) -> Env`: reads `KEY=value` lines (systemd `EnvironmentFile` form, `#` comments) from `PORTRAITS_ENV_FILE` or `/etc/portraits/env`; the secrets are `GITHUB_TOKEN` (O-9), `LIBRARY_PORTRAITS_KEY` (O-11) and, optional, `OPENROUTER_API_KEY` (O-4); also `USER_AGENT_CONTACT` (O-10) and, optional, `LIBRARY_API_URL` (overrides `library.api_base`), which aren't secrets. `Env`'s `repr` and `str` show only which secrets are present;
  - `paths(settings, environ) -> Paths` (`db` `/fast/db/portraits/portraits.db`, `archive_root` `/archive/portraits`, `work_dir` `/scratch/portraits-work`, each overridable by `PORTRAITS_DB`, `PORTRAITS_ARCHIVE` and `PORTRAITS_WORK`);
  - `recipe_hash(recipe: Mapping) -> str` (SHA-256 of the recipe block as canonical JSON) and `RECIPE_HASHES` (version → hash).
- Covers: IN-10, IN-11, STY-05
- Defers: PIP-09 (the family rule is checked here at start-up, and again at call time in F-17), RUN-13 (the install itself: the workstation's hand-off and F-27), PIP-24 and PIP-25 (the settings name the models; F-17, F-56 and F-19 use them)
- Depends on: F-01
- Owner input: none
- Owns: `src/portraits/config.py`
- Reads: `brain/spec/requirements.md` IN-10, IN-11, STY-05, PIP-09, PIP-13, PIP-24, PIP-25, RUN-04, RUN-13, RUN-15, SRC-01, SRC-09; `brain/spec/architecture.md` (Settings, Secrets); `prototype/recipe.py` (`SETTINGS`, `BOX_LANDMARKS`)
- Checks:
  - blocking: F-51 the recipe settings equal recipe 0.5.0's values in `prototype/recipe.py`, including `drift_box_inset` and the box landmarks
  - blocking: F-51 the other settings hold: the models for each role (the local endpoint's address on loopback, the check model and its fallback, the draft check's alternate `models.steps.draft_check.alternate`, each step's `models.steps.<step>.route` (`local` or `cloud`), the ComfyUI address, `restore.edit_fallback.damage_threshold`, the optional cloud models and prices, and `models.cloud.enabled`, off by default); the restore settings (the upscaler's and the matting model's ONNX files under `/fast/models/portraits/`, with optional SHA-256s, the upscaler's scale factor, tile size and overlap, the upscaler's largest input, BiRefNet's input size and normalisation, the onnxruntime providers, the scratch clean-up's limits); the budgets (the first pass's $100, then $10 a night and $30 a month, $2 per teacher per run, the trial's $27 and $3, the side-by-side's $10) and the worker card's nightly time budget, `worker_card.max_minutes_per_night` (240); the schedule's hour; the sources, their pacing and the allowed hosts; the library's API address and the library-pipeline repo's owner and name; plus `check_page_rgb`, `max_model_image_px`, `preview_px`, `max_working_px`, `max_decode_megapixels`, `min_spread_years` and `max_candidates_per_teacher`
  - blocking: F-51 an invalid setting (wrong type, missing value, an unknown source host, a model endpoint that isn't on loopback) raises `ConfigError` naming it
  - blocking: F-51 changing a recipe value without a new `RECIPE_VERSION` fails, by the recipe block's hash in `RECIPE_HASHES`
  - blocking: F-51 the family rule (PIP-09): while a generative edit model is in use (the edit fallback or the cloud image model), `models.steps.draft_check.alternate` must name a model of another family (Gemma 4 31B against Qwen-Image-Edit), or start-up is refused, naming both; the non-generative steps (Real-ESRGAN, BiRefNet) have no family
  - blocking: F-51 a missing secret is reported by name only, and no fake secret's value appears in `repr(env)`, `str(env)`, an error message or a log line
  - blocking: F-51 `models.cloud.enabled` switched on without `OPENROUTER_API_KEY` raises `ConfigError` naming the variable; switched off, a missing key is fine
  - blocking: F-51 a secrets file readable by other users (any of mode `0o007` set) is refused, naming the file but not its contents; a missing file gives an `Env` with no secrets, and the commands that need one say which
  - blocking: F-51 `USER_AGENT_CONTACT` fills the User-Agent. Without it, tests use a placeholder, and outside tests calls to the sources are refused, naming the missing variable
  - blocking: F-51 `PORTRAITS_DB`, `PORTRAITS_ARCHIVE` and `PORTRAITS_WORK` override the three paths; without them, the paths are the install's
  - blocking: F-51 the local settings file changes the keys it may change (a model file's path, the library's API address); a recipe value or a budget in it raises `ConfigError` naming the key; a missing file changes nothing
- Test data: valid and invalid settings, and secrets files written in the tests
- Side effects: none
- Parkable: no
- Size: S
- Rulings: 2026-12-09: `restore.edit_fallback.enabled` may be set in the local settings file; `worker_card.max_minutes_per_night` is a budget and may not.
- Stop if: the requirements name no alternate check model of another family for drafts made by the edit fallback (the ruling: Gemma 4 31B, `models.steps.draft_check.alternate`)


### F-04: SQLite records, queue and step cache
- Phase: 1
- Goal: The records in one SQLite file (WAL) through `sqlite3` and plain SQL migrations, a job queue that survives crashes, a cache of the costly steps' results, a nightly copy of the database, and the context every pipeline function takes. Main example: the migrations run from empty and every table records and reads back. Failure example: a job whose worker stops is claimed again and resumes at its last finished step. It creates:
  - `src/portraits/db/schema/0001_init.sql`, with the tables below;
  - in `src/portraits/db/store.py`: `open_db(path) -> sqlite3.Connection` (WAL, foreign keys on, a busy timeout, rows by name), `migrate(conn)` (applies each `db/schema/NNNN_*.sql` once, in order, recorded in `schema_migrations`), `open_test_db(path=None)` (migrated; in memory, or a file when a test needs two connections) for every later card's tests, and `backup_db(conn, dest)` (SQLite's backup API: a consistent copy while others write, for the nightly copy into `/archive/portraits/System/`, RUN-16);
  - in `src/portraits/db/queue.py`: `enqueue(conn, kind, params, priority=0) -> int`, `claim(conn, worker) -> Job | None` (highest priority first, then oldest, under `BEGIN IMMEDIATE`), `heartbeat`, `set_step(conn, job_id, step)`, `finish`, `fail` and `reclaim_stale(conn, now, timeout_s)`;
  - in `src/portraits/db/cache.py`: `cache_key(images, step, model, prompt_version, note, attempt) -> str` (images as bytes or SHA-256s, in order), `get_cached(conn, key)` and `put_cached(conn, key, value)`;
  - in `src/portraits/context.py`: `Ctx` (`db`, `env`, `settings`, `paths`, `clock`, `log`, and the ports `http`, `models` and `store`, declared as small protocols: `HttpPort` with `get`, `get_json` and `post_json`; `ModelPort` with `call`; `StorePort` with `put`, `get`, `exists` and `check`), which F-06, F-17 and F-37 implement; `SystemClock` and `FakeClock(now)` (with `advance(seconds)`, and `sleep` that advances); and `make_test_ctx(**parts) -> Ctx` (a migrated in-memory database, a fake clock, a silent log, settings with the test's paths, an `Env` with the placeholder contact, and ports that refuse every call unless the test passes its own).
- Covers: RUN-03
- Defers: RUN-04 (the spend and time ledger is stored here; budgets in F-17, the first pass in F-25), RUN-16 (the nightly copy is run by F-25; snapshots and the backup pool are the workstation's), PIP-12 (set-asides used in F-23), IN-08 (applied once in F-45), OUT-15 (packages recorded in F-58), TRI-09 (the trial's tables, used by the trial card)
- Depends on: F-01, F-51
- Owner input: none
- Owns: `src/portraits/db/schema/0001_init.sql`, `src/portraits/db/store.py`, `src/portraits/db/queue.py`, `src/portraits/db/cache.py`, `src/portraits/context.py`
- Reads: `brain/topics/T-07-records.md` (with its additions); `brain/spec/architecture.md` (Database); `brain/spec/requirements.md` RUN-03, RUN-04, RUN-15, RUN-16, OUT-15, OUT-16, TRI-09
- Checks:
  - blocking: F-04 the migrations run from empty, and every table records and reads back: `teachers`, `candidates`, `photographs`, `portraits`, `files`, `portrait_events`, `library_decisions`, `requests`, `changes`, `runs`, `spend`, `jobs`, `step_cache`, `packages`, `trial_runs`, `trial_items` and `app_settings`, each with the fields in `brain/topics/T-07-records.md` and its additions (the teacher's `lcnaf_id`, `ids_from`, `dates_from`, `key_works` and `suggestion`); `spend` has, per line, its run, teacher, step, model, where it ran (`local` or `cloud`), its cost in dollars (0 for local), its seconds on the worker card, its budget (`trial`, `trial_examples`, `first_pass`, `regular`) and whether it's estimated; `packages` has the package name, portrait, when it was made and what it supersedes; `library_decisions` and `requests` keep the library's own item id, unique
  - blocking: F-04 `migrate` run a second time changes nothing, and `schema_migrations` lists each file once
  - blocking: F-04 a file database opens in WAL mode with foreign keys on
  - blocking: F-04 two workers claiming at once, on two connections to one file database, never get the same job
  - blocking: F-04 a job queued with a higher priority is claimed before older ones
  - blocking: F-04 a job whose worker stops heartbeating is claimed again after the timeout, and resumes at its last finished step
  - blocking: F-04 the step cache hits for the same key, and misses when any image's SHA-256, the step, the model, the prompt version, the note or the attempt changes; a remake (attempt 1) and a `try_again` without a note both miss; changing `RECIPE_VERSION` alone still hits
  - blocking: F-04 `backup_db` writes a copy that opens and holds the same rows, while another connection keeps writing
  - blocking: F-04 `make_test_ctx()` gives a context on a migrated database with a fake clock, whose `http`, `models` and `store` refuse every call unless the test passes its own
  - blocking: F-04 no migration file drops, renames or rewrites a table or column (the database is kept from the first install on)
- Test data: none (the helpers are product code that later cards' tests reuse)
- Side effects: none
- Parkable: no
- Size: M
- Rulings: 2026-12-09: `open_db` connects with `check_same_thread=False`; a connection may move between threads but is never used by two at once. Queue writes need a running job and an optional matching worker.


### F-37: The archive file store
- Phase: 1
- Goal: Store and fetch the tool's files on the archive drive, under one root folder (`/archive/portraits/`, from settings, holding `portraits/`, `Outgoing/`, `Shipping/`, `trial/` and `System/`), in OUT-12's layout, with atomic writes and nothing ever deleted. Main example: a file put at `portraits/charles-fillmore/charles-fillmore-1/white-1000.png` reads back with the same bytes and SHA-256. Failure example: a path outside the layout, or an id containing `/` or `..`, is refused before anything touches the disk. It creates, in `src/portraits/files.py`:
  - `ArchiveStore(root: Path)`, with `put(rel_path, data: bytes) -> FileFacts` (`sha256`, `bytes`; written to a temporary file in the same folder, flushed, then renamed), `get(rel_path) -> bytes`, `exists(rel_path) -> bool`, `path(rel_path) -> Path` and `check()` (writes and reads `System/.check`, for `doctor`); and the errors `LayoutError`, `WriteOnceError` and `PackageSealedError`;
  - the layout helpers `portrait_path(teacher_id, portrait_id, file)`, `record_path(teacher_id, portrait_id)` (its `record.json`), `trial_path(trial_run_id, file)`, `outgoing_path(teacher_id, package, file)`, `answer_path(item_id)` (`Outgoing/_answers/<item_id>.json`) and `system_path(file)`.
- Covers: OUT-12
- Defers: OUT-15 (packages made in F-58; shipped by the workstation's ship account), OUT-11 (the files written in F-24), RUN-16 (snapshots, the backup pool and the off-site copy are the workstation's; the database copy runs in F-25)
- Depends on: F-01, F-51
- Owner input: none
- Owns: `src/portraits/files.py`
- Reads: `brain/spec/requirements.md` OUT-11, OUT-12, OUT-15, RUN-13, RUN-16; `brain/spec/architecture.md` (Files); `brain/contracts/portraits-package.schema.json` (the package and item id patterns)
- Checks:
  - blocking: F-37 putting and getting a file round-trips its bytes, and `put` returns its SHA-256 and size
  - blocking: F-37 paths follow `portraits/<teacher_id>/<portrait_id>/<file>`, `trial/<trial_run_id>/<file>`, `Outgoing/<teacher_id>/<package>/<file>`, `Outgoing/_answers/<item_id>.json` or `System/<file>` (the store never writes under `Shipping/`, which the workstation's ship account keeps), with ids matching the contract's patterns (`^[a-z0-9]+(-[a-z0-9]+)*$` for teachers, a package name `<portrait_id>-v<N>` (N = 1, 2, …), the outbox's item id pattern); any other path, an absolute path, or an id with `/`, `..` or other path characters raises `LayoutError` before any file is touched
  - blocking: F-37 a symbolic link inside the root that points outside it is refused
  - blocking: F-37 a write that fails part-way (simulated after the temporary file is written) leaves no file at the final path and no temporary file behind
  - blocking: F-37 files are written once: a second `put` to an existing path raises `WriteOnceError`, except `record.json` and files under `System/`, which are replaced atomically
  - blocking: F-37 once a package folder holds `manifest.json`, any further `put` into it raises `PackageSealedError` (packages are never changed, OUT-15)
  - blocking: F-37 a root folder that doesn't exist raises, naming it (the install makes it); the folders under it are made as needed
  - blocking: F-37 `check()` writes and reads `System/.check`, and nothing else
  - blocking: F-37 the store has no delete method
- Test data: small files, made in the tests, under a temporary root
- Side effects: none
- Parkable: no
- Size: S
- Rulings: 2026-12-09: a portrait id must start with its teacher id, checked by the path helpers.


### F-03: The delivery package contract in code
- Phase: 1
- Goal: The tool's documents for the library follow their contracts exactly, and one product helper checks any document, or a whole package folder, against them, giving the same verdicts as `brain/contracts/check_contracts.py`. Main example: every sample in `portraits-package.sample.json` (packages and answers) and `portraits-outbox.sample.json` validates. Failure example: a manifest whose `contract` isn't `"nexus portraits package 1"`, or a package folder whose `white-1000.png` doesn't match its listed SHA-256, is refused, naming the field or the file. It creates:
  - `src/portraits/contracts/`: byte-for-byte copies of `brain/contracts/portraits-package.schema.json`, `portraits-package.sample.json`, `portraits-outbox.schema.json` and `portraits-outbox.sample.json`;
  - in `src/portraits/delivery/contract.py`: `check_against_contract(kind, doc) -> list[str]`, where `kind` is `"manifest"` (a package's `manifest.json`, "nexus portraits package 1"), `"answer"` (the package schema's `$defs/answer`, "nexus portraits answer 1"), `"outbox"` (one page of the library's outbox, "nexus portraits outbox 1") or `"error"` (the outbox schema's `$defs/error`); an empty list means valid. It uses `jsonschema`'s draft 2020-12 validator, each schema compiled once, with the `date-time` and `uri` format checks and the cross-field rules `check_contracts.py` applies (roles and names once each, `portrait_id` of the teacher, `package` as `<portrait_id>-v<N>`, `supersedes` naming an earlier version of the same portrait, the originals' and adaptations' licences and credits, `enhanced.png` present exactly when an enhance route was used, outbox items oldest first with `next_cursor` the last one's). And `validate_package_folder(path) -> list[str]`: the folder holds `manifest.json`, valid as a `manifest`; the folder's name equals the manifest's `package`, and its parent folder is the teacher's id; every listed file is present with the listed size and SHA-256; and there are no other files.
- Covers: OUT-10, AC-02
- Defers: OUT-15 (packages made: F-58), OUT-16 (the outbox polled and applied: F-45), OUT-02 (the record's content: F-24)
- Depends on: F-01
- Owner input: none
- Owns: `src/portraits/delivery/contract.py`, `src/portraits/contracts/` (its JSON files; F-01 makes its `__init__.py`)
- Reads: `brain/contracts/README.md`, `brain/contracts/portraits-package.md`, `brain/contracts/portraits-package.schema.json`, `brain/contracts/portraits-package.sample.json`, `brain/contracts/portraits-outbox.schema.json`, `brain/contracts/portraits-outbox.sample.json`, `brain/contracts/check_contracts.py`; `brain/spec/requirements.md` OUT-02, OUT-10, OUT-11, OUT-15, OUT-16, IN-06, IN-07
- Checks:
  - blocking: F-03 every sample (the packages, the answers, the outbox page and its items' kinds, as many as `check_contracts.py` counts) validates with `check_against_contract`
  - blocking: F-03 every payload in `check_contracts.py`'s `REFUSED` (loaded from that file by the test author, or copied to `tests/fixtures/f03/`) is refused under its own kind, with a problem naming the field or the rule; among them a manifest whose `contract` is another string, an unknown field, a `package` that isn't `<portrait_id>-v<N>`, a `supersedes` that doesn't name an earlier version, an adaptation whose credit doesn't end "adapted from: …", and a refused answer without its reason
  - blocking: F-03 the copies in `src/portraits/contracts/` are byte-for-byte the same as their originals in `brain/contracts/`
  - blocking: F-03 a package folder built from the first sample (files written so their bytes, sizes and SHA-256s match the manifest) passes `validate_package_folder`; a missing file, a wrong SHA-256, a wrong size, an extra file, a folder name that differs from `package`, a parent folder that isn't the teacher's id, and a missing `manifest.json` each fail, naming the problem
  - blocking: F-03 each schema is compiled once, however many documents are checked
- Test data: the contracts' own samples and `check_contracts.py`'s refused payloads; package folders built in the tests
- Side effects: none
- Parkable: no
- Size: S
- Stop if: a sample fails its own schema, or the counts differ from `check_contracts.py`'s (a contract error: ask, never edit the contract)


### F-53: Phase 1 gate
- Phase: 1
- Goal: Prove it: the foundations hold together offline (settings, the database and queue, the archive store and the package contract), with no secret anywhere. This is Phase 1's gate card; the verifier adds its tests here. It creates nothing: it's a gate.
- Covers: none
- Defers: none
- Depends on: F-03, F-04, F-37
- Owner input: none
- Owns: none
- Reads: `brain/plan/build-plan.md` §4–5
- Checks:
  - blocking: `pytest` (the full suite) and `ruff check src tests`
  - blocking: F-53 in one test, on a temporary folder: settings load, a file database migrates, a job is queued, claimed and finished, a file is put and read in the archive store, the database is copied into `System/` with `backup_db`, and a sample package folder validates
  - blocking: F-53 a scan of the repo and of the suite's output finds none of the fake secrets
- Test data: none
- Side effects: none
- Parkable: no
- Size: S


---

## Phase 2: Teachers and sources

### F-02: Authors list reader and row checks
- Phase: 2
- Goal: Read library-pipeline's `authors.csv`, keep the active rows, read their dates and optional ids, and report bad rows by number while the rest load. Main example: a 12-row fixture yields exactly its active rows, with aliases split on `;`. Failure example: a row whose death year comes before its birth year is reported with its row number, and the other rows load. It creates, in `src/portraits/teachers/authors.py`: `parse_authors(csv_text: str) -> AuthorsRead` (`rows: list[AuthorRow]`, `problems: list[RowProblem]`), which raises `AuthorsFileError` for a whole-file refusal, and `parse_dates(text: str) -> tuple[int | None, int | None] | None` (born, died; `None` when unreadable).
- Covers: IN-01, IN-02, IN-03, IN-05
- Defers: IN-12 (read through GitHub and turned into teachers: F-31), AC-01 (the whole sync: F-31, F-26)
- Depends on: F-01
- Owner input: none
- Owns: `src/portraits/teachers/authors.py`
- Reads: `brain/spec/requirements.md` IN-01..IN-05, IN-12; `brain/decisions.md` D-45, D-60
- Checks:
  - blocking: F-02 a fixture with the real file's header and 12 rows (active, proposed and excluded; dates `1854-1948`, `d. 1925`, `b. 1870`, blank and unreadable) yields exactly the active rows, with aliases split on `;`
  - blocking: F-02 each row problem is reported with its row number while the other rows load: a missing name, an unreadable date, death before birth, a lifespan over 120 years, a future year, a malformed `wikidata_qid` or `lcnaf_id`
  - blocking: F-02 a file without the optional `wikidata_qid` and `lcnaf_id` columns reads as before; with them, good ids (`^Q[1-9][0-9]*$`, `^n[a-z]?[0-9]+$`) are read
  - blocking: F-02 `key_works` is split into titles, without their bracketed years and edition notes
  - blocking: F-02 a whole-file refusal (not UTF-8, no header, no `name`, `status` or `dates` column, no active rows) raises `AuthorsFileError` naming the reason
  - blocking: F-02 changing a row's stream or tier changes only its `notes`
- Test data: about eight small CSV fixtures, one with the real file's header
- Side effects: none
- Parkable: no
- Size: S


### F-06: Outbound client
- Phase: 2
- Goal: One HTTP client for every outbound call, with SRC-01's allowlist, an identifying User-Agent, per-source pacing, retries, a cache, and recording and replay for tests. Main example: a GET to `www.wikidata.org` carries the User-Agent, and a second identical GET is served from the cache. Failure example: a request to `example.com`, or to loopback on a port that isn't a model endpoint's, fails before leaving the process, naming the host. It creates:
  - in `src/portraits/net/client.py`: `make_http_client(settings, env, *, mode="live", fixture_dir=None, transport=None, clock=None, cache_dir=None) -> HttpClient` (`mode`: `live`, `record` or `replay`; `transport`: an `httpx` transport, so tests pass `httpx.MockTransport`; the cache under the work folder's `http-cache/` by default), with `get(url, *, headers=None) -> Response` (`url`, `status`, `headers`, `body: bytes`), `get_json(url)` and `post_json(url, body, *, headers=None)` (for the model endpoints and the cloud fallback; never cached, never retried once sent); and the errors `HostNotAllowedError`, `NoRecordingError` and `TooManyRedirectsError`;
  - `src/portraits/net/record.py`: `python -m portraits.net.record F-NN` fetches the URLs listed in `tests/fixtures/fNN/record.json` through the client in record mode, with `USER_AGENT_CONTACT` (O-10) from the environment, and saves each response in `tests/fixtures/fNN/recorded/`.
- Covers: SRC-01, SRC-09, SRC-10, RUN-06, AC-06
- Defers: none
- Depends on: F-01, F-51
- Owner input: none
- Owns: `src/portraits/net/client.py`, `src/portraits/net/record.py`
- Reads: `brain/spec/requirements.md` SRC-01, SRC-09, SRC-10, RUN-06, RUN-13; `brain/spec/sources.md` (each source's limits); `brain/spec/architecture.md` (HTTP out)
- Checks:
  - blocking: F-06 a request to a host outside the allowlist fails before leaving the process, naming it. The allowlist is SRC-01's: `www.wikidata.org`, `commons.wikimedia.org`, `upload.wikimedia.org`, `www.loc.gov`, `loc.gov`, `tile.loc.gov`, `id.loc.gov`, `api.wellcomecollection.org`, `iiif.wellcomecollection.org`, `api.github.com`, the library's API host (from settings), `openrouter.ai` only while the cloud fallback is switched on, and loopback only at the local model endpoints' own host and port (from settings)
  - blocking: F-06 redirects are followed by hand: one to an allowed host is followed (up to 5), one to any other host is refused, naming it, and a sixth raises `TooManyRedirectsError`
  - blocking: F-06 every request carries the User-Agent from settings: name, version and contact
  - blocking: F-06 on a fake clock, LoC calls are spaced evenly, one every 3 seconds (30 take at least 87 seconds), and Wikimedia and Wellcome calls are made one at a time, even from two threads
  - blocking: F-06 a 429, a 503 and an HTML CAPTCHA page each back off and retry up to the limit (a `Retry-After` is honoured); a 404 isn't retried
  - blocking: F-06 a second identical GET within the source's cache lifetime is served from the cache, and `post_json` is never cached or retried after sending
  - blocking: F-06 in replay mode, recorded responses are served with no network, matched on the normalised URL (scheme and host in lower case, query parameters sorted); a request with no recording raises `NoRecordingError` naming the URL
  - blocking: F-06 in record mode, each response is saved with its URL, status, headers and body, and replay serves it back unchanged; no saved file holds an `Authorization` header or a token
- Test data: a fake transport and clock; a CAPTCHA page sample
- Side effects: none
- Parkable: no
- Size: M


### F-08: Wikidata: fetch, check, find ids
- Phase: 2
- Goal: Read a teacher's Wikidata item, check a given id, and search for a missing one as SRC-06 allows. Main example: Charles Fillmore's id returns his P18 file, 1854 and 1948, and his LoC name id. Failure example: an id that isn't a human, or whose years disagree with the teacher's, is refused with the reason. It creates, in `src/portraits/sources/wikidata.py`: `fetch_person(client, qid) -> WikidataPerson`, `check_id(client, qid, teacher) -> IdCheck` (accepted, or refused with a reason) and `search_people(client, teacher) -> list[WikidataPerson]`, where `WikidataPerson` holds the id, labels, aliases, birth and death years, P18 file name, LoC name id (P244) and works.
- Covers: SRC-03, SRC-06
- Defers: IN-13 (agreement with the LoC name authority: F-35), IN-04 (eligibility, set at sync: F-31)
- Depends on: F-06
- Owner input: none
- Owns: `src/portraits/sources/wikidata.py`
- Reads: `brain/spec/requirements.md` SRC-03, SRC-06, IN-04, IN-13; `brain/spec/sources.md` (Wikidata)
- Checks:
  - blocking: F-08 a good id returns its P18 file name, birth and death years, labels and aliases, and its LoC name id (P244) when present
  - blocking: F-08 an id that isn't a human, or whose years disagree with the teacher's, is refused with the reason
  - blocking: F-08 the search finds humans whose label or alias matches the teacher's name or an alias (normalised) and who have both years on Wikidata; any years the teacher already has must match
  - blocking: F-08 each person found comes with their id, years, LoC name id and works (P800, and items whose author P50 is them, found with `haswbstatement:P50=<Q-id>` in Wikidata's own search on `www.wikidata.org`, never the query service)
  - blocking: F-08 no match, or a year mismatch, returns nothing; several people are all returned, for F-35 to tell apart
- Test data: record: `python -m portraits.net.record F-08` (needs O-10), fetching what `tests/fixtures/f08/record.json` lists: about six real teachers and the edge cases
- Side effects: network (the recording only)
- Parkable: no
- Size: S


### F-31: Teacher sync through GitHub
- Phase: 2
- Goal: Sync the active authors from the private library-pipeline repo into the database, with stable teacher ids, by command. Main example: a GitHub contents response holding a fixture `authors.csv` syncs to the expected teachers, and a second sync changes nothing. Failure example: a broken file leaves the existing teachers exactly as they were. It creates: `fetch_authors_csv(client, token, settings) -> tuple[str, str]` (the text and the commit it was read at) in `src/portraits/teachers/github.py`; `sync_teachers(conn, csv_text, *, client, commit, now) -> SyncReport` in `src/portraits/teachers/sync.py`; and the command `portraits sync [--json]` in `src/portraits/cli/commands/sync.py`, which reads `GITHUB_TOKEN` from the secrets file and prints the report (added, renamed, left the list, unchanged, row problems, refused ids).
- Covers: IN-01, IN-03, IN-04, IN-12
- Defers: AC-01 (the whole chain: F-26), RUN-08 (nightly, through the run: F-25), the live read of the real `authors.csv` (F-27)
- Depends on: F-02, F-04, F-06, F-08
- Owner input: none
- Owns: `src/portraits/teachers/github.py`, `src/portraits/teachers/sync.py`, `src/portraits/cli/commands/sync.py`
- Reads: `brain/spec/requirements.md` IN-01..IN-05, IN-12, SRC-06; `brain/decisions.md` D-45, D-60; `brain/spec/architecture.md` (Secrets)
- Checks:
  - blocking: F-31 a GitHub contents response (GitHub's own format) syncs to the expected teachers, with the commit stored on each row read
  - blocking: F-31 a second sync with the same file changes nothing: no new rows, no changed fields, no `portrait_events`
  - blocking: F-31 a renamed author keeps their `teacher_id`, matched by id, then by normalised name, then by a shared name or alias with compatible years; inserting a row above it changes nothing
  - blocking: F-31 a clashing slug gets `-2` and is reported
  - blocking: F-31 an author no longer active gets `on_list = false`, and their portraits are untouched
  - blocking: F-31 ids from the optional columns are stored with `ids_from = list` and checked with F-08 (SRC-06a); one that fails is refused for that row, with its reason
  - blocking: F-31 each teacher's eligibility (IN-04) is set: `qid`, `lcnaf_or_years` or `none`
  - blocking: F-31 a broken file (F-02's whole-file refusals) leaves the existing teachers exactly as they were, and the command exits 1 naming the reason
  - blocking: F-31 the only GitHub call is a GET of `collection/authors.csv` in the library-pipeline repo named in settings, with the token as its `Authorization`; the module has no write call
  - blocking: F-31 `portraits sync --json` prints the report as one JSON object; without `GITHUB_TOKEN` it exits 1 naming the variable
- Test data: a GitHub contents response in GitHub's own format, with a fixture CSV (made by hand; no recording needed)
- Side effects: none
- Parkable: no
- Size: M
- Rulings: 2026-12-09: Owns widens to the migration `src/portraits/db/schema/0003_f31_teacher_notes.sql` (adds `teachers.notes`, IN-01); an author with a row problem stays on the list; Wikidata ids match only when accepted.


### F-07: Licence classifier and credit lines
- Phase: 2
- Goal: Map any Commons, LoC or Wellcome rights statement to tier 1, tier 2, held or refused, and build each file's licence and credit line. Main example: "No known restrictions on publication" is tier 1. Failure example: CC BY-NC is refused, and CC BY-SA 1.0 is held before anything is spent. It creates: `classify_licence(evidence: RightsEvidence) -> LicenceVerdict` (tier 1 or 2, or `held` or `refused` with a reason and the raw text) and `adaptation_licence(verdict)` in `src/portraits/sources/licences.py`; `original_credit(record)` and `adaptation_credit(record, file_kind)` in `src/portraits/sources/credits.py`.
- Covers: SRC-02, SRC-11
- Defers: none
- Depends on: F-06
- Owner input: none
- Owns: `src/portraits/sources/licences.py`, `src/portraits/sources/credits.py`
- Reads: `brain/spec/requirements.md` SRC-02, SRC-08, SRC-11; `brain/spec/sources.md` (Rights, per kind of evidence)
- Checks:
  - blocking: F-07 public-domain marks, CC0, "No known restrictions on publication" and Wellcome's PDM classify as tier 1
  - blocking: F-07 CC BY in several versions, and CC BY-SA 2.0 and later, classify as tier 2
  - blocking: F-07 CC BY-SA 1.0 is `held`, with its reason, and never becomes a candidate
  - blocking: F-07 NC, ND, fair use, GFDL alone, "rights status not evaluated" and blank are refused
  - blocking: F-07 the 40 or more recorded strings each get their expected class
  - blocking: F-07 a dual-licensed file takes its most open allowed licence; an unknown string is refused, and its raw text is kept
  - blocking: F-07 adaptation licences follow SRC-11's table: CC0 1.0, CC BY 4.0, CC BY-SA 4.0
  - blocking: F-07 credit lines match SRC-11's formats, including its example and "Portrait by New Thought Nexus, adapted from: …"
- Test data: record: `python -m portraits.net.record F-07` (needs O-10), fetching the records listed in `tests/fixtures/f07/record.json`: about 40 real Commons, LoC and Wellcome records with their rights statements
- Side effects: network (the recording only)
- Parkable: no
- Size: S
- Rulings: 2026-12-09: negated or hedged public-domain statements are refused (not, no longer, never, non-, neither, cannot, any n't word, may be, possibly, probably, unlikely, "public domain: no").


### F-32: Rights log
- Phase: 2
- Goal: Keep one permanent row for every original considered, refusals included, with its evidence, verdict, match and credit, and export it as CSV. Main example: recording the same original twice keeps one row and adds to its history. Failure example: a candidate missing its credit line is refused, naming the field. It creates, in `src/portraits/sources/rights_log.py`: `record_original(conn, entry: RightsEntry) -> RightsRow`, `find_refusal(conn, source, source_id) -> RightsRow | None`, `list_held(conn) -> list[RightsRow]` and `export_rights_csv(conn) -> str`.
- Covers: SRC-08, SRC-12
- Defers: none
- Depends on: F-04, F-07
- Owner input: none
- Owns: `src/portraits/sources/rights_log.py`
- Reads: `brain/spec/requirements.md` SRC-02, SRC-08, SRC-12; `brain/topics/T-07-records.md` (Candidate); `brain/decisions.md` D-14
- Checks:
  - blocking: F-32 recording the same original twice keeps one row, keyed by source and source id (and its SHA-256 once downloaded), and adds to its history
  - blocking: F-32 a refused original keeps its reason, and `find_refusal` finds it, so a later run doesn't research it
  - blocking: F-32 a `held` original keeps its verdict and appears in `list_held`
  - blocking: F-32 a candidate missing its source, item link, licence or credit line is refused, naming the field (SRC-08)
  - blocking: F-32 the CSV export has every SRC-08 and SRC-12 field, with the raw record kept beside it
- Test data: records from F-07's fixtures (`tests/fixtures/f07/`, read-only)
- Side effects: none
- Parkable: no
- Size: S
- Rulings: 2026-12-09: Owns widens to the migration `src/portraits/db/schema/0002_f32_rights_fields.sql` (adds `candidates.medium` and `candidates.bytes`, SRC-08).


### F-09: Commons: P18 and depicts
- Phase: 2
- Goal: Turn a teacher's P18 image and their depicts-tagged Commons files into candidates, with licence, author and credit, and start the registry every source joins. Main example: Charles Fillmore's P18 file becomes a `wikidata_p18` candidate with its licence, author, credit, size and file link. Failure example: a file that is only in the teacher's Commons category, not tagged as depicting them, is not a candidate. It creates:
  - `commons_candidates(client, teacher) -> list[FoundCandidate]` in `src/portraits/sources/commons.py` (`imageinfo` with `extmetadata`; search with `haswbstatement:P180=<Q-id>` in the file namespace);
  - in `src/portraits/sources/registry.py`: the `FoundCandidate` type, and `load_sources() -> list[RegisteredSource]`, which loads every module in `portraits.sources.registered`, each defining `SOURCE` with `name`, `hosts`, `find(client, teacher) -> list[FoundCandidate]` and `fetch_by_id(client, item_id) -> FoundCandidate | None` (one item a pasted link names, for `try_link`);
  - `src/portraits/sources/registered/commons.py`.
- Covers: SRC-03, SRC-08, AC-06
- Defers: SRC-05 (the LoC and Wellcome: F-10, F-34), SRC-12 (rights-log rows, written by the gatherer: F-11)
- Depends on: F-07, F-08
- Owner input: none
- Owns: `src/portraits/sources/commons.py`, `src/portraits/sources/registry.py`, `src/portraits/sources/registered/commons.py`
- Reads: `brain/spec/requirements.md` SRC-02, SRC-03, SRC-08, PIP-21; `brain/spec/sources.md` (Commons)
- Checks:
  - blocking: F-09 the P18 file becomes a `wikidata_p18` candidate with its licence, author, credit, size and file link
  - blocking: F-09 each depicts-tagged file becomes a `commons_p180` candidate; a file only in the teacher's category doesn't
  - blocking: F-09 non-image files (PDF, DjVu, audio) are skipped
  - blocking: F-09 each candidate records a preview link at the largest of Wikimedia's standard thumbnail widths not over 1,600 px, beside the full file link and the full width and height from `imageinfo`
  - blocking: F-09 a file with a refused licence comes back marked refused, with F-07's reason, never as a candidate
  - blocking: F-09 `load_sources()` returns every source in `portraits.sources.registered`, and a new module there is picked up without editing any other file
  - blocking: F-09 Commons' `fetch_by_id` reads one file by its title, with its licence classified
- Test data: record: `python -m portraits.net.record F-09` (needs O-10): two teachers, one with several depicts-tagged files
- Side effects: network (the recording only)
- Parkable: no
- Size: S


### F-10: Library of Congress pictures
- Phase: 2
- Goal: Find Prints & Photographs records that name the teacher with matching dates or their LoC name id, and turn them into candidates. Main example: a record headed `Fillmore, Charles, 1854-1948` becomes a candidate, with its rights advisory classified. Failure example: a record with the same name and other dates is not a candidate. It creates: `loc_candidates(client, teacher) -> list[FoundCandidate]` in `src/portraits/sources/loc.py` (loc.gov JSON, `fo=json`), and `src/portraits/sources/registered/loc.py`, which registers it.
- Covers: SRC-03, SRC-05, SRC-08, AC-06
- Defers: none
- Depends on: F-07, F-09, F-32
- Owner input: none
- Owns: `src/portraits/sources/loc.py`, `src/portraits/sources/registered/loc.py`
- Reads: `brain/spec/requirements.md` SRC-02, SRC-03, SRC-05, SRC-08, SRC-09, PIP-21; `brain/spec/sources.md` (Library of Congress)
- Checks:
  - blocking: F-10 a record whose name heading carries the teacher's LoC name id matches, and so does one headed like `Fillmore, Charles, 1854-1948` whose dates match
  - blocking: F-10 a near miss (the same name, other dates), an undated heading and a name only in the title don't match
  - blocking: F-10 the rights advisory is classified by F-07, and "rights status not evaluated" is refused
  - blocking: F-10 the largest image link is chosen, with its pixel size (from the IIIF `info.json` when the record lacks it), and a preview link at most 1,600 px (`full/!1600,1600/0/default.jpg`) is recorded
  - blocking: F-10 its requests go through F-06's client, paced to 20 a minute
  - blocking: F-10 `fetch_by_id` reads one item by its LoC id, with its rights advisory classified
- Test data: record: `python -m portraits.net.record F-10` (needs O-10): three teachers, plus near-miss and undated records
- Side effects: network (the recording only)
- Parkable: yes (no card lists F-10; the gatherer then runs without the LoC)
- Size: M


### F-34: Wellcome Collection
- Phase: 2
- Goal: Find Wellcome picture records whose contributor or subject is the teacher, by LoC name id or by name and dates, with clean licences. Main example: a record whose subject carries the teacher's LoC name id becomes a candidate, its PDM licence tier 1. Failure example: a CC BY-NC record comes back refused. It creates: `wellcome_candidates(client, teacher) -> list[FoundCandidate]` in `src/portraits/sources/wellcome.py` (the catalogue API, no key; images through IIIF), and `src/portraits/sources/registered/wellcome.py`, which registers it.
- Covers: SRC-03, SRC-05, SRC-08, AC-06
- Defers: none
- Depends on: F-07, F-09, F-32
- Owner input: none
- Owns: `src/portraits/sources/wellcome.py`, `src/portraits/sources/registered/wellcome.py`
- Reads: `brain/spec/requirements.md` SRC-02, SRC-03, SRC-05, SRC-08, PIP-21; `brain/spec/sources.md` (Wellcome Collection)
- Checks:
  - blocking: F-34 a record whose contributor or subject carries the teacher's LoC name id matches, and so does one with the name and matching dates
  - blocking: F-34 licences map through F-07: PDM and CC0 to tier 1, CC BY to tier 2, and CC BY-NC is refused
  - blocking: F-34 the IIIF links for the full size and for a preview at most 1,600 px (`/full/!1600,1600/0/default.jpg`) are recorded, with the full width and height from `info.json`
  - blocking: F-34 `fetch_by_id` reads one work by its Wellcome id, with its licence classified
- Test data: record: `python -m portraits.net.record F-34` (needs O-10): two teachers, one of them a mind-cure figure
- Side effects: network (the recording only)
- Parkable: yes
- Size: S
- Rulings: 2026-12-10: contributors (who made the picture) never count as matches, only subjects, as on the LoC (F-10).


### F-35: Finding missing dates and ids
- Phase: 2
- Goal: Fill a teacher's missing Wikidata id, LoC name id and dates only when Wikidata and the LoC name authority agree, and leave a suggestion for the owner otherwise. Main example: an undated teacher whose one Wikidata match links (P244) to a LoC name record with the same life dates gets both ids and the dates, marked as found by the tool. Failure example: when P244 points elsewhere, nothing is stored on the teacher's ids or dates, and a suggestion with its evidence is kept instead. It creates: `enrich_teacher(conn, client, teacher_id) -> EnrichResult` (stores what agrees, or a suggestion in the teacher's `suggestion` field: the columns of `authors.csv` plus the evidence) and `export_suggestions_csv(conn) -> str` (rows the owner can add to `authors.csv`; shown in nexus-ai by F-59) in `src/portraits/teachers/enrich.py`; `fetch_name(client, lcnaf_id)` and `search_names(client, name)` in `src/portraits/sources/loc_names.py` (id.loc.gov); and a step in `sync_teachers` that enriches each teacher still lacking an id or dates.
- Covers: IN-04, IN-13, SRC-06
- Defers: none (the suggestions are shown in nexus-ai by F-59, which shows an empty list without this card)
- Depends on: F-08, F-31
- Owner input: none
- Owns: `src/portraits/teachers/enrich.py`, `src/portraits/sources/loc_names.py`, `src/portraits/teachers/sync.py` (to add the enrichment step)
- Reads: `brain/spec/requirements.md` IN-04, IN-12, IN-13, SRC-06; `brain/topics/T-07-records.md` (Teacher); `brain/decisions.md` D-45
- Checks:
  - blocking: F-35 an undated teacher whose one Wikidata person links (P244) to a LoC name record with the same life dates gets the ids and dates, with `ids_from` and `dates_from` saying the tool found them
  - blocking: F-35 when two people share the name (the theologian and the linguist Charles J. Fillmore), the teacher's `key_works` pick out exactly one by a work title, and it's accepted; if they pick out none or both, nothing is stored and a suggestion is kept
  - blocking: F-35 a disagreement (P244 points elsewhere, or the years differ), or only one source with data, stores no id or date and keeps a suggestion with its evidence
  - blocking: F-35 a stored suggestion has `name`, `aliases`, `dates`, `wikidata_qid`, `lcnaf_id` and `evidence`, and `export_suggestions_csv` gives one row per suggestion in `authors.csv`'s columns
  - blocking: F-35 a teacher left with no id and no dates is marked skipped, saying what to add
  - blocking: F-35 the sync enriches only teachers still lacking an id or dates, and a second sync makes no request for teachers already settled
- Test data: record: `python -m portraits.net.record F-35` (needs O-10): Wikidata and id.loc.gov responses for agreeing (dated and undated), disagreeing, same-name and one-sided cases
- Side effects: network (the recording only)
- Parkable: yes (teachers without ids then stay skipped until the owner adds them)
- Size: M


### F-38: Coverage survey
- Phase: 2
- Goal: Search every active teacher on every registered source, without downloading or spending, and report coverage, so Smithsonian, the trial set and PIP-20's real pairs can be decided. Main example: five recorded teachers give the expected counts by source, rule and licence tier. Failure example: any file download or model call fails the check. It creates: `run_survey(conn, sources, teachers, *, client, now) -> SurveyReport` in `src/portraits/pipeline/survey.py`, which keeps the report as a `runs` row of kind `survey`; and the command `portraits survey [--teacher ID] [--json]` in `src/portraits/cli/commands/survey.py`.
- Covers: SRC-14
- Defers: TRI-02 (the trial set is picked from the survey's report by the trial card, from the real survey in Phase 6), PIP-20 (its thresholds are checked on the real pairs in Phase 6), the live survey on the workstation (F-27)
- Depends on: F-09, F-31
- Owner input: none
- Owns: `src/portraits/pipeline/survey.py`, `src/portraits/cli/commands/survey.py`
- Reads: `brain/spec/requirements.md` SRC-03, SRC-09, SRC-14, TRI-02, PIP-20; `brain/spec/sources.md`
- Checks:
  - blocking: F-38 on the recorded responses for five teachers, the report's counts by source, rule and licence tier match the expected counts
  - blocking: F-38 no file download, model call or portrait is made (the clients assert it)
  - blocking: F-38 the report lists the teachers with no candidate and, per teacher with two or more candidates, the pairs worth comparing (PIP-20)
  - blocking: F-38 the survey uses every source in F-09's registry, and runs without one that isn't registered (F-10 or F-34 parked)
  - blocking: F-38 the report is kept as a `runs` row of kind `survey`, and `portraits survey --teacher <id> --json` prints it as one JSON object
- Test data: record: `python -m portraits.net.record F-38` (needs O-10), the responses for five teachers from each registered source, listed in `tests/fixtures/f38/record.json`
- Side effects: network (the recording only)
- Parkable: no
- Size: M
- Stop if: the sources' limits would make a survey of every active teacher take longer than a night (estimated from the pacing in settings)


### F-61: Phase 2 cleanup
- Phase: 2
- Goal: Fix what Phase 2's reviews and gate found across cards. Main example: a held original (CC BY-SA 1.0) found by any source is kept in the rights log as `held`, with its reason, even though it has no credit, so `list_held` finds it and it can be looked at again; an allowed original with no credit is still refused (SRC-08). Failure example: a held original never turns into `refused` for a missing credit. Also: F-01's loopback test can't hang the suite when loopback is down (its stand-in server thread is a daemon with a timeout). It creates no new modules.
- Covers: SRC-02, SRC-08
- Defers: none
- Depends on: F-01, F-32
- Owner input: none
- Owns: `src/portraits/sources/rights_log.py`, `tests/test_setup.py`
- Reads: `brain/spec/requirements.md` SRC-02, SRC-08, SRC-12; `brain/rulings.md`
- Checks:
  - blocking: F-61 a held original with no credit is stored as `held` with its reason, and `list_held` returns it; `find_refusal` returns None for it
  - blocking: F-61 an allowed (tier 1 or tier 2) original with no credit is still stored as `refused`, naming the missing field
  - blocking: F-61 with loopback unavailable, F-01's loopback test fails within its time limit instead of hanging
- Test data: none
- Side effects: none
- Parkable: no
- Size: S

### F-54: Phase 2 gate
- Phase: 2
- Goal: Prove it: Phase 2's pieces work together offline, from the authors list to candidates in the rights log, and every recorded request went only to an allowed host. This is Phase 2's gate card; the verifier adds its tests here. It creates nothing: it's a gate.
- Covers: none
- Defers: none
- Depends on: F-32, F-38, F-61
- Owner input: none
- Owns: none
- Reads: `brain/spec/requirements.md` SRC-01, SRC-03, SRC-12; `brain/spec/sources.md`
- Checks:
  - blocking: `pytest` (the full suite) and `ruff check src tests`
  - blocking: F-54 a recorded teacher goes from a fixture `authors.csv`, through every registered source, to candidates and refusals in the rights log, offline
  - blocking: F-54 every request in every Phase 2 recording went to a host on SRC-01's list
  - report: F-54 which sources are registered (whether F-10 or F-34 was parked)
- Test data: the Phase 2 cards' recordings
- Side effects: none
- Parkable: no
- Size: S


---

## Phase 3: Imaging (the prototype moved into the package)

### F-39: Imaging foundations: the prototype moved into the package
- Phase: 3
- Goal: Move the prototype's image helpers into the package, tidied, so every imaging card builds on them, and prove each one still gives the prototype's results. Main example: each operation's output matches its reference in `prototype/parity/` within the tolerance in the reference's own `.json` beside it. Failure example: a CMYK JPEG decoded without conversion, or a module that imports from `prototype/`, fails the card. It creates:
  - in `src/portraits/imaging/io.py`: `decode_image(data: bytes) -> Picture` (RGB `uint8`, an optional alpha channel, an embedded ICC profile converted to sRGB, 16-bit reduced to 8-bit, CMYK converted; over `max_decode_megapixels` raises `ImageTooLargeError` before decoding), `encode_png(rgba) -> bytes` (8-bit RGBA), `grey(rgb) -> ndarray` (L = 0.299 R + 0.587 G + 0.114 B, float32 0–1, as `results.json` says), `viewing_copy(data: bytes) -> bytes` (a PNG at most 1,600 px on its long side, never enlarged, keeping a PNG's transparency; OUT-05) and `model_image(picture, max_px) -> bytes` (an 8-bit sRGB PNG for a model; PIP-22);
  - in `src/portraits/imaging/ops.py`, the prototype's exact calls, one function each: `gaussian_blur`, `bilateral_filter`, `log_spectrum`, `median_filter_15` (SciPy's `median_filter`, `mode="reflect"`, as the prototype), `maximum_filter_5`, `idft_roundtrip`, `warp_affine` (linear and cubic, border replicate), `find_transform_ecc` (with all seven of the prototype's arguments), `flow_input` and `optical_flow` (Farneback with the prototype's parameters), `distance_outside`, `component_areas` (connected components, areas sorted), `sift_ransac_inliers` (SIFT, 2,000 features at 600 px, ratio 0.75, `estimateAffinePartial2D` with RANSAC at 4 px) and `dhash` (64-bit difference hash);
  - in `src/portraits/imaging/yunet.py`: `run_yunet(rgb) -> list[YunetFace]` (YuNet's raw box `[x, y, w, h]`, five landmarks and score, through `cv2.FaceDetectorYN` with `models/face_detection_yunet_2023mar.onnx` and the prototype's thresholds), which checks the model file's SHA-256 against `models/README.md`'s before loading it.
- Covers: OUT-05, PIP-22
- Defers: PIP-04 (F-12), PIP-05 (F-13), PIP-06 (F-14), PIP-13 (F-30), PIP-20 (F-42)
- Depends on: F-01, F-51
- Owner input: none
- Owns: `src/portraits/imaging/io.py`, `src/portraits/imaging/ops.py`, `src/portraits/imaging/yunet.py`
- Reads: `prototype/README.md`; `prototype/recipe.py`, `prototype/common.py`, `prototype/same_photo.py`, `prototype/export_parity.py`; `prototype/parity/index.json` and `prototype/parity/results.json`; `models/README.md`; `brain/spec/requirements.md` OUT-05, PIP-22
- Checks:
  - blocking: F-39 each operation matches its reference in `prototype/parity/` within the tolerance in the reference's own `.json` (`index.json` lists the files and their calls), on both crops (Fillmore and Holmes): Gaussian blur, both bilateral filters, the log spectrum, the 15 × 15 median, the 5 × 5 maximum, the DFT round trip, both warps, Farneback flow (on `flow_in0` and `flow_in1`), and the distance transform
  - blocking: F-39 `find_transform_ecc` gives `results.json`'s `ecc` warp and correlation within its tolerance; `component_areas` on `synthetic/blobs.f32` gives exactly `[1, 12, 317, 546]`; `sift_ransac_inliers` gives `results.json`'s counts within 25%; `dhash` gives exactly `results.json`'s hashes on the three originals
  - blocking: F-39 `grey` of each `inputs/*.rgb.png`, cropped as `results.json`'s `crops` says, equals the matching `input.f32`
  - blocking: F-39 `run_yunet` on the three originals (`prototype/parity/inputs/`) matches `results.json`'s `yunet` within 1 px, with scores within 0.01; a model file whose SHA-256 differs is refused, naming it
  - blocking: F-39 `decode_image` reads JPEG, PNG with alpha, TIFF (8- and 16-bit) and WebP fixtures, and turns a CMYK JPEG and an image with an embedded ICC profile into sRGB; `encode_png` writes 8-bit RGBA; an alpha channel survives a round trip; an image over `max_decode_megapixels` raises `ImageTooLargeError` without being decoded
  - blocking: F-39 the viewing copy is a PNG at most 1,600 px on its long side, never enlarged (a 300 px original stays 300 px), and keeps a PNG original's transparency
  - blocking: F-39 a 16-bit TIFF and a CMYK JPEG each become, through `model_image`, an 8-bit sRGB PNG at most `max_model_image_px` on the long side and under 5 MB
  - blocking: F-39 no module under `src/portraits/` imports from `prototype/`
- Test data: the references in `prototype/parity/` (read in place, or copied by the test author to `tests/fixtures/f39/`); small JPEG, PNG, TIFF, WebP, CMYK and ICC-tagged images, made in the tests or committed small
- Side effects: none
- Parkable: no (everything in Phase 3 needs it)
- Size: M


### F-12: Face landmarks and crop
- Phase: 3
- Goal: Find the face box and five landmarks with YuNet, crop to STY-03's square by a similarity transform, and cut a working region out of a large original. Main example: on the owner's three originals, the box and landmarks match the prototype within 1 px. Failure example: a face narrower than `min_face_px` is reported as too small. It creates: `find_face(rgb, pre_box=None) -> FaceResult` (the box as `[x0, y0, x1, y1]`, five landmarks, the score, whether the landmarks came from the pre-check's box, and `too_small`) and `landmarks_from_box(box)` in `src/portraits/imaging/face.py`; `crop_transform(face, settings) -> ndarray` (2 × 3), `crop_square(image, transform, size)` and `working_region(image, transform, max_working_px) -> Region` (the crop's square plus 25% a side, reduced by area averaging, with its offset and scale) in `src/portraits/imaging/crop.py`.
- Covers: PIP-04, PIP-23, STY-03
- Defers: none
- Depends on: F-39
- Owner input: none
- Owns: `src/portraits/imaging/face.py`, `src/portraits/imaging/crop.py`
- Reads: `brain/spec/requirements.md` PIP-04, PIP-23, STY-03; `prototype/recipe.py` (`landmarks_from_box`, `crop_transform`, `BOX_LANDMARKS`); `models/README.md`
- Checks:
  - blocking: F-12 on the owner's three originals (`prototype/parity/inputs/`), the box and landmarks match `results.json`'s `yunet` within 1 px, and the score within 0.01
  - blocking: F-12 an original over 640 px is searched on a copy reduced to 640 px, and the coordinates are scaled back
  - blocking: F-12 YuNet's `[x, y, w, h]` becomes `[x0, y0, x1, y1]` (a known box)
  - blocking: F-12 the crop puts the eye line at 0.449 of the side and the eye-to-mouth distance at 0.221 of the side, with the face centred, each within 1%
  - blocking: F-12 with no face found, the landmarks come from the pre-check's box by PIP-04's proportions and match `results.json`'s `landmarks_from_box`; on the three originals, a crop made that way puts the eye line within 0.03 of the side of the real crop's, at a scale within 10%
  - blocking: F-12 a face narrower than `min_face_px` is reported as too small
  - blocking: F-12 the working region of a 4,000 × 5,000 synthetic original is at most `max_working_px` (2,000 px) on its long side and contains the whole crop square; an original of 2,000 px or less is used whole
- Test data: the three originals and `prototype/fixtures/`; a synthetic image with no face, made in the test
- Side effects: none
- Parkable: no
- Size: M


### F-13: Descreen and edge-preserving blur
- Phase: 3
- Goal: Detect a printed dot screen by frequency analysis, notch it out, and give every original an edge-preserving blur sized in dot cells, on the working region. Main example: the owner's Fillmore and Cady originals are found to be screened and Holmes isn't, as in the prototype. Failure example: a 4,000 × 5,000 original taking over 60 seconds or 1.5 GB fails the card. It creates, in `src/portraits/imaging/descreen.py` (the prototype's `detect_screen` and `descreen`, moved): `detect_screen(grey, settings) -> list[tuple[float, float]]` and `descreen(grey, cell_px, settings) -> tuple[ndarray, ScreenInfo]` (`screen_found`, `screen_peaks`, `edge_blur_sigma_px`).
- Covers: PIP-05
- Defers: none
- Depends on: F-12
- Owner input: none
- Owns: `src/portraits/imaging/descreen.py`
- Reads: `brain/spec/requirements.md` PIP-05, PIP-23; `prototype/recipe.py` (`detect_screen`, `descreen`); `prototype/parity/results.json` (`detect_screen`, `descreen_full`)
- Checks:
  - blocking: F-13 Fillmore and Cady are detected as screened and Holmes isn't, and `detect_screen` finds exactly the prototype's peaks on all three (`results.json`, `detect_screen`)
  - blocking: F-13 on each original, `descreen` at `results.json`'s `cell_px_in_original` gives its `info`, mean change and output mean within the `descreen_full` tolerances
  - blocking: F-13 a synthetic screened image has its screen peaks reduced by at least the factor the prototype achieves
  - blocking: F-13 a clean image gets only the mild blur, differing from its input by no more than the prototype's output does
  - blocking: F-13 a 4,000 × 5,000 synthetic screened original, cut to its working region (F-12), finishes in under 60 seconds with peak memory under 1.5 GB (measured in a child process)
- Test data: the three originals; a synthetic screen and the large synthetic original, made in the test
- Side effects: none
- Parkable: no
- Size: M


### F-14: Tone and halftone
- Phase: 3
- Goal: Turn the cropped tones into coverage (levels from the face, gamma, unsharp mask) and screen them as round white dots on a 45° grid, supersampled. Main example: on a synthetic gradient, frequency analysis finds a pitch of 1000/110 px along a 45° grid, and dot area grows with brightness. Failure example: a threshold map outside the reference's tolerance fails the card. It creates: `tone_to_coverage(grey, mask, face_box, pitch, settings) -> ndarray` in `src/portraits/imaging/tone.py`; `threshold_map(n, supersample, pitch, angle_deg) -> ndarray` (built once per recipe and kept), `halftone(coverage, settings) -> ndarray` (the dots' alpha) and `halftone_stats() -> dict` (`threshold_map_builds`, a count for tests) in `src/portraits/imaging/halftone.py` (the prototype's `tone_to_coverage` and `_threshold_map`, moved).
- Covers: STY-01, PIP-06
- Defers: none
- Depends on: F-39
- Owner input: none
- Owns: `src/portraits/imaging/tone.py`, `src/portraits/imaging/halftone.py`
- Reads: `brain/spec/requirements.md` STY-01, PIP-06; `prototype/recipe.py` (`tone_to_coverage`, `_threshold_map`)
- Checks:
  - blocking: F-14 on a synthetic gradient, frequency analysis finds a pitch of 1000/110 px along a 45° grid, and dot area grows with brightness
  - blocking: F-14 dark tones are fully transparent, and the brightest face tone is near full coverage
  - blocking: F-14 `threshold_map(64, 2, 64/11, 45)` matches `prototype/parity/synthetic/threshold_map.f32` within the tolerance in `threshold_map.json` beside it
  - blocking: F-14 the map is built once per recipe, and a second portrait reuses it (`halftone_stats()["threshold_map_builds"]` stays 1)
- Test data: synthetic gradients, made in the test; `prototype/parity/synthetic/threshold_map.f32`
- Side effects: none
- Parkable: no
- Size: M


### F-15: Mask, code outline, master and cut-out limits
- Phase: 3
- Goal: Smooth the figure mask (head and shoulders differently), draw the code outline, composite the white master, check it, and refuse figures that break the cut-out limits. Main example: the three examples' masters pass STY-06, with a 6 px line starting 2 px outside the figure. Failure example: a mask with a floating fragment is refused, naming the limit. It creates: `smooth_mask(mask, settings, chin_y=None)` in `src/portraits/imaging/mask.py`; `draw_outline(mask, settings)` in `src/portraits/imaging/outline.py`; `make_master(cropped_grey, cropped_mask, face, settings) -> Master` (the white master and its layers, as the prototype's `make_master` makes them after its blend step) in `src/portraits/imaging/compose.py`; and `check_master(rgba) -> list[str]` (STY-06) and `check_cutout_limits(raw_mask) -> LimitResult` (PIP-19) in `src/portraits/imaging/checks.py`.
- Covers: STY-02, STY-06, PIP-07, PIP-08, PIP-19
- Defers: none
- Depends on: F-12, F-14
- Owner input: none
- Owns: `src/portraits/imaging/mask.py`, `src/portraits/imaging/outline.py`, `src/portraits/imaging/compose.py`, `src/portraits/imaging/checks.py`
- Reads: `brain/spec/requirements.md` STY-02, STY-06, PIP-07, PIP-08, PIP-19; `prototype/recipe.py` (`smooth_mask`, `make_master`, `check_master`)
- Checks:
  - blocking: F-15 the line is one connected piece, 6 ± 1 px wide, starting 2 ± 1 px outside the figure, and runs off the bottom where the shoulders leave the square
  - blocking: F-15 the master passes STY-06: every visible pixel is pure white, and the corners and the outside are transparent
  - blocking: F-15 the three examples pass PIP-19's limits; fixtures with a floating fragment, a figure cut off above the shoulders and a full square are each refused, naming the limit
  - blocking: F-15 the 98% piece share is measured on the raw cut-out before smoothing; smoothing still keeps only the largest piece, and the fragment fixture is refused all the same
- Test data: the prototype's cut-out fixtures (`prototype/fixtures/`); synthetic bad masks, made in the test
- Side effects: none
- Parkable: no
- Size: M


### F-30: Enhanced copy: alignment, drift check, blend and the green key
- Phase: 3
- Goal: Take any enhanced copy of an original (the local chain's upscaled copy, or an edit model's copy on flat green), align it to the original, refuse it if details moved, and blend it at 50% in the portrait's frame; read a cut-out from a green background when there is one. Main example: a synthetic keyed copy (2.8× larger, sharpened, rescaled by 2%, shifted, on green) aligns with correlation ≥ 0.99 and blends with no double edges. Failure example: a copy with the eyes and mouth moved by about 1.2 dot cells measures over 0.7 and is refused. It creates:
  - in `src/portraits/imaging/align.py`: `key_mask(rgb, settings)`; `align_enhanced(grey, enhanced_rgb, settings, figure_mask=None) -> Alignment` (the matrix and correlation, or refused with a reason; the region compared is the figure from `figure_mask` when given, as the local chain gives it, otherwise the copy's green key); `local_drift(grey, aligned_grey, alignment, face_box, cell_px, settings) -> float`; and `EnhancedCopy` (the copy and its `Alignment`), which `render_portrait` (F-41) takes and the local chain (F-56) returns;
  - in `src/portraits/imaging/blend.py`: `blend_enhanced(cropped_grey, aligned_crop, share)` and `map_mask_back(mask, alignment, region=None)` (onto the original's own size and position, through the working region's offset and scale).
  They are the prototype's `key_mask`, `align_enhanced`, `local_drift` and the blend in `make_master`, moved.
- Covers: PIP-03, PIP-13, STY-04
- Defers: OUT-11 (`mask.png` stored with the portrait: F-24), PIP-25 (the local chain that makes the copy: F-56)
- Depends on: F-12, F-13
- Owner input: none
- Owns: `src/portraits/imaging/align.py`, `src/portraits/imaging/blend.py`
- Reads: `brain/spec/requirements.md` PIP-03, PIP-13, PIP-23, PIP-25, STY-04; `prototype/recipe.py` (`key_mask`, `align_enhanced`, `local_drift`, `make_master`); `prototype/test_enhance_mechanics.py`; `prototype/out/enhance-mechanics.json`
- Checks:
  - blocking: F-30 synthetic keyed copies (2.8× larger, sharpened, rescaled by 2%, shifted, on green) align with correlation ≥ 0.99
  - blocking: F-30 the same copies without the green (on their original background), aligned with `figure_mask` set to the true figure, align with correlation ≥ 0.99
  - blocking: F-30 the blend shows no double edges (edge agreement ≥ 0.98), and its share is exactly `enhance_blend`
  - blocking: F-30 `key_mask` on `prototype/parity/synthetic/key_strip.f32` matches `key_mask.f32` within its tolerance, and the mask from a keyed copy's green matches the prototype's cut-out fixture with overlap ≥ 0.94
  - blocking: F-30 the drift check, inside the face box shrunk by `drift_box_inset` (0.15) on each side, measures copies with the eyes and mouth moved by about 1.2 dot cells above 0.7 and good copies below, each within 0.1 of `prototype/out/enhance-mechanics.json` (good 0.14–0.31, moved 0.95–1.08)
  - blocking: F-30 a copy that can't be aligned (a different face) is refused, with its reason
  - blocking: F-30 the key mask, mapped back through the inverse of the alignment (and the working region's offset and scale for a large original), overlaps the true figure in the original by at least 0.97, for a small and a 4,000 × 5,000 synthetic original
- Test data: synthetic copies from the generator in `prototype/test_enhance_mechanics.py`, copied by the test author to `tests/fixtures/f30/make_copies.py` (F-56's and F-19's tests import it); `prototype/out/enhance-mechanics.json`; `prototype/parity/synthetic/key_strip.f32` and `key_mask.f32`
- Side effects: none
- Parkable: no (the cut-out and the enhance chain depend on it)
- Size: M


### F-41: Black-and-white, 500 px and the whole recipe
- Phase: 3
- Goal: Make the black-and-white version (option C) and the 500 px copies from the master's layers, and run the whole code recipe in one call. Main example: `render_portrait` on an example's fixture gives `white-1000`, `white-500`, `bw-1000` and `bw-500`, each passing its checker. Failure example: a `bw-1000` with a coloured pixel, or transparent where the master shows, fails its checker. It creates: `bw_version(layers, settings)`, `small(rgba, settings)` and `check_bw(rgba, master=None) -> list[str]` in `src/portraits/imaging/versions.py` (the prototype's `bw_version`, `small` and `check_bw`, moved); and `render_portrait(inp: PortraitInput, settings) -> PortraitImages` in `src/portraits/imaging/recipe.py`, where `PortraitInput` holds the original (RGB), its face (box and landmarks), its cut-out mask, an optional `EnhancedCopy` (F-30) and an optional `framing` (a crop transform that overrides the automatic crop, as the fixtures' `target_warp_500` gives the owner's framing). It runs the code steps in the prototype's order: descreen (F-13), crop (F-12), the blend when an enhanced copy is given (F-30), `make_master` (F-15), then the black-and-white and 500 px versions, and returns the four images with what each step found (the screen, the crop, whether the copy was blended).
- Covers: STY-08, STY-09
- Defers: STY-07 (parity with the prototype, proved in F-16)
- Depends on: F-15, F-30
- Owner input: none
- Owns: `src/portraits/imaging/versions.py`, `src/portraits/imaging/recipe.py`
- Reads: `brain/spec/requirements.md` STY-08, STY-09, PIP-21; `brain/spec/architecture.md` (Data flow for one teacher); `prototype/recipe.py` (`make_master`, `bw_version`, `small`, `check_bw`); `prototype/versions.py`
- Checks:
  - blocking: F-41 `bw-1000` passes `check_bw`: visible pixels are grey, the corners are transparent, and it's opaque wherever the master shows; a version with a coloured pixel or a hole is refused, naming it
  - blocking: F-41 both 500 px copies pass their checkers, made by area averaging with premultiplied alpha
  - blocking: F-41 `render_portrait` on each example's fixture (with its given landmarks and cut-out) returns the four versions, each passing its checker
  - blocking: F-41 given an `EnhancedCopy`, it blends it at `enhance_blend`; given one whose alignment was refused, it renders without it and says so
  - blocking: F-41 given `framing`, it crops by that instead of the automatic crop
- Test data: the three examples' fixtures (`prototype/fixtures/`); F-30's copy generator (`tests/fixtures/f30/`, read-only)
- Side effects: none
- Parkable: no
- Size: M


### F-42: Same photograph or different (code layers)
- Phase: 3
- Goal: Tell copies of one photograph from different photographs with a whole-picture fingerprint and feature matching, leaving the unclear middle for the model (F-43). Main example: the prototype's 30 doctored copies (crop, rescale, rotation, JPEG, blur, reprint screen, mirror, noise) are judged the same. Failure example: two different frontal sittings judged the same by fingerprint fail the card. It creates, in `src/portraits/imaging/same_photo.py` (`prototype/same_photo.py`, moved): `fingerprint(image) -> int` (the 64-bit difference hash of the whole picture, F-39's `dhash`), `feature_points(image) -> Features`, `compare_photos(a, b, settings) -> Comparison` (`verdict`: `same`, `different` or `unclear`; `inliers`; `bits`), `group_by_photograph(items, resolve_unclear) -> list[PhotographGroup]` (each new item compared with one representative per group; `resolve_unclear(a, b) -> bool` decides the pairs in the middle, true meaning the same photograph), and `same_photo_stats() -> dict` (`feature_point_runs`, a count for tests).
- Covers: PIP-15, PIP-20
- Defers: none (the model's layer of the same-photograph check is F-43's)
- Depends on: F-39
- Owner input: none
- Owns: `src/portraits/imaging/same_photo.py`
- Reads: `brain/spec/requirements.md` PIP-15, PIP-20; `prototype/same_photo.py`; `prototype/out/same-photo.json`; `prototype/parity/results.json` (`sift_ransac_inliers`, `dhash`)
- Checks:
  - blocking: F-42 the 30 doctored copies, generated as in `same_photo.py`, are judged the same, with inlier counts within 25% of `prototype/out/same-photo.json`
  - blocking: F-42 the different-photograph pairs score at or below `diff_max_inliers`
  - blocking: F-42 exact duplicates and resized or re-encoded copies are caught by the fingerprint alone (at most 2 bits apart), and two different frontal sittings never are
  - blocking: F-42 `group_by_photograph` compares a new item with one representative per group, and each picture's feature points are computed once (`same_photo_stats()["feature_point_runs"]`)
  - blocking: F-42 a pair between the thresholds comes back `unclear` and goes to `resolve_unclear`
- Test data: the three originals; `same_photo.py`'s generator, copied by the test author to `tests/fixtures/f42/`
- Side effects: none
- Parkable: no
- Size: M


### F-56: The local enhance chain
- Phase: 3
- Goal: Make an original's enhanced copy and its cut-out on the workstation, with no generative model and no cloud call (PIP-25, D-79): the recipe's descreen, a scratch clean-up in code, a Real-ESRGAN upscaler through onnxruntime, then BiRefNet matting (each model an ONNX file named in settings with its SHA-256, under `/fast/models/portraits/`; the workstation has Real-ESRGAN `realesr-general-x4v3` and BiRefNet's portrait model as PyTorch files, so their ONNX exports are *to verify* at install (F-27); nothing about a particular file is hard-coded), with F-30's alignment and drift check deciding whether the copy is used. Main example: with stand-in models, a fixture original comes back as an `EnhancedCopy` at the upscaler's scale (4 for the stand-in), aligned with correlation ≥ 0.99, with a cut-out mask in the original's own frame that passes PIP-19's limits. Failure example: a stand-in upscaler that moves the eyes and mouth by about 1.2 dot cells gives a copy the drift check refuses: the chain reports `used = false` with the reason, and still returns a cut-out, matted from the original. It creates:
  - in `src/portraits/restore/upscale.py`: `Upscaler(model_path, settings)` with `upscale(rgb) -> rgb` (any Real-ESRGAN ONNX export: RGB in 0–1, NCHW, enlarged by the scale factor in settings; tiled at `tile_px` with `tile_overlap_px`, the overlaps cropped away; input and output names read from the model; the onnxruntime providers from settings, falling back to CPU with a warning when one isn't available), and `StubUpscaler` for tests (×4 enlargement by interpolation, optionally with a given distortion);
  - in `src/portraits/restore/matte.py`: `Matter(model_path, settings)` with `matte(rgb) -> ndarray` (BiRefNet as ONNX: the image resized to `matte_input_px` square, normalised by the mean and deviation in settings, the model's output turned to 0–1 by a sigmoid when settings say the export gives logits, and resized back to the image's own size), and `StubMatter` for tests (returns a given mask);
  - in `src/portraits/restore/chain.py`: `clean_up(grey, settings) -> ndarray` (thin scratches and specks, at most `scratch_max_width_px` wide and at least `scratch_min_length_px` long, found by morphological top-hat and black-hat and filled with `cv2.inpaint`; a clean picture is left as it was) and `run_chain(original_rgb, face, settings, *, upscaler, matter) -> ChainResult`. `run_chain` cuts the working region (F-12), descreens it (F-13), cleans it up, reduces it so the upscaler's input is at most `upscale_input_max_px` on its long side (never enlarging it first), upscales it, mattes the copy, aligns the copy to the descreened original with that matte as `figure_mask` and checks its drift (F-30), maps the matte back onto the original (F-30's `map_mask_back`) and checks it against PIP-19's limits (F-15). `ChainResult` holds the `EnhancedCopy` (or none), `used` and the reason when not, the mask in the original's frame, the limit check's result, the steps applied, and the seconds each step took (for the worker card's time budget, RUN-15). When the copy is refused, the matte is made from the descreened original instead. A missing model file raises `ModelMissingError` naming the path; a file whose SHA-256 differs from the one in settings, when settings give one, is refused.
- Covers: PIP-25, PIP-03, PIP-13
- Defers: PIP-25's edit fallback (Qwen-Image-Edit-2511 through ComfyUI) and the cloud last resort, and the choice between them (F-19); AC-07 (the side-by-side test against the cloud: F-60); the real model files and their speed on the worker card (F-27, F-60); RUN-15 (the busy marker and pausing during calls: F-25)
- Depends on: F-13, F-15, F-30
- Owner input: none
- Owns: `src/portraits/restore/upscale.py`, `src/portraits/restore/matte.py`, `src/portraits/restore/chain.py`
- Reads: `brain/spec/requirements.md` PIP-03, PIP-13, PIP-19, PIP-23, PIP-25, RUN-15, AC-07; `brain/spec/architecture.md` (Models, The local enhance chain); `brain/decisions.md` D-79; `prototype/test_enhance_mechanics.py`
- Checks:
  - blocking: F-56 with `StubUpscaler` and `StubMatter`, each example's original (with its fixture face and cut-out as the stand-in matte) gives an `EnhancedCopy` that aligns with correlation ≥ 0.99, is used, and a mask in the original's frame that overlaps the fixture cut-out by at least 0.97 and passes PIP-19's limits
  - blocking: F-56 a stand-in upscaler that moves the eyes and mouth by about 1.2 dot cells (F-30's generator) gives `used = false` with the drift as the reason, and the mask is matted from the descreened original
  - blocking: F-56 with a tiny ONNX stand-in for Real-ESRGAN (made with `onnx` in the test: 1 × 3 × H × W in, × 4 by nearest neighbour out), a 700 × 500 input tiled at 256 px with 16 px overlap equals the untiled result exactly, at 2,800 × 2,000, with the colour channels in RGB order
  - blocking: F-56 with a tiny ONNX stand-in for BiRefNet (1 × 3 × S × S in, 1 × 1 × S × S out), the mask comes back at the image's own size, in 0–1, with the input normalised as settings say and the sigmoid applied only when settings say the output is logits
  - blocking: F-56 an onnxruntime provider that isn't available falls back to `CPUExecutionProvider`, with a warning naming it
  - blocking: F-56 the upscaler's input is at most `upscale_input_max_px` on its long side for a 4,000 × 5,000 synthetic original, and a small original isn't enlarged before upscaling
  - blocking: F-56 `clean_up` removes synthetic scratches (thin bright and dark lines) so the scratched pixels end within 0.05 of the clean picture, and changes a clean picture by no more than 0.01 on average
  - blocking: F-56 the model files, the scale factor and the matting input size come only from settings: a stand-in upscaler graph with scale 2, named in settings with scale 2, gives a copy twice the input's size
  - blocking: F-56 a missing model file raises `ModelMissingError` naming the path; a file whose SHA-256 differs from the settings' is refused
  - blocking: F-56 `ChainResult` lists the steps applied and the seconds each took, on a fake clock
- Test data: the three examples' fixtures (`prototype/fixtures/`); F-30's copy generator (`tests/fixtures/f30/`, read-only); tiny ONNX stand-ins and synthetic scratched images, made in the tests. The real Real-ESRGAN and BiRefNet files are never downloaded in tests
- Side effects: none
- Parkable: no
- Size: L
- Stop if: the ONNX exports the workstation makes (from `realesr-general-x4v3` and BiRefNet's portrait model) need inputs or outputs the settings can't describe; ask, rather than guess at the real models' shapes


### F-16: Parity with the prototype
- Phase: 3
- Goal: Prove it: from the prototype's fixtures, the moved recipe (`render_portrait`, F-41) reproduces the prototype's outputs within tolerance, and the local chain's output goes through it cleanly. Main example: each example's `white-1000` overlaps the prototype's by at least 0.98. Failure example: a version with 112 dots across fails the card. This is Phase 3's gate card; the verifier adds its tests here. It creates nothing: it's a gate.
- Covers: STY-07
- Defers: AC-04 (the examples against the hand-made targets: F-29), AC-07 (local against cloud: F-60)
- Depends on: F-13, F-15, F-30, F-41, F-42, F-56
- Owner input: none
- Owns: none
- Reads: `brain/spec/architecture.md` (The prototype is the reference); `prototype/README.md`
- Checks:
  - blocking: `pytest` (the full suite) and `ruff check src tests`
  - blocking: F-16 for each of the three examples, at the automatic crop and at the owner's framing, `white-1000` matches the prototype's (`prototype/out/`) with figure overlap ≥ 0.98, mean alpha difference ≤ 0.02 and 110 ± 1 dots across
  - blocking: F-16 the same for `bw-1000` and both 500 px copies (`prototype/out/versions/`)
  - blocking: F-16 the test uses a frozen copy of the recipe 0.5.0 settings in `tests/fixtures/f16/`, not the live settings, so a later recipe version doesn't break it
  - blocking: F-16 the landmarks are the fixtures' own (given, not detected), so a detector difference can't move the crop
  - blocking: F-16 the local chain with the stand-in models, on each example, gives an `EnhancedCopy` and a mask that `render_portrait` turns into four versions, each passing its checker
- Test data: `prototype/fixtures/` and `prototype/out/`, with the frozen 0.5.0 settings, copied by the test author to `tests/fixtures/f16/`
- Side effects: none
- Parkable: no (a failure stops the build, with the measures in the card's report)
- Size: S


## Phase 4: Models

### F-17: The model client: local endpoint, optional cloud, ledgers and budgets
- Phase: 4
- Goal: One client for every model check, speaking the OpenAI-style chat API to two backends: the workstation's local `llama-server` (the default, from settings) and, only when switched on, OpenRouter. Every request forces a JSON schema and turns "thinking" off; every answer is checked against that schema. Cloud calls go through a spend ledger and the caps; every call's worker-card time goes into a time ledger with its budget. Main example: a pre-check-shaped request goes to `http://127.0.0.1:<port>/v1/chat/completions` with `response_format` set to the step's schema, the answer parses, and the time ledger gains one row with its seconds; the spend ledger gains nothing. Failure example: with the cloud switched off, a request for a cloud step is refused before any connection, naming the setting; with the cloud on, a call that would pass the night's cap is never made, and the stop is reported. It creates:
  - `ModelRequest` (step, prompt name and version, text, images as PNG bytes, JSON schema, teacher, run, budget, attempt, note, and the family of any image model that made the images) and `ModelAnswer` (parsed JSON, raw text, backend, model, seconds, cost and whether it's actual or estimated, cache hit) in `src/portraits/models/client.py`;
  - `ModelClient` with `call_json(request) -> ModelAnswer` (either backend) and `call_image(request) -> ImageAnswer` (OpenRouter only, for F-19's last resort), and `make_model_client(ctx) -> ModelClient` in the same file;
  - `stub_model_client(answers) -> StubModelClient` (canned answers per step, a list or a function; records every request; no network, no key) in `src/portraits/models/stub.py`, for every later card's tests;
  - `record_spend(...)`, `record_time(...)`, `check_caps(db, settings, *, estimate_usd, budget, teacher_id, run_id) -> CapVerdict`, `check_time(db, settings, *, run_id) -> TimeVerdict`, `CapReached` and `TimeBudgetReached` in `src/portraits/models/ledger.py`; `record_time` is also used by F-19 for the enhance chain;
  - the migration `src/portraits/db/schema/0100_f17_worker_time.sql` (table `worker_time`: run, teacher, step, backend, model, seconds, at). Cloud costs go into F-04's `spend` table, with its `budget`.
- Covers: PIP-24, RUN-04, RUN-06, PIP-09, PIP-22
- Defers: RUN-15 (the busy markers and the night's time budget are enforced between steps by F-25; this card only records time and answers `check_time`), AC-07 (each step's backend is switched in F-60)
- Depends on: F-04, F-06
- Owner input: none
- Owns: `src/portraits/models/client.py`, `src/portraits/models/stub.py`, `src/portraits/models/ledger.py`, `src/portraits/db/schema/0100_f17_worker_time.sql`
- Reads: `brain/spec/requirements.md` PIP-09, PIP-22, PIP-24, RUN-04, RUN-06, RUN-15; `brain/spec/architecture.md` (models, settings, secrets); `brain/decisions.md` D-54, D-79
- Checks:
  - blocking: F-17 a request goes to the local endpoint from settings, as an OpenAI-style chat request carrying `response_format` of type `json_schema` with the step's schema, and the backend's no-thinking field from settings (llama-server: `chat_template_kwargs.enable_thinking` false); the stub server's answer comes back parsed (a local stub HTTP server on loopback)
  - blocking: F-17 the local endpoint must be on loopback; a non-loopback local URL in settings is refused at start-up, naming the setting
  - blocking: F-17 an answer that isn't valid JSON, or doesn't match the schema, is asked again once; a second failure is a `ModelAnswerInvalid` with the raw text kept
  - blocking: F-17 with `models.cloud.enabled` off (the default), no request ever goes to OpenRouter, no OpenRouter key is needed, and a step whose `models.steps.<step>.route` is `cloud` is refused before any connection, naming the setting
  - blocking: F-17 with the local server not answering, the call raises `ModelUnavailable` after the settings' retries, and never falls back to the cloud by itself
  - blocking: F-17 every image sent is an 8-bit PNG, at most 1,600 px on its long side and under 5 MB; anything else (a TIFF, a JPEG, an oversized PNG) is refused before sending (PIP-22)
  - blocking: F-17 a second identical call is served from F-04's step cache with no request; changing any image, the step, the model, the prompt version, the note or the attempt makes a new call
  - blocking: F-17 each cloud cap, crossed with stubbed costs, stops the next cloud call before it's made, and is reported: the first pass's $100 total (no night cap while it's active); after it, $10 a night and $30 a calendar month (`regular` spend only); $2 per teacher per run; the sub-budgets `trial` $27, `trial_examples` $3 and `side_by_side` $10
  - blocking: F-17 every cloud request asks for usage (`"usage": {"include": true}`); each cloud call's cost is recorded with its run, teacher, step, model and budget, marked actual or estimated (the settings' price when no cost comes back)
  - blocking: F-17 every call, either backend, records its seconds in `worker_time`; `check_time` answers "over" once the run's local seconds pass `worker_card.max_minutes_per_night`, and local calls are then refused with `TimeBudgetReached`
  - blocking: F-17 a check whose images were made by an image model of the check model's family is refused, naming both (PIP-09; families from settings)
  - blocking: F-17 model ids and prices come from settings; an unknown model id is refused before any call
  - blocking: F-17 the OpenRouter key is read only from the secrets (F-51), sent only to `openrouter.ai`, and never appears in a log line, an answer object's text or an exception message (a fake key is scanned for)
  - blocking: F-17 `stub_model_client` gives canned answers per step with no network and no key, records every request, and refuses a step it has no answer for
- Test data: canned answers in the shapes of llama-server and OpenRouter (with usage and cost fields), served by a stub HTTP server on loopback
- Side effects: migration
- Parkable: no
- Size: M
- Stop if: forcing a JSON schema needs a different request field on llama-server than `response_format` (record what works in a ruling)


### F-18: Pre-check
- Phase: 4
- Goal: Ask the local vision model whether an original can be used, from its preview, and record its structured verdict, with code deciding first where it can. Main example: a canned pass verdict comes back parsed, with the face box turned into the original's pixels and the printed-screen finding taken from code. Failure example: a caption naming someone else fails the original. It creates: `precheck(ctx, candidate) -> PrecheckVerdict` (pass, or fail with reasons; the face box in pixels; the medium; the damage; the age estimate and range; the caption and the person it names; the printed screen, code's and the model's) and `PRECHECK_SCHEMA` (the JSON schema of `precheck.md`'s answer) in `src/portraits/models/precheck.py`; the prompt `src/portraits/models/prompts/precheck.md`, copied from `prototype/prompts/precheck.md` (v2), its text unchanged (its *Model:* line may name the settings' role instead of a model).
- Covers: PIP-02, PIP-22, PIP-24
- Defers: PIP-18 (the approximate date from the age estimate: F-23, F-48)
- Depends on: F-17, F-41
- Owner input: none
- Owns: `src/portraits/models/precheck.py`, `src/portraits/models/prompts/precheck.md`
- Reads: `brain/spec/requirements.md` PIP-02, PIP-05, PIP-18, PIP-22, PIP-24; `prototype/prompts/precheck.md`; `brain/decisions.md` D-47, D-79
- Checks:
  - blocking: F-18 canned verdicts drive pass and fail, and a fail comes back with its reasons
  - blocking: F-18 the request goes to the step's backend from settings (local by default), with `PRECHECK_SCHEMA` forced, and every field of `precheck.md`'s answer is parsed
  - blocking: F-18 the face box comes back as fractions and is turned into the original's pixels with the width and height the source gave; a face under `min_face_px` fails in code, whatever the model said
  - blocking: F-18 with no size from the source, the verdict says the size check must be repeated on the downloaded original, before the enhance step
  - blocking: F-18 the printed screen is decided by code (F-13's frequency check on the preview); the model's `printed_dot_pattern` is recorded beside it and never overrides it
  - blocking: F-18 the request carries the preview as an 8-bit PNG at most 1,600 px (F-39's `model_image`), never a TIFF or the full original
  - blocking: F-18 a caption naming someone else fails
  - blocking: F-18 `allowed_media` excludes engravings when set
  - blocking: F-18 a second pre-check of the same original makes no call (the step cache)
  - blocking: F-18 the prompt file is byte-for-byte `prototype/prompts/precheck.md`, apart from its *Model:* line
- Test data: canned verdicts for each case; small preview images, among them a synthetic screened print
- Side effects: none
- Parkable: no
- Size: S
- Rulings: 2026-12-10: a candidate carries an optional `run_id`, passed into the model request (F-17 refuses a regular cloud call without one).


### F-19: Enhance and cut-out: local chain first, edit fallback, cloud last
- Phase: 4
- Goal: Make the enhanced copy and the cut-out for one original by a fixed route: the local chain (F-56's `run_chain`, with its `Upscaler` and `Matter`) first; Qwen-Image-Edit-2511 through ComfyUI's API on the workstation for badly damaged photos, remakes and notes; the OpenRouter image model only as a last resort, behind a setting. The cut-out is always BiRefNet's matte (F-56) of the copy used, never a generative call. Every copy is aligned and drift-checked (F-30) and kept with its record. Main example: an original rated `light` damage goes through the local chain, its copy passes the drift check and its matte passes PIP-19, and the result is `enhanced.png` and `mask.png` with the route `local_chain`, the model files' names and versions, the scores, the seconds and "used". Failure example: on a remake, with ComfyUI not answering and the cloud off, no fresh copy can be made, so the result says the remake can't be made, and no other call is tried for that attempt. It creates:
  - `make_copy(ctx, original, opts) -> CopyOutcome` (`opts`: attempt, any `try_again` note, the pre-check's damage, and an optional forced route for the trial) in `src/portraits/restore/route.py`; `CopyOutcome` holds the copy, its mask in the original's frame, the route, the models, the prompt version (edit routes), alignment and drift scores, used or not and why, seconds and cost;
  - `edit_locally(ctx, image, *, prompt, seed) -> bytes` in `src/portraits/restore/edit_fallback.py` (ComfyUI on loopback: upload the image, queue the committed workflow with the prompt and seed, wait for its history, fetch the result, within a time limit from settings), with the workflow `src/portraits/restore/workflows/qwen_image_edit_2511.json`;
  - `edit_in_cloud(ctx, image, *, prompt, attempt) -> bytes` in `src/portraits/restore/cloud_edit.py`, through F-17's `call_image`;
  - the prompt `src/portraits/models/prompts/enhance_keyed.md`, copied from `prototype/prompts/enhance_keyed.md`; both edit routes use it, with any `try_again` note added. `cutout_keyed.md` isn't copied: D-79 has no generative cut-out.
- **The route** (proposed, Claude's choice):
  1. Attempt 0, no note, damage not `heavy`: the local chain. Its copy is used if it aligns and passes the drift check; otherwise the descreened original is used alone (PIP-13) and the mask is BiRefNet's matte of it.
  2. Damage `heavy` (at or above `restore.edit_fallback.damage_threshold`), a remake (attempt 1 or more), a `try_again` note, or a local-chain matte failing PIP-19: the edit fallback, seeded by the attempt.
  3. The edit fallback errors, isn't answering, or its copy fails alignment, drift or PIP-19: the cloud edit, only when `models.cloud.enabled` is on and the caps allow; otherwise route 1's result stands on attempt 0, and on a remake the outcome is "no fresh copy".
- Covers: PIP-03, PIP-10, PIP-13, PIP-22, PIP-25
- Defers: none
- Depends on: F-17, F-30, F-41, F-56
- Owner input: none
- Owns: `src/portraits/restore/route.py`, `src/portraits/restore/edit_fallback.py`, `src/portraits/restore/cloud_edit.py`, `src/portraits/restore/workflows/`, `src/portraits/models/prompts/enhance_keyed.md`
- Reads: `brain/spec/requirements.md` PIP-03, PIP-10, PIP-13, PIP-19, PIP-22, PIP-23, PIP-25; `prototype/prompts/enhance_keyed.md`; `brain/decisions.md` D-56, D-79
- Checks:
  - blocking: F-19 an original with `light` damage takes the local chain (F-56's adapters stubbed), and a passing copy becomes `enhanced.png` and its matte `mask.png` in the original's frame, recorded with the route, the models, the alignment and drift scores, the seconds and "used"
  - blocking: F-19 a local-chain copy failing the drift check isn't used: the descreened original is used alone, its matte is the mask, and the record says why
  - blocking: F-19 `heavy` damage, a remake, a `try_again` note and a local matte failing PIP-19 each go to the edit fallback; the note is added to the prompt and recorded; the seed changes with the attempt
  - blocking: F-19 the edit fallback talks to a fake ComfyUI on loopback: it uploads the image, queues the committed workflow with the prompt and seed, polls its history and fetches the result; a time-out or an error is "edit fallback unavailable"
  - blocking: F-19 with the edit fallback unavailable, the cloud edit is tried only when `models.cloud.enabled` is on (stub client), and its cost is booked; with it off, no cloud request is made
  - blocking: F-19 on a remake with no fresh copy possible, the outcome says so, and no further call is made for that attempt
  - blocking: F-19 every edited copy is aligned and drift-checked by F-30's code before use, and a copy that moves features is refused, naming the drift
  - blocking: F-19 a second try on the same original and attempt makes no new call (the step cache), and a remake makes exactly one new edit call
  - blocking: F-19 the edit routes are sent the descreened working region as a PNG at most 1,600 px, never the original file
  - blocking: F-19 every step's seconds go into the time ledger (F-17's `record_time`)
  - blocking: F-19 no file, setting or dependency names CodeFormer, RMBG-2.0, 4x-UltraSharp or FLUX.1 Kontext (D-79's licences)
- Test data: F-30's synthetic copies (read-only from `tests/fixtures/f30/`) as canned edit answers; a fake ComfyUI server (loopback) answering `/upload/image`, `/prompt`, `/history/<id>` and `/view`
- Side effects: none
- Parkable: no
- Size: M
- Rulings: 2026-12-10: ComfyUI is reached through `net/client.py`; Owns widens to add a loopback-only `post_file` to the client, allowed only at `models.comfyui.endpoint`.
- Stop if: the edit workflow can't be committed without a file whose licence isn't permissive (Qwen-Image-Edit-2511's licence is checked on its model card at download; newer Qwen-Image releases may be non-commercial)


### F-21: Draft check and compare-with-target
- Phase: 4
- Goal: Ask the local vision model to judge a draft on five criteria against its original, and score a draft against a hand-made target. Main example: a canned answer passing all five criteria passes the draft, with its scores and notes recorded. Failure example: an answer failing one criterion fails the draft. It creates: `draft_check(ctx, draft, original, opts) -> DraftVerdict` (`opts.note` adds a `try_again` criterion) and `compare_with_target(ctx, draft, target) -> CompareScores` in `src/portraits/models/draft_check.py`, with the schemas `DRAFTCHECK_SCHEMA` and `COMPARE_SCHEMA`; and the prompts `src/portraits/models/prompts/draftcheck.md` and `src/portraits/models/prompts/compare.md`, copied from `prototype/prompts/`.
- Covers: PIP-09, PIP-22, PIP-24
- Defers: TRI-08 (the examples measured: F-29)
- Depends on: F-17, F-15, F-41
- Owner input: none
- Owns: `src/portraits/models/draft_check.py`, `src/portraits/models/prompts/draftcheck.md`, `src/portraits/models/prompts/compare.md`
- Reads: `brain/spec/requirements.md` PIP-09, PIP-22, PIP-24, TRI-08; `prototype/prompts/draftcheck.md` and `prototype/prompts/compare.md`
- Checks:
  - blocking: F-21 the request carries, in this order, the original's viewing copy, the draft on `check_page_rgb`, then the three examples (`design/portraits/targets/`) on the same colour; every image an 8-bit PNG at most 1,600 px and under 5 MB
  - blocking: F-21 canned answers pass only when all five criteria pass, and the scores and notes are recorded
  - blocking: F-21 a `try_again` note becomes an extra criterion
  - blocking: F-21 when the draft's copy came from an image model of the check model's family (PIP-09: Qwen-Image-Edit against a Qwen checker), the check goes to the settings' alternate check model (`models.steps.draft_check.alternate`, Gemma 4 31B), so the checker is never the editor's family, and the record names the model used (F-51 refuses start-up without an alternate of another family)
  - blocking: F-21 the compare mode returns a pass, a score and differences against the target
  - blocking: F-21 a malformed answer is asked again once (F-17)
- Test data: canned answers; small draft and target images
- Side effects: none
- Parkable: no
- Size: S


### F-43: Same-photograph tie-break
- Phase: 4
- Goal: For pairs F-42's code layers find unclear, ask the local vision model whether they're the same photograph, treating "unsure" as the same. Main example: a canned "same" groups the pair, with its evidence recorded. Failure example: asking about the same pair twice, in either order, makes a second call and fails the card. It creates: `same_photo_check(ctx, a, b) -> SamePhotoVerdict` (`same`, `different` or `unsure`, with evidence) and `unclear_resolver(ctx)`, which returns the resolver F-42's `group_by_photograph()` takes, in `src/portraits/models/same_photo_check.py`; and the prompt `src/portraits/models/prompts/same_photo.md`, copied from `prototype/prompts/`.
- Covers: PIP-20, PIP-22, PIP-24
- Defers: none
- Depends on: F-17, F-42
- Owner input: none
- Owns: `src/portraits/models/same_photo_check.py`, `src/portraits/models/prompts/same_photo.md`
- Reads: `brain/spec/requirements.md` PIP-20, PIP-22, PIP-24; `prototype/prompts/same_photo.md`; `brain/decisions.md` D-50
- Checks:
  - blocking: F-43 "same" groups the pair, "different" separates it, and "unsure" groups it (D-50)
  - blocking: F-43 the evidence is recorded with the pair
  - blocking: F-43 a pair is never asked twice: the answer is cached by both SHA-256s, in either order
  - blocking: F-43 only pairs between F-42's thresholds reach the model; clear pairs make no call
  - blocking: F-43 both images are the candidates' previews, reduced to 800 px and sent as 8-bit PNGs
- Test data: canned answers; F-42's fixtures, read-only
- Side effects: none
- Parkable: no
- Size: S


### F-57: Note kind
- Phase: 4
- Goal: Judge what a library `try_again` note asks for, with the local model. Main example: "the line cuts off the left ear" comes back as `restoration`. Failure example: "zoom in on the face" judged anything but `crop` fails the card's canned case. It creates: `classify_note(ctx, note) -> NoteKind` (`restoration`, `crop`, `outline` or `other`, with a short summary) and `NOTE_KIND_SCHEMA` in `src/portraits/models/note_kind.py`; the prompt `src/portraits/models/prompts/note_kind.md` (v2, copied from `prototype/prompts/`).
- Covers: IN-06 (the note's kind), PIP-24
- Defers: IN-06 (what the request then does: F-45)
- Depends on: F-17
- Owner input: none
- Owns: `src/portraits/models/note_kind.py`, `src/portraits/models/prompts/note_kind.md`
- Reads: `brain/spec/requirements.md` IN-06, PIP-24; `prototype/prompts/note_kind.md`
- Checks:
  - blocking: F-57 canned answers for each kind come back parsed, with `NOTE_KIND_SCHEMA` forced on the request
  - blocking: F-57 the note is sent as text only, with no image
  - blocking: F-57 the same note twice makes one call (the step cache)
  - blocking: F-57 an empty note makes no call and counts as `restoration` (a plain try again)
- Test data: canned answers
- Side effects: none
- Parkable: no
- Size: S


### F-62: Phase 4 cleanup
- Phase: 4
- Goal: Fix what Phase 4's gate and reviews found across cards (queued 2026-12-10; built after the milestone review's triage, with its findings). Main example: a same-photo check or a note's kind routed to the cloud carries the run's id, so it is checked against the night's and teacher's caps and its local time counts toward the run's worker-card budget. Failure example: such a call without a run is refused, never sent unchecked. Also: trial and side-by-side compare calls are charged to their own budgets; F-04's two-connection migration test gets a generous busy timeout.
- Covers: RUN-04, RUN-15
- Built: inside batch B4c of Neon's fixes (2026-12-10; the F-04 race by B1b), merged into `phase/4-models` (3684eb1).
- Defers: none
- Depends on: F-43, F-57, F-21
- Owner input: none
- Owns: `src/portraits/models/same_photo_check.py`, `src/portraits/models/note_kind.py`, `src/portraits/models/draft_check.py`, `tests/unit/test_f04_records.py`
- Reads: `brain/spec/requirements.md` RUN-04, RUN-15; `brain/rulings.md`; `brain/reviews/phase-4-notes.md`
- Checks:
  - blocking: F-62 a same-photo check and a note's kind pass the run's id and teacher's id into their model requests, and their local time is booked against the run
  - blocking: F-62 a compare call made for the trial or the side-by-side is charged to that budget
- Test data: none
- Side effects: none
- Parkable: no
- Size: S

### F-55: Phase 4 gate
- Phase: 4
- Goal: Prove it: with the stub client and stubbed restore adapters, one original goes through every model step, local by default, with every budget enforced, and no model is ever sent a TIFF or an oversized image. This is Phase 4's gate card; the verifier adds its tests here. It creates nothing: it's a gate.
- Covers: none
- Defers: none
- Depends on: F-18, F-19, F-21, F-43, F-57
- Owner input: none
- Owns: none
- Reads: `brain/spec/requirements.md` PIP-02, PIP-09, PIP-13, PIP-20, PIP-22, PIP-24, PIP-25, RUN-04, RUN-15
- Checks:
  - blocking: `pytest` (the full suite)
  - blocking: F-55 one original goes through the pre-check, the local chain, the draft check, the tie-break and a note's kind, with every request local, every request carrying its JSON schema, and the time ledger holding each step
  - blocking: F-55 with the cloud off, no request reaches OpenRouter anywhere in the run; with it on, each cloud call is in the spend ledger with its budget
  - blocking: F-55 no request to a model carries a TIFF, an image over 1,600 px or an image over 5 MB
  - blocking: F-55 with the local server down, the steps stop with `ModelUnavailable` and nothing is set aside for it
- Test data: the Phase 4 cards' canned answers and fixtures, read-only
- Side effects: none
- Parkable: no
- Size: S


---

## Phase 5: Pipeline, delivery and the app

### F-11: Candidates: gather, previews, group, order
- Phase: 5
- Goal: Gather a teacher's candidates from every registered source, log refusals, fetch small previews, group copies of one photograph and order the copies (PIP-21, steps 1–3), and download the full original of a copy F-23 chooses. Main example: a fixture teacher with candidates from three sources gives two photographs, the refused one logged, the duplicate merged, and each photograph's copies in SRC-07's order. Failure example: a full original fetched while gathering, or a preview written to the archive, fails the card. It creates: `gather_photographs(ctx, teacher) -> list[Photograph]` (each with its copies in order, and the best-known flag on the P18 photograph) and `download_original(ctx, copy, portrait_id) -> StoredOriginal` in `src/portraits/sources/candidates.py`.
- Covers: SRC-07, SRC-08, PIP-15, PIP-21, IN-05
- Defers: PIP-01 (choosing which to draft: F-23), OUT-11 (the portrait's other files: F-24)
- Depends on: F-09, F-32, F-37, F-42, F-43
- Owner input: none
- Owns: `src/portraits/sources/candidates.py`
- Reads: `brain/spec/requirements.md` SRC-07, SRC-08, SRC-12, PIP-12, PIP-15, PIP-20, PIP-21, IN-05; `brain/spec/architecture.md` (data flow for one teacher)
- Checks:
  - blocking: F-11 a fixture teacher with candidates from three sources (one refused licence, one exact duplicate, two copies of one photograph, one different photograph) gives two photographs, the refused one in the rights log, the duplicate merged, and each photograph's copies in SRC-07's order (licence tier, then size)
  - blocking: F-11 at most `max_candidates_per_teacher` previews are fetched, each at most 1,600 px from its source's sized-image link, kept only in memory or under `/scratch` (the work folder setting, a temp dir in tests) and never in the archive; no full original is fetched while gathering
  - blocking: F-11 `download_original` checks the SHA-256 on a second fetch and stores the file as `original.<ext>` under the portrait's folder (F-37)
  - blocking: F-11 set-aside photographs are left out
  - blocking: F-11 the best-known flag is set on the P18 photograph and its copies
  - blocking: F-11 changing a teacher's notes changes none of their candidates
  - blocking: F-11 only registered sources are asked (the tests register fakes), so a parked source is simply missing
- Test data: recorded source responses (earlier cards' fixtures, read-only) and small image fixtures, including doctored copies
- Side effects: none
- Parkable: no
- Size: M
- Rulings: 2026-12-10: full originals skip the client cache; Owns widens to add `cache=False` to `net/client.py`'s `get`. Comparing new candidates with set-aside photographs not among this run's previews is deferred to F-48.


### F-24: Publishing a portrait locally
- Phase: 5
- Goal: Write a portrait's files (OUT-11) into the archive store and its record atomically, with each file's licence and credit, its history, and a `changes` entry for delivery. Main example: a fixture portrait produces all eight files under `portraits/<teacher_id>/<portrait_id>/` in a temp-dir store, each passing its checker, plus `record.json`, and the record holds every OUT-02 field. Failure example: a record missing a licence isn't published: the failure names the field, the portrait is `failed`, and its candidate is set aside. It creates: `next_portrait_id(db, teacher_id) -> str`, `publish_portrait(ctx, draft) -> PortraitRecord`, `portrait_record(db, portrait_id) -> dict` (OUT-02's fields, the shape F-58 puts in a package's manifest) and `write_record_json(ctx, portrait_id)` (rewrites `record.json` from the database, for every later change) in `src/portraits/pipeline/portrait.py`.
- Covers: OUT-02, OUT-03, OUT-04, OUT-11, OUT-12, SRC-11
- Defers: OUT-15 (packages: F-58)
- Depends on: F-03, F-04, F-07, F-37, F-41
- Owner input: none
- Owns: `src/portraits/pipeline/portrait.py`
- Reads: `brain/spec/requirements.md` OUT-02, OUT-03, OUT-04, OUT-11, OUT-12, SRC-11; `brain/contracts/` (the package contract's portrait part); `brain/topics/T-07-records.md`
- Checks:
  - blocking: F-24 a fixture portrait produces all eight files under its folder, each passing its checker, plus `record.json`; the record holds every OUT-02 field and passes F-03's validator when placed in a sample manifest from F-03's samples
  - blocking: F-24 a fixture whose copy wasn't made produces the other seven, with `enhanced_used` false and the reason in its history
  - blocking: F-24 each file's licence and credit follow SRC-11's table, for a public-domain, a CC BY and a CC BY-SA fixture
  - blocking: F-24 files are written under temporary names and renamed into place; stopping after the files but before the database commit leaves no visible portrait and no `changes` entry
  - blocking: F-24 one transaction writes the record, its history event and one `changes` entry of kind `published`
  - blocking: F-24 a record missing a licence isn't published: the failure names the field, the portrait is `failed`, and its candidate is set aside
  - blocking: F-24 portrait ids count up per teacher and are never reused after a turn-down
  - blocking: F-24 `write_record_json` rewrites `record.json` from the database; a turned-down portrait's files remain, and nothing in the store is ever deleted
- Test data: images from `render_portrait()` (F-41) on the examples' fixtures, never published; F-07's fixtures, read-only
- Side effects: none
- Parkable: no
- Size: M


### F-23: One teacher end to end, and the failure policy
- Phase: 5
- Goal: Take one teacher from candidates to published portraits: open slots, the choice of photographs, pre-check, the copy, the draft, the check, the remake and set-asides, all with stubs. Main example: a teacher with five different photographs gets three portraits, the best-known one first, then spread across their life. Failure example: a draft failing twice sets its original aside, and the next photograph is tried. It creates:
  - `process_teacher(ctx, teacher_id) -> TeacherRunResult` in `src/portraits/pipeline/teacher.py`;
  - `make_draft(ctx, original, opts) -> Draft` (one draft from one downloaded original: descreen, F-19's `make_copy`, `render_portrait`, the cut-out limits and the draft check; it publishes nothing and writes no portrait row, so the trial can use it; `opts`: attempt, note, and the trial's forced route and blend) in the same file;
  - `draft_original(ctx, teacher_id, copy, opts) -> DraftOutcome` (one draft from one given copy, published, with `replaces` or `replaces_waiting` when given; for the library's requests, F-45) in the same file;
  - `choose_photographs(photographs, open_slots, teacher) -> list[Photograph]` in `src/portraits/pipeline/choose.py`;
  - `record_failure(...)` and `is_set_aside(...)` in `src/portraits/pipeline/failures.py`.
- Covers: PIP-01, PIP-10, PIP-11, PIP-12, PIP-14, PIP-16, PIP-19, PIP-21
- Defers: PIP-17 and PIP-18 (later runs and the library's corrections: F-48)
- Depends on: F-11, F-16, F-18, F-19, F-21, F-24
- Owner input: none
- Owns: `src/portraits/pipeline/teacher.py`, `src/portraits/pipeline/choose.py`, `src/portraits/pipeline/failures.py`
- Reads: `brain/spec/requirements.md` PIP-01..PIP-25, SRC-07; `brain/spec/architecture.md` (data flow for one teacher)
- Checks:
  - blocking: F-23 the best copies are pre-checked before any photograph is chosen
  - blocking: F-23 a photograph whose best copy fails for damage tries its next copy
  - blocking: F-23 full originals are downloaded only for the photographs chosen
  - blocking: F-23 five different photographs give three portraits: the P18 photograph first, then the best-quality dated one at least 10 years from those chosen
  - blocking: F-23 with none 10 years away, the one furthest from its nearest chosen year is taken; with no dated ones left, the best undated one; with no P18, the best-quality one first
  - blocking: F-23 a draft failing twice sets its original aside, and the next photograph is tried
  - blocking: F-23 the remake asks F-19 for a fresh copy (attempt 1); when no fresh copy can be made, the original is set aside at once
  - blocking: F-23 a failure a new copy can't change (the crop, or a cut-out limit on the original used alone) sets the original aside at once
  - blocking: F-23 at most 6 originals are drafted and 12 pre-checked per teacher per run
  - blocking: F-23 a source date beats an estimated one; an estimate uses the birth year
  - blocking: F-23 a second run never tries a set-aside photograph again
  - blocking: F-23 an original failing its pre-check is set aside, and no further call is made for it
  - blocking: F-23 with no size from the source, the `min_face_px` check is repeated on the downloaded original before the copy is made, and a face too small sets it aside
  - blocking: F-23 `ModelUnavailable`, `CapReached` or `TimeBudgetReached` stops the teacher cleanly: finished portraits stay published, nothing is set aside for it, and the result says why
  - blocking: F-23 `make_draft` writes no portrait, candidate or `changes` row
  - blocking: F-23 `draft_original` drafts one given copy with a note and a fresh copy (the attempt counted up), and publishes it with `replaces` or `replaces_waiting` when given
- Test data: a stub world for three teachers in `tests/fixtures/f23/` (recorded source responses, canned model answers, stubbed restore adapters and images), served through the product's replay client (F-06) and `stub_model_client` (F-17); F-25, F-26, F-28 and F-48 reuse it
- Side effects: none
- Parkable: no
- Size: L
- Stop if: a check needs a model answer the stub world can't give: ask for the fixture rather than fake it in the product code


### F-25: Queue, schedule, turns on the worker card and run reports
- Phase: 5
- Goal: Run the queue and the nightly: sync, queue the teachers due a search, take requests first, take turns on the worker card, resume after a stop, stop at a cap or the night's time budget, track the first pass and write each run's report. The nightly is started by `portraits run --nightly`, which the workstation's `portraits-nightly.timer` runs; there are no environments. Main example: on a fake clock, a teacher searched 35 days ago is queued and one searched 10 days ago isn't. Failure example: a run killed mid-teacher (SIGTERM, as a stop or a UPS battery stop sends) that repeats a model call on restart fails the card. It creates:
  - `teachers_due(db, now, settings) -> list[str]`, `plan_run(ctx, opts) -> RunPlan` (with the estimated cloud spend and worker-card time) and `run_queue(ctx, opts) -> RunReport` in `src/portraits/pipeline/run.py`;
  - `nightly(ctx) -> NightlyResult` in `src/portraits/pipeline/nightly.py`: wait for a turn, sync, queue the teachers due, run the queue, copy the database into `/archive/portraits/System/` (SQLite's backup API, the last 14 kept), each step named in the result; F-58 and F-45 add their steps here;
  - `worker_card_turn(ctx)` (a context manager) and `should_pause(ctx) -> str | None` in `src/portraits/pipeline/turns.py`: the marker `busy.d/portraits` holding the process id; wait while a `sermon`, `music` or `library` marker with a live process exists, ignoring a marker whose process is gone; pause before the next step while `call-on` exists; give up after `worker_card.max_wait_minutes` with "no turn tonight". The marker folder and the call marker are paths in settings (`/run/workstation/busy.d/`, `/run/workstation/call-on`), so tests use a temp dir;
  - the job registry `src/portraits/pipeline/jobs/__init__.py` (loads every module in the folder; each exports `KIND` and `run(ctx, job)`), and the job kind `teacher` in `src/portraits/pipeline/jobs/teacher.py`;
  - the command `portraits run [--teachers ID[,ID…]] [--limit N] [--max-usd N] [--until HH:MM] [--dry-run] [--nightly] [--json]` in `src/portraits/cli/commands/run.py` (exit codes 0 ok, 1 error, 2 usage, 75 busy: another run holds the lock, or no turn on the worker card).
- Covers: RUN-02, RUN-03, RUN-04, RUN-08, RUN-15, RUN-16 (the database copy), OUT-06
- Defers: IN-06 (requests polled and handled: F-45), OUT-15 (packages made after the run: F-58)
- Depends on: F-23, F-31
- Owner input: none
- Owns: `src/portraits/pipeline/run.py`, `src/portraits/pipeline/nightly.py`, `src/portraits/pipeline/turns.py`, `src/portraits/pipeline/jobs/__init__.py`, `src/portraits/pipeline/jobs/teacher.py`, `src/portraits/cli/commands/run.py`
- Reads: `brain/spec/requirements.md` RUN-02, RUN-03, RUN-04, RUN-08, RUN-13, RUN-15, RUN-16, OUT-06; `AI-Workstation/plan/library-pipeline-in-hermes.md` (rules it keeps); `brain/decisions.md` D-53, D-59, D-75
- Rulings: 2026-12-12 (Neon's round 2): `make_copy` lets `CapReached` out, as it does `TimeBudgetReached`: the run stops cleanly at a `night`, `month` or `first_pass` cap and skips only the teacher at `teacher_run`, never setting the photograph aside for it. A photograph that can't be used raises `ValueError` from `crop_transform` or `working_region`, `ImageTooLargeError`, or Pillow's `OSError`: the teacher job treats those as an unusable photograph and goes on, without a broad `except ValueError` that would hide bugs (a small `UnusablePhoto(ValueError)` subclass is the clean way). The run sets `runs.started` when it inserts the run (the night caps find their window from it).
- Checks:
  - blocking: F-25 on a fake clock, a teacher searched 10 days ago isn't queued, and one searched 35 days ago is
  - blocking: F-25 a full teacher is queued monthly, and only new candidates are looked at; with `research_full_teachers` off, it isn't queued
  - blocking: F-25 a queued `request` job (a stand-in kind registered by the test) is claimed before queued teachers
  - blocking: F-25 `run --nightly` syncs, queues the teachers due, runs the queue and copies the database into `System/`, and a second run started while one runs exits at once with code 75, saying one is running
  - blocking: F-25 the run writes `busy.d/portraits` with its process id while it works and removes it on exit, also after SIGTERM
  - blocking: F-25 a live `sermon`, `music` or `library` marker makes the run wait before using the worker card; a marker whose process is gone is ignored; past the wait limit the run ends with "no turn tonight" and spends nothing
  - blocking: F-25 while `call-on` exists, the run pauses before its next step and goes on when it's gone
  - blocking: F-25 SIGTERM mid-teacher ends the run cleanly after the current step; restarting resumes with no repeated model call (stub call counts)
  - blocking: F-25 reaching a cap, `--max-usd`, the night's time budget or `--until` stops the run cleanly; finished portraits stay published, and the report says which stopped it
  - blocking: F-25 the first `--nightly` sets `first_pass_state` to `active`; while it's `active`, cloud spend is booked to `first_pass` and the night cap doesn't apply; it becomes `done` when the queue first empties or `first_pass` spend reaches $100, after which spend is `regular`
  - blocking: F-25 `run --dry-run` shows the plan, the estimated cloud spend and worker-card time, and queues nothing
  - blocking: F-25 a snapshot of the fixture run's report covers every field of OUT-06, stored in `runs` and printed by `--json`
- Test data: F-23's stub world, read-only from `tests/fixtures/f23/`; a temp dir standing in for `/run/workstation/`
- Side effects: none
- Parkable: no
- Size: L


### F-48: Later runs: better copies, turn-downs, corrections
- Phase: 5
- Goal: On later runs, offer clearly better copies and higher-ranked photographs, bring back a turned-down photograph only when allowed, and never overwrite the library's corrections. Main example: a copy twice the size of an approved portrait's original becomes a new waiting portrait with `replaces` set, and the approved one is untouched. Failure example: a photograph turned down as `do_not_use` coming back on a later run fails the card. It creates: `better_copy_offers(ctx, teacher, photographs) -> list[Offer]` and `full_slots_offer(ctx, teacher, photographs) -> Offer | None` in `src/portraits/pipeline/offers.py`, which `process_teacher` (F-23) calls on later runs.
- Covers: PIP-17, PIP-18, OUT-07
- Defers: none
- Depends on: F-23, F-25
- Owner input: none
- Owns: `src/portraits/pipeline/offers.py`, `src/portraits/pipeline/teacher.py` (to call them)
- Reads: `brain/spec/requirements.md` PIP-14, PIP-16, PIP-17, PIP-18, OUT-07; `brain/decisions.md` D-59, D-61
- Checks:
  - blocking: F-48 a 2× better copy of an approved portrait's original becomes a new waiting portrait with `replaces` set, and the approved one is untouched
  - blocking: F-48 a better copy of a waiting portrait's original replaces it: the old one becomes `replaced` with `replaced_by` set, keeping its files
  - blocking: F-48 a photograph turned down for `quality` comes back once, as a 2× better copy, and not a second time
  - blocking: F-48 one turned down as `not_this_teacher` or `do_not_use` never returns
  - blocking: F-48 with all slots full, PIP-16 is re-run over the three and a new photograph; when the new one is chosen and the one left out is approved and not main, it's offered with `replaces` set to that one
  - blocking: F-48 when the one left out is waiting, or the main portrait, nothing is offered, and a photograph PIP-16 wouldn't choose isn't offered
  - blocking: F-48 only one such offer per teacher is open at a time, and an open offer doesn't take a slot
  - blocking: F-48 a date and best-known flag corrected by the library survive a re-run
- Test data: F-23's stub world over three runs, read-only; the library's decisions set in the database by the tests (F-45 isn't needed)
- Side effects: none
- Parkable: no
- Size: M


### F-58: Delivery packages
- Phase: 5
- Goal: Turn each finished portrait into a delivery package in `/archive/portraits/Outgoing/`, which the workstation's ship account sends to the library's intake bucket. A package is never changed once made; its manifest is written last and checked by F-03's validator first. Main example: a published portrait becomes `Outgoing/<teacher_id>/<portrait_id>-v1/` holding `original.<ext>`, `white-1000.png`, `white-500.png`, `bw-1000.png` and `bw-500.png` (and the optional `original-view.png`, `enhanced.png` and `mask.png`, as the contract allows), then `manifest.json` ("nexus portraits package 1"), which validates. Failure example: a package whose manifest fails the validator gets no manifest, so it's never shipped, and the report names the portrait and the field. It creates:
  - `make_packages(ctx) -> DeliverReport` (every `changes` entry after the cursor kept in `app_settings`, key `deliver_cursor`, that needs the library: a portrait published, and an outbox item answered) and `write_package(ctx, portrait_id) -> Path` and `write_answer(ctx, item_id) -> Path` (`Outgoing/_answers/<item_id>.json`, "nexus portraits answer 1", written under a temporary name and renamed, never changed) in `src/portraits/delivery/package.py`;
  - the migration `src/portraits/db/schema/0101_f58_packages.sql`, which adds to F-04's `packages` table the columns it lacks (teacher, kind, request, version `N`, manifest SHA-256), never dropping or renaming one;
  - the command `portraits deliver [--json]` in `src/portraits/cli/commands/deliver.py`;
  - the `deliver` step at the end of `nightly()` (after the run, before the database copy), behind `delivery.after_nightly` (on).
- **What a package says** (the contract's fields, F-03): the portrait from F-24's `portrait_record` (never its status or `main`: the library keeps those), with `recipe_hash`, `attempt`, `made_with.enhance_route` (`local_chain`, `edit_fallback`, `cloud_edit` or `none`), `models`, `cost_usd`, `check.notes` and each file's `licence_kind`; `replaces` for an offer in place of an approved portrait, or `replaces_waiting` for a remake or better copy that replaces a waiting one at once (OUT-07), never both; `request_id` when it answers an outbox request; `supersedes` only for a re-issue of the same portrait (a corrected record, possibly with the same files), which gets the next version, `<portrait_id>-v<N+1>`, and names the earlier version's folder.
- Covers: OUT-15, OUT-11, OUT-07
- Defers: OUT-16 (decisions polled: F-45), RUN-13 (shipping is the workstation's ship account)
- Depends on: F-03, F-24, F-25
- Owner input: none
- Owns: `src/portraits/delivery/package.py`, `src/portraits/cli/commands/deliver.py`, `src/portraits/db/schema/0101_f58_packages.sql`, `src/portraits/pipeline/nightly.py` (to add the deliver step)
- Reads: `brain/spec/requirements.md` OUT-07, OUT-11, OUT-15, SRC-11; `brain/contracts/portraits-package.schema.json`, `portraits-package.md` and `portraits-package.sample.json`; library-pipeline's `contracts/package.schema.json` (branch `origin/library-ai-handoff`, the model followed)
- Checks:
  - blocking: F-58 a published portrait becomes one package named `<portrait_id>-v1`, with the original and the four versions (and the optional files present), each file's SHA-256 and size in the manifest, and the folder passes F-03's `validate_package_folder`; a re-issue with a corrected record and the same files becomes `<portrait_id>-v2`, with `supersedes` naming `<portrait_id>-v1`
  - blocking: F-58 the manifest is written last, under a temporary name renamed into place; a stop before it leaves a folder without `manifest.json`, which a later `deliver` finishes
  - blocking: F-58 a package folder is never changed: running `deliver` again makes nothing new, and a file changed in an existing package is reported and left alone
  - blocking: F-58 a remake that replaced a waiting portrait carries `replaces_waiting`; an offer for an approved portrait carries `replaces`; no package carries both, and none carries a status or `main`
  - blocking: F-58 each answered outbox item gets `Outgoing/_answers/<item_id>.json`, valid as "nexus portraits answer 1": `done` with `result_portrait_id` (whose package carries the same `request_id`), `refused` with its code, or `conflict`; an answer file is never rewritten
  - blocking: F-58 a manifest failing the validator is never written; the report names the portrait and the field, and the cursor doesn't pass that entry
  - blocking: F-58 trial files, the owner's examples and failed portraits never become packages (D-13)
  - blocking: F-58 `portraits deliver --json` lists the packages made and skipped; `nightly()` runs it after the run
- Test data: portraits published by F-24 in a temp-dir store; F-03's sample packages, read-only
- Side effects: migration
- Parkable: no
- Size: M
- Stop if: the package contract's name pattern isn't `<portrait_id>-v<N>` (a contract question: ask, never edit the contract)


### F-45: The library's decisions and requests: poll and apply
- Phase: 5
- Goal: Ask the library for its decisions and requests, apply each once, and handle requests ahead of the queue. The tool polls `GET <library.api_base>/api/v2/portraits/outbox?after=<cursor>&limit=<n>` with the portraits key through `net/client.py`, oldest first, following `next_cursor` while `more` is true; the library never reaches the workstation. It polls at the start of every run and at least hourly (`portraits poll` is light and never uses the worker card; the workstation schedules the hourly call). Main example: an approve item makes the portrait `approved`, in its history, and the cursor moves past it. Failure example: the same item polled again (its library-made id already applied) changes nothing and is counted as a duplicate. It creates:
  - `poll_outbox(ctx) -> PollReport` and `apply_item(ctx, item) -> ApplyResult` in `src/portraits/delivery/outbox.py`; the cursor is kept in `app_settings` (key `outbox_cursor`) and moves in the same transaction as the items it covers;
  - `handle_request(ctx, request_id) -> RequestOutcome` in `src/portraits/pipeline/requests.py`, run by the job kind `request` (`src/portraits/pipeline/jobs/request.py`, priority over teachers);
  - the command `portraits poll [--json]` in `src/portraits/cli/commands/poll.py`;
  - the `poll` step at the start of `run_queue` for every run and in `nightly()`, after the sync and before the teachers are queued.
- **What each item does** (IN-06, IN-07; the rules of the old API, carried over):
  - `approve` (naming its `package`): `approved`; with `replaces`, the swap: the old one `replaced`, `replaced_by` set, `main` passing to the new one if the old one was main;
  - `turn_down` with its reason: `turned_down`, the photograph set aside (PIP-11, PIP-17); turning down the main portrait clears `main`;
  - `set_main`: only an approved portrait; the previous main unset;
  - `correct`: the approximate date or best-known flag replaced, never overwritten later (PIP-18);
  - `try_again`: the note's kind from F-57; `crop` or `outline` is answered refused (`crop_note`, `outline_note`), suggesting `another_original`; otherwise a `request` job drafts a fresh copy with the note (F-23's `draft_original`): on a waiting portrait it replaces it at once (`replaces_waiting`); on an approved one it's offered with `replaces`;
  - `another_original`: the portrait `turned_down` (reason `other`), its photograph set aside, the teacher queued;
  - `try_link`: the link read in SRC-04's forms without fetching the page, then fetched with its source's `fetch_by_id` (F-09's registry); a link outside SRC-04's forms is refused `bad_link`; a link to a source that isn't registered is refused `no_candidates`.
  - **Answers** ("nexus portraits answer 1"): a request ends `done` (its portrait's package carries `request_id`) or `refused` with one of the contract's nine codes (IN-06's eight and `bad_link`, for a link outside SRC-04's forms). An item naming an unknown teacher or portrait, or one that can't apply in the portrait's state (set_main on a waiting portrait, a `try_again` on a turned-down or replaced one), is answered `conflict`, and nothing changes. A request stopped by the time budget or a missing turn waits for the next run; it isn't refused. Every answer becomes a `changes` entry, so F-58 writes it.
- Covers: OUT-16, IN-06, IN-07, IN-08, SRC-04
- Defers: PIP-17 (offers on later runs: F-48)
- Depends on: F-03, F-09, F-23, F-25, F-57, F-58
- Owner input: none
- Owns: `src/portraits/delivery/outbox.py`, `src/portraits/pipeline/requests.py`, `src/portraits/pipeline/jobs/request.py`, `src/portraits/cli/commands/poll.py`, `src/portraits/pipeline/nightly.py` and `src/portraits/pipeline/run.py` (to add the poll step)
- Reads: `brain/spec/requirements.md` IN-06, IN-07, IN-08, OUT-07, OUT-16, PIP-14, SRC-04; `brain/contracts/portraits-outbox.schema.json` and its sample (F-03 copies the contracts into `contracts/` and validates them); the answer form in `brain/contracts/portraits-package.schema.json`; `brain/handoffs/library-api.md`; `brain/decisions.md` D-61, D-76
- Checks:
  - blocking: F-45 the poll sends the portraits key (`LIBRARY_PORTRAITS_KEY` from the secrets) as a bearer token to the library's host only, pages with `after`, `limit` and `next_cursor` until `more` is false, and validates every item against the outbox contract (a fake outbox on loopback)
  - blocking: F-45 approve, turn_down (each reason), set_main and correct change the portrait as IN-07 says, appear in its history, and rewrite its `record.json`
  - blocking: F-45 approving a portrait with `replaces` makes the old one `replaced`, with `replaced_by` set; when the replaced one was main, `main` passes to the new one
  - blocking: F-45 turning down the main portrait clears `main`, and the teacher has none
  - blocking: F-45 an item whose id was already applied changes nothing and counts as a duplicate; a reused id with different content is answered `conflict` and not applied
  - blocking: F-45 a 410 (`cursor_too_old`) makes the poll ask again without `after`, and the items already applied are skipped by their ids; a 401 or 403 stops the poll, naming the error code, and keeps the cursor
  - blocking: F-45 the cursor moves only with the items it covers: a stop mid-page, then a new poll, applies each item exactly once
  - blocking: F-45 an invalid item (a turn-down without a reason) is recorded as invalid with the failing field, and the poll goes on past it
  - blocking: F-45 a `try_link` in each of SRC-04's forms is read without fetching the page, and queued; a link outside SRC-04's forms is refused `bad_link`; a link to a source that isn't registered is refused `no_candidates`
  - blocking: F-45 a `try_again` whose note the stubbed model judges `crop` or `outline` is refused with that code; a `restoration` note is passed on to the draft, and "the line cuts off the left ear" counts as restoration
  - blocking: F-45 a `try_again` on a waiting portrait replaces it when done; on an approved one, the new draft is offered with `replaces`, and the approved one (and `main`) stays until the library approves the new one
  - blocking: F-45 `another_original` makes the portrait `turned_down` (reason `other`) and queues the teacher; an item naming an unknown teacher or portrait, set_main on a waiting portrait, and a request on a turned-down or replaced portrait are answered `conflict`, changing nothing
  - blocking: F-45 each request ends `done` with a new portrait or `refused` with one of the nine codes, and each answer is a `changes` entry that F-58 writes; each refusal code has a fixture
  - blocking: F-45 with the library not answering, the poll reports it, keeps its cursor, and the night's run goes on
  - blocking: F-45 the key never appears in a log line, report or `--json` output (a fake key is scanned for)
- Test data: a fake outbox on loopback (made in the tests; F-05 builds the reusable one later), canned note answers, F-23's stub world (read-only)
- Side effects: none
- Parkable: no
- Size: L


### F-05: Library stand-in
- Phase: 5
- Goal: A small program that plays the library from the other side: a fake intake that takes packages from an `Outgoing/` folder as the ship account would deliver them, and a fake outbox server on loopback that hands out decisions and requests with the portraits key. Tests and the end-to-end gate (F-26) use it; the owner can run it on the workstation. Main example: it takes every finished package, checks the manifest with the contract and every file's SHA-256 and size, and lists what the library's queue would hold; then it serves one decision and one request of each kind and reads the tool's answers from `Outgoing/_answers/`. Failure example: a package whose file doesn't match its SHA-256 is refused, naming it. It creates: `LibraryStandin(key, intake_dir)` in `tools/library_standin.py`, with `start()` and `stop()` (the outbox on `127.0.0.1`, a free port, `GET /api/v2/portraits/outbox?after=&limit=` answering `{contract, items, next_cursor, more}` by "nexus portraits outbox 1", 401 `key_off` without the key, 410 `cursor_too_old` on demand), `url`, `add_decision(...)`, `add_request(...)`, and `intake(outgoing_dir) -> IntakeReport` (packages without a manifest skipped as unfinished; each package taken once; `replaces_waiting`, `replaces` and `supersedes` applied to its queue; answers in `_answers/` matched to its items, and a done answer to the package carrying the same `request_id`); run as `python tools/library_standin.py --outgoing <dir> [--port N] --key <key>`.
- Covers: OUT-10, AC-03
- Defers: none
- Depends on: F-03, F-45
- Owner input: none
- Owns: `tools/library_standin.py`
- Reads: `brain/spec/requirements.md` OUT-10, OUT-15, OUT-16, IN-06, IN-07, IN-08, AC-03; `brain/contracts/portraits-package.schema.json` (with its answer form) and `portraits-outbox.schema.json`; `brain/decisions.md` D-13, D-76
- Checks:
  - blocking: F-05 on F-03's sample packages copied into a temp `Outgoing/`, the intake takes each finished package once, checks every file's SHA-256 and size, and skips a folder without `manifest.json`
  - blocking: F-05 a package whose file doesn't match its SHA-256, or whose manifest fails the contract, is refused, naming it
  - blocking: F-05 a package with `replaces_waiting` takes the place of the waiting portrait it names in the stand-in's queue; one with `replaces` waits beside the approved portrait it would replace; one with `supersedes` replaces the same portrait's earlier package
  - blocking: F-05 an answer that fails "nexus portraits answer 1", or names an item the stand-in never sent, is refused, naming it
  - blocking: F-05 the outbox pages its items oldest first with `next_cursor` and `more`, by the outbox contract, and answers 401 without the key
  - blocking: F-05 `tools/library_standin.py` imports nothing from `src/portraits/` except the contract validator (`portraits.delivery.contract`)
- Test data: the contracts' samples (`contracts/`, copied by F-03), read-only
- Side effects: none
- Parkable: no
- Size: S


### F-28: The trial and the side-by-side, offline
- Phase: 5
- Goal: Build the two comparisons Phase 6 runs on the workstation, offline with stubs: **the side-by-side** (AC-07), which runs each model step on the same inputs with the local and the cloud backend and reports their agreement; and **the recipe trial** (TRI-01..TRI-09), which picks the set from a survey report, drafts each original by each enhance route with and without the blend, scores them, chooses the winner and writes the board's data for the nexus-ai app. Main example: from a fixture survey report and canned answers, the trial's result names the winner by TRI-04, and the board shows every contender side by side; the side-by-side's result gives each step's agreement and a verdict by AC-07's rule. Failure example: a stubbed trial that touches the portraits, candidates, changes or packages tables, or writes into `Outgoing/`, fails the card. It creates:
  - `pick_trial_set(survey_report, examples) -> list[TrialItem]` in `src/portraits/pipeline/trial_set.py`;
  - `run_trial(ctx, opts) -> TrialResult` and `choose_winner(scores) -> Winner` in `src/portraits/pipeline/trial.py` (contenders: the enhance routes F-19 knows, the cloud one only when it's on; each with and without the blend; drafts through F-23's `make_draft` with a forced route and blend; a `--examples` mode for the owner's three originals, under `trial_examples`);
  - `run_side_by_side(ctx, opts) -> SideBySideResult` in `src/portraits/pipeline/side_by_side.py` (for each check step, the same inputs to both backends, the verdicts compared; for the enhance step, the local chain's draft against the cloud edit's, each scored by the draft check; a fixed set of sample notes for note kind), with the migration `src/portraits/db/schema/0102_f28_side_by_side.sql` (table `side_by_side_items`);
  - `write_board(ctx, trial_run_id) -> Path` in `src/portraits/pipeline/board.py`: `board.json` and its images (each draft on the dark page colour, as PNG) in `/archive/portraits/trial/<trial_run_id>/`, beside `result.json`; the nexus-ai app shows them (no web page, no server);
  - the command `portraits trial [--side-by-side] [--examples] [--count N] [--json]` in `src/portraits/cli/commands/trial.py`.
- Covers: TRI-01, TRI-03, TRI-04, TRI-05, TRI-07, TRI-09, AC-07 (the machinery)
- Defers: TRI-02 (the real set, from the workstation's survey: F-52), TRI-06 (written into the settings: F-50), TRI-08 (the examples: F-29), AC-07 (run and switched: F-60)
- Depends on: F-21, F-23, F-25, F-38, F-57
- Owner input: none
- Owns: `src/portraits/pipeline/trial.py`, `src/portraits/pipeline/trial_set.py`, `src/portraits/pipeline/side_by_side.py`, `src/portraits/pipeline/board.py`, `src/portraits/db/schema/0102_f28_side_by_side.sql`, `src/portraits/cli/commands/trial.py`
- Reads: `brain/spec/requirements.md` TRI-01..TRI-09, AC-07, PIP-13, PIP-20, PIP-24, PIP-25; `brain/decisions.md` D-47, D-56, D-79; `design/portraits/README.md`
- Checks:
  - blocking: F-28 the set picked from a fixture survey report covers every case in TRI-02
  - blocking: F-28 each contender runs on each original, with and without the blend; the cloud contender only when `models.cloud.enabled` is on
  - blocking: F-28 the winner follows TRI-04: the best total score, or the cheaper (local counts as free) within 5%
  - blocking: F-28 the trial's result holds the winner, every score, cost and worker-card time, the engraving results and PIP-20's re-measured thresholds, in the shape F-50 reads (`result.json`)
  - blocking: F-28 the side-by-side gives, per step, the inputs compared, both answers, the agreement rate and a verdict by AC-07's rule, in `result.json`
  - blocking: F-28 a stubbed trial or side-by-side leaves the portraits, candidates, changes and packages tables and `Outgoing/` unchanged; its files are under `trial/<trial_run_id>/`
  - blocking: F-28 the trial stops cleanly at its $27 sub-budget, the examples at $3 and the side-by-side at $10 (stubbed costs), and each resumes from its cache
  - blocking: F-28 `--examples` reads the owner's originals and targets from `design/portraits/` and never publishes or packages them (D-13)
  - blocking: F-28 `board.json` has a row per original with every contender, each beside its no-blend version, the examples, the scores, cost and time, and the winner marked; every image it names exists and is a PNG on the dark page colour (`check_page_rgb`)
  - blocking: F-28 the runs take turns on the worker card like a nightly run (F-25's `worker_card_turn`)
- Test data: a fixture survey report and canned model answers; F-23's stub world, read-only
- Side effects: migration
- Parkable: no
- Size: L


### F-59: The nexus-ai interface
- Phase: 5
- Goal: Give the nexus-ai app's Portraits section (built by the workstation's planning, D-77) everything it needs from the tool, as JSON: one status answer, a schema for every command's `--json` output, and a fixed list of what the app may call. No web pages and no server. Main example: `control.status(ctx)` on a fixture database answers what's running, the last run, the spend and worker-card time against their budgets, and what's waiting for the owner, and validates against its schema. Failure example: a module in `src/portraits/` that opens a listening socket fails the card. It creates:
  - `status(ctx) -> dict` in `src/portraits/control.py`: running or not (the run, the teacher in progress, since when, the marker), the last run (when, what it did, how it ended), cloud on or off, spend (tonight, this month, the first pass) against the caps, worker-card time tonight against its budget, packages made and not yet taken, the recipe and code versions, and **waiting for you**: teachers to identify (IN-13), held originals (SRC-02), bad rows in the authors list (IN-02), stuck jobs, outbox conflicts and invalid items, packages that failed the validator, and the latest trial or side-by-side with the path of its `board.json`;
  - the schemas `src/portraits/cli/schemas/<command>.schema.json` for `sync`, `survey`, `run`, `trial`, `deliver`, `poll`, `status` and `doctor`, and `src/portraits/cli/schemas/status.schema.json` for `control.status`;
  - `src/portraits/cli/schemas/app-calls.json`: the fixed list of what the app may run, each marked `owner_tap` (starts, spends or ships: `run`, `trial`, `survey`, `deliver`, `poll`; and, for the workstation's control-socket helper, which units each tap starts or stops: `portraits-run.service` with `--teachers`, `--limit`, `--max-usd` and `--until`, `portraits-trial.service`, `portraits-survey.service`, `portraits-poll.service`, `portraits-nightly.timer` on or off, and the shipping step run by the workstation's existing `library-ship` account (proposed; Q-30); the units themselves are written by the workstation's planning, never by a card) or `read_only` (`status --json`, `doctor --json`, `run --dry-run --json`), and which of them Hermes may use (only `read_only` ones);
  - `docs/nexus-ai-interface.md`: the same, in plain words, for the workstation's planning (the hand-off it builds the section from): what each tap runs, what the section shows, that portraits show on the dark page colour.
- Covers: RUN-14
- Defers: RUN-13 (the units, the control socket's helper and the install are the workstation's), RUN-05 (`status` and `doctor` commands: F-22)
- Depends on: F-25, F-28, F-31, F-38, F-45, F-58
- Owner input: none
- Owns: `src/portraits/control.py`, `src/portraits/cli/schemas/`, `docs/nexus-ai-interface.md`
- Reads: `brain/spec/requirements.md` RUN-13, RUN-14, RUN-15, OUT-06, IN-02, IN-13, SRC-02; `AI-Workstation/plan/library-pipeline-in-hermes.md`; `AI-Workstation/brain/hermes-architecture.md` (the control line, what Hermes may do); `brain/decisions.md` D-77
- Checks:
  - blocking: F-59 `control.status()` on a fixture database answers every field above and validates against `status.schema.json`; with nothing running and no runs yet, it answers an empty state
  - blocking: F-59 the `--json` output of `sync`, `survey`, `run`, `trial`, `deliver` and `poll`, on fixtures, validates against its schema
  - blocking: F-59 every entry in `app-calls.json` names a command that exists, and every command that starts, spends or ships is `owner_tap` and not allowed to Hermes
  - blocking: F-59 `status` makes no network call and writes nothing (it can run while a run holds the database, WAL)
  - blocking: F-59 no module in `src/portraits/` imports `http.server`, `socketserver` or a web framework, or binds a listening socket
  - blocking: F-59 no secret, and no fake secret, appears in the status answer
- Test data: a fixture database with runs, spend, waiting items and a trial; the commands' fixtures from their cards, read-only
- Side effects: none
- Parkable: no
- Size: M


### F-22: Commands, `status` and `doctor`
- Phase: 5
- Goal: Finish the command-line tool with `doctor` and `status`. Main example: `doctor` reports the settings, each secret's presence, the paths, the database, the local model server, ComfyUI, the model files, each source's and the library's reachability, and spends nothing. Failure example: `doctor` with a secret missing exits non-zero, naming it and never showing a value. There are no `keys` or `password` commands (D-76, D-77). It creates: `run_doctor(ctx) -> DoctorReport` in `src/portraits/doctor.py`, and the commands `portraits doctor [--network] [--json]` and `portraits status [--json]` (`src/portraits/cli/commands/doctor.py`, `src/portraits/cli/commands/status.py`; `status` prints `control.status()`).
- **What `doctor` checks:** the settings load; each secret present by name (`GITHUB_TOKEN`, `LIBRARY_PORTRAITS_KEY`, `USER_AGENT_CONTACT`; `OPENROUTER_API_KEY` only when the cloud is on); the paths exist and are writable by this account (`/fast/db/portraits`, `/scratch/portraits-work`, `/archive/portraits`, the marker folder); the database opens in WAL and its migrations are current; the local server answers `/v1/models` with the set model; ComfyUI answers when the edit fallback is on; the model files named in settings (YuNet, the Real-ESRGAN and BiRefNet files) are present with their SHA-256 from settings, and onnxruntime and `cv2.FaceDetectorYN` load; with `--network` only: each source and the library's outbox (`library.api_base`, or `LIBRARY_API_URL`) answer (a read only, no item applied, the cursor unchanged), and OpenRouter answers when the cloud is on.
- Covers: RUN-05, RUN-12
- Defers: none
- Depends on: F-17, F-19, F-45, F-59
- Owner input: none
- Owns: `src/portraits/doctor.py`, `src/portraits/cli/commands/doctor.py`, `src/portraits/cli/commands/status.py`
- Reads: `brain/spec/requirements.md` RUN-04, RUN-05, RUN-12, RUN-13, IN-11; `brain/spec/architecture.md` (secrets, paths)
- Checks:
  - blocking: F-22 `doctor` reports each item above (with `--network`, sources and the library replayed; the model server and ComfyUI faked on loopback), and exits non-zero on a problem, naming it; without `--network` it makes no request beyond loopback
  - blocking: F-22 `doctor` makes no model call, no paid call, applies no outbox item and writes nothing
  - blocking: F-22 a missing secret is named, and no fake secret's value appears in any output
  - blocking: F-22 `doctor --json` and `status --json` validate against F-59's schemas
  - blocking: F-22 `status` shows the queue, recent runs, spend and what's waiting, from a fixture database
- Test data: F-59's fixture database (read-only); replayed source and library answers
- Side effects: none
- Parkable: yes
- Size: S


### F-26: End-to-end offline run
- Phase: 5
- Goal: Prove it: one full offline run, from the authors list to packages taken by the library stand-in, the stand-in's decisions and requests polled back, and the next run's response, with stubs. Main example: six teachers sync, a run publishes portraits for those with candidates, `deliver` makes their packages, the stand-in takes them all, and the next nightly handles the library's requests first. Failure example: a fake secret appearing in any file, package, log line or JSON output the run produced fails the card. This is Phase 5's gate card; the verifier adds its tests here. It creates nothing: it's a gate.
- Covers: AC-01, AC-02, AC-03, RUN-07
- Defers: none
- Depends on: F-05, F-22, F-48
- Owner input: none
- Owns: none
- Reads: `brain/spec/requirements.md` SRC-08, SRC-12, IN-11, RUN-07, OUT-15, OUT-16, AC-01, AC-02, AC-03; the contracts
- Checks:
  - blocking: `pytest` (the full suite)
  - blocking: F-26 a fixture `authors.csv` with six teachers syncs, and `run --nightly` publishes portraits for those with candidates, each record complete (SRC-08), and makes a package for each, which the stand-in takes (every manifest valid, every SHA-256 matching)
  - blocking: F-26 the stand-in then approves one portrait, turns one down as `not_this_teacher`, sets a main portrait, and sends a `try_again` and a `try_link`
  - blocking: F-26 the next nightly polls them, applies each once, handles the requests first, skips the teacher whose slots are full, never tries the turned-down photograph again, and writes the answers and new packages, which the stand-in matches to its items (the remake's package carries `replaces_waiting` and the `request_id`; a refused `try_link` has its answer)
  - blocking: F-26 the rights log has one row per original considered, and a second run adds no duplicates and no packages
  - blocking: F-26 every network request went to a replayed source, GitHub's replay or the stand-in on loopback
  - blocking: F-26 a scan of every file, package, log line and `--json` output the run produced finds none of the fake secrets
- Test data: F-23's stub world, extended to six teachers; the stand-in (F-05)
- Side effects: none
- Parkable: no
- Size: M


---

## Phase 5b: The owner's view

Added 2026-12-12 at the owner's request (D-85..D-89, T-28): the cut-out photo, the tool's own added teachers and their import, preferred versions, browsing and downloads, and queueing teachers for tonight, all for the nexus-ai app's Portraits section. Built on `phase/5b-owners-view` (from `phase/5-pipeline`'s tip, with `main` merged in for these notes), by the same process as Phase 5, before the workstation install (D-89).

**Order:** F-63, F-64, F-65 and F-67 share no files and are built side by side; **F-63 merges first** (it brings the packaged copy of the package contract in line with `brain/contracts/`, which F-03's check compares). Then F-66, F-68 and the gate F-69.

**Expected rulings.** Adding two files to every portrait (D-85) makes some locked tests of earlier cards wrong where they count a portrait's files or a draft's images (seven files, four versions). Those are D-85's consequence: the conductor rules them, and each card's test author changes its test, as in Neon's rounds.

### F-63: The cut-out photo
- Phase: 5b
- Goal: Every portrait gets a cut-out photo beside its halftones (STY-10). Main example: `render_portrait` on Phase 3's fixture with a usable enhanced copy returns six images, the four versions unchanged byte for byte and `cutout-1000` and `cutout-500`, whose alpha is the master's figure and whose pixels come from the copy; `publish_portrait` stores ten files, and the package carries the two new ones and validates. Failure example: a cut-out with any opacity where the master's figure is zero fails `check_cutout`, and the portrait isn't published (as F-41's checks do). It creates:
  - in `src/portraits/imaging/versions.py`: `cutout_version(frame_rgb, figure) -> np.ndarray` (1,000 px RGBA, alpha from the figure) and `check_cutout(rgba, master) -> list[str]`; the 500 px copy by the existing `small()`;
  - in `src/portraits/imaging/blend.py`: a colour sampling of the enhanced copy into the frame through its alignment, beside `copy_in_frame` (no blur: a photograph, not a tone layer);
  - in `src/portraits/imaging/recipe.py`: `render_portrait` adds `cutout-1000` and `cutout-500` to `images`, with the source STY-10 names: the copy when the blend used it, else the original in colour, else (a printed screen found and no copy) the descreened grey;
  - in `src/portraits/pipeline/portrait.py`: `VERSIONS` and `ROLES` gain the two; their file entries carry the original's licence and credit like the other versions (SRC-11);
  - `src/portraits/contracts/portraits-package.schema.json`: copied byte for byte from `brain/contracts/` (the two optional roles, D-85).
- Covers: STY-10, OUT-11, OUT-15
- Defers: none
- Depends on: F-26
- Owner input: none
- Owns: `src/portraits/imaging/versions.py`, `src/portraits/imaging/blend.py`, `src/portraits/imaging/recipe.py`, `src/portraits/pipeline/portrait.py`, `src/portraits/delivery/package.py`, `src/portraits/contracts/portraits-package.schema.json`
- Reads: `brain/spec/requirements.md` STY-03, STY-06, STY-09, STY-10, PIP-05, PIP-13, OUT-11, OUT-15, SRC-11; `brain/contracts/portraits-package.md`; `brain/decisions.md` D-85
- Checks:
  - blocking: F-63 `check_cutout` passes on the cut-out of each Phase 3 fixture, at 1,000 and 500 px: transparent wherever the master's figure is zero (the corners included), opaque inside the face box, the master's size
  - blocking: F-63 with the enhanced copy used, the cut-out's pixels inside the figure match the copy sampled into the frame (a stub copy of one known colour); with no copy, they match the original in the frame; with a screened original and no copy, every visible pixel is grey (R = G = B)
  - blocking: F-63 the four versions are byte for byte what they were before this card on the same inputs, `RECIPE_VERSION` and the recipe hash are unchanged, and F-16's parity checks still pass
  - blocking: F-63 `publish_portrait` stores ten files (nine when no enhanced copy could be made), each listed in the record with its licence and credit; `make_packages` includes both cut-out files, the manifest validates against the contract, and F-05's stand-in takes the package
  - blocking: F-63 the packaged contract is byte for byte `brain/contracts/portraits-package.schema.json` (F-03's check), and the contract's samples still validate
- Test data: Phase 3's fixtures and F-56's stub chain (read-only); F-24's and F-58's fixtures (read-only)
- Side effects: none
- Parkable: no
- Size: M

### F-64: The tool's own added teachers, and importing a list
- Phase: 5b
- Goal: The owner can add teachers who aren't in `authors.csv`, one at a time or from a CSV, and they join the one set of teachers (IN-14, IN-15). Main example: `portraits teacher add --name "Ralph Waldo Emerson" --dates 1803-1882 --key-works "Nature; Essays" --json` stores the entry, makes the teacher `ralph-waldo-emerson` on the `added` list, runs SRC-06a and IN-13 for that teacher (replayed), and answers which rules may search them; when a later `authors.csv` gains Emerson, the sync makes them one teacher with the same id and the authors row's fields. Failure example: adding a name that matches an existing teacher is refused, naming that teacher, and stores nothing. It creates:
  - the migration `src/portraits/db/schema/0103_f64_added_teachers.sql`: the table `added_teachers` (the authors list's fields, `status`, `added`, `teacher_id`) and, on `teachers`, which lists each is on;
  - `src/portraits/teachers/added.py`: `add_teacher(ctx, entry) -> AddResult`, `edit_teacher(ctx, teacher_id, changes) -> AddResult`, `remove_teacher(ctx, teacher_id) -> RemoveResult`, `import_teachers(ctx, path, *, dry_run) -> ImportReport`, each entry checked by F-02's row checks (IN-02, and IN-03's file checks for an import);
  - in `src/portraits/teachers/sync.py`: the sync reads both lists and makes one set (IN-14): a teacher with an active added entry is never marked off the list; on both lists, the authors row's fields win; on the added list only, the entry's fields apply;
  - the commands `portraits teacher add|edit|remove|import` (`src/portraits/cli/commands/teacher.py`), with `import --dry-run` and `import --template` (the template's text in the answer), and their schema `src/portraits/cli/schemas/teacher.schema.json`;
  - the template `src/portraits/teachers/teachers-template.csv` (header and one example row), shipped with the package;
  - the setting `teachers.import_check_limit` (50) in `src/portraits/config.py`.
- Covers: IN-14, IN-15
- Defers: RUN-14 (the app's calls for these: F-68)
- Depends on: F-26
- Owner input: none
- Owns: `src/portraits/db/schema/0103_f64_added_teachers.sql`, `src/portraits/teachers/added.py`, `src/portraits/teachers/sync.py`, `src/portraits/teachers/teachers-template.csv`, `src/portraits/cli/commands/teacher.py`, `src/portraits/cli/schemas/teacher.schema.json`, `src/portraits/config.py` (the one setting), `pyproject.toml` (package-data for the template only)
- Reads: `brain/spec/requirements.md` IN-01..IN-04, IN-12..IN-15, SRC-06; `brain/contracts/teachers-csv.md`; `brain/decisions.md` D-86
- Checks:
  - blocking: F-64 add, edit and remove change the set as IN-14 says; each answer validates against `teacher.schema.json`; a refused entry names its reason (one per IN-02 reason) and stores nothing
  - blocking: F-64 a duplicate of an existing teacher (by id, by name, by alias with compatible years) is refused, naming the teacher
  - blocking: F-64 adding runs SRC-06a and IN-13 for that teacher only, against replayed Wikidata and id.loc.gov answers, with no model call and no spend; the answer says which rules may search them, or what to add
  - blocking: F-64 an added teacher later found in `authors.csv` becomes one teacher with the same `teacher_id`, on both lists, with the authors row's fields; a second sync changes nothing; when the authors row goes, the entry's fields apply again and the teacher stays on the list
  - blocking: F-64 a removed added teacher who isn't on `authors.csv` is marked off the list, isn't queued by the nightly, and keeps their portraits
  - blocking: F-64 `import --dry-run` on a fixture file answers the new rows, the rows matching a teacher (named) and the refused rows (with their row numbers), and changes nothing; the import itself adds the new rows; importing the same file again adds nothing; a file over 1 MB or 2,000 rows, without a header or without `name`, is refused whole; only `teachers.import_check_limit` new teachers are checked at once
  - blocking: F-64 nothing is ever written to library-pipeline (no request to GitHub other than F-31's read)
- Test data: F-31's fixture `authors.csv` and GitHub replay (read-only); new import files; replayed Wikidata and id.loc.gov answers (`record: python -m portraits.net.record F-64`, free public APIs, for Emerson and one name shared by two people)
- Side effects: migration; network (the recording only)
- Parkable: no
- Size: L

### F-65: Preferred versions
- Phase: 5b
- Goal: For each teacher, the owner picks one portrait for each use, `original`, `halftone` and `cutout` (RUN-17). Main example: `portraits prefer charles-fillmore-2 --use cutout --json` sets it; when the library's `try_again` replaces `charles-fillmore-2` with `charles-fillmore-4`, the preference reads as `charles-fillmore-4`; `System/preferred.json` lists each use's files. Failure example: preferring a turned-down portrait is refused; a preferred portrait later turned down no longer counts, and the teacher is listed as needing another choice. It creates:
  - the migration `src/portraits/db/schema/0104_f65_preferences.sql` (`preferences`: teacher, use, portrait, when set);
  - `src/portraits/preferences.py`: `set_preference(ctx, portrait_id, use)`, `clear_preference(ctx, teacher_id, use)`, `preferred(db, teacher_id) -> dict` (each use's portrait after following `replaced_by`, or none with why), `lapsed_preferences(db) -> list` (for the status), `write_preferred_json(ctx)`;
  - the command `portraits prefer <portrait_id> --use original|halftone|cutout [--clear]` (`src/portraits/cli/commands/prefer.py`) and its schema `src/portraits/cli/schemas/prefer.schema.json`;
  - one nightly step after `deliver`, `preferred`, which rewrites `System/preferred.json` (`src/portraits/pipeline/nightly.py`).
- Covers: RUN-17
- Defers: RUN-14 (the app's calls and the status's waiting line: F-68)
- Depends on: F-26
- Owner input: none
- Owns: `src/portraits/db/schema/0104_f65_preferences.sql`, `src/portraits/preferences.py`, `src/portraits/cli/commands/prefer.py`, `src/portraits/cli/schemas/prefer.schema.json`, `src/portraits/pipeline/nightly.py` (the one step)
- Reads: `brain/spec/requirements.md` RUN-17, IN-07, OUT-07, OUT-11, OUT-12, PIP-17; `brain/decisions.md` D-88
- Checks:
  - blocking: F-65 prefer, clear and prefer again, for each use; only a `waiting` or `approved` portrait may be preferred; each answer validates against `prefer.schema.json`
  - blocking: F-65 a preference on a portrait that becomes `replaced` (a waiting draft replaced, and an approved one swapped) reads as its replacement, through more than one replacement; one on a portrait that becomes `turned_down` or `failed` reads as none, with why, and appears in `lapsed_preferences`
  - blocking: F-65 preferences are never written into a record, a manifest or the outbox answers, and never change `main`
  - blocking: F-65 `System/preferred.json` is rewritten after each change and by the nightly's `preferred` step, lists each use's portrait and the archive paths of its files (each existing), and is the same when nothing changed
- Test data: F-24's and F-45's fixtures (read-only), a fixture database with portraits in each state
- Side effects: migration
- Parkable: no
- Size: S

### F-67: Queue teachers for tonight
- Phase: 5b
- Goal: The owner can queue teachers first for the next run or nightly, list them and take them back (RUN-19). Main example: `portraits queue add ralph-waldo-emerson --json` queues Emerson; the next `run --nightly` works the library's requests, then Emerson, then the teachers who are due. Failure example: queuing a teacher who can't be searched (IN-04) is refused, naming what to add, and queues nothing. It creates:
  - `src/portraits/pipeline/owner_queue.py`: `queue_teachers(ctx, ids) -> QueueResult`, `queued_teachers(db) -> list`, `unqueue(ctx, ids) -> QueueResult`, using the same job kind and priority as `run --teachers`;
  - the command `portraits queue add|list|remove` (`src/portraits/cli/commands/queue.py`) and its schema `src/portraits/cli/schemas/queue.schema.json`.
- Covers: RUN-19
- Defers: RUN-14 (the app's calls, and the one-off run at a set time, which is the workstation's helper: F-68 and the hand-off)
- Depends on: F-26
- Owner input: none
- Owns: `src/portraits/pipeline/owner_queue.py`, `src/portraits/cli/commands/queue.py`, `src/portraits/cli/schemas/queue.schema.json`
- Reads: `brain/spec/requirements.md` RUN-02, RUN-05, RUN-19, IN-04; `brain/decisions.md` D-88
- Checks:
  - blocking: F-67 queued teachers are worked by the next `run` and by `run --nightly` after the library's requests and before the due teachers, once each, whatever their last search
  - blocking: F-67 a teacher already queued isn't queued twice (also against the nightly's own queue step); `remove` takes a queued teacher back before the run claims it; `list` shows them in order
  - blocking: F-67 an unknown or unsearchable teacher is refused by name, with what to add; nothing is queued for them
  - blocking: F-67 queueing makes no network request and no model call; each answer validates against `queue.schema.json`
- Test data: F-25's fixtures (read-only)
- Side effects: none
- Parkable: yes
- Size: S
- Stop if: the nightly's own queue step would queue a teacher twice and the fix needs `pipeline/nightly.py` or `pipeline/run.py`: write `BLOCKED.md` (F-65 owns the nightly in this phase; the conductor rules the order)

### F-66: Browsing the teachers and their portraits
- Phase: 5b
- Goal: Two read-only answers give the app everything to browse (RUN-18). Main example: `portraits teachers --with-portraits --json` lists each teacher with portraits, their counts by status, main and preferred portraits, lists and whether they're queued; `portraits teachers --id charles-fillmore --json` shows each portrait with its ten files (role, size, pixel size, archive path, download name such as `Charles Fillmore - portrait 1 - cut-out 1000.png`), how its photograph was matched (rule, source page, licence, credit) and its history in short. Failure example: an unknown id answers `{"ok": false, "error": …}` with exit 1. It creates:
  - `src/portraits/browse.py`: `teachers_list(db, *, with_portraits, search, list_name) -> list`, `teacher_detail(db, store, teacher_id) -> dict`, `download_name(teacher_name, n, role, ext) -> str`;
  - the command `portraits teachers [--with-portraits] [--search TEXT] [--list authors|added] [--id ID] --json` (`src/portraits/cli/commands/teachers.py`), opened read only like `status` (`src/portraits/cli/__main__.py`'s `READ_ONLY_COMMANDS`), and its schema `src/portraits/cli/schemas/teachers.schema.json` (the list and the one teacher).
- Covers: RUN-18
- Defers: RUN-14 (the app's calls: F-68)
- Depends on: F-63, F-64, F-65, F-67
- Owner input: none
- Owns: `src/portraits/browse.py`, `src/portraits/cli/commands/teachers.py`, `src/portraits/cli/schemas/teachers.schema.json`, `src/portraits/cli/__main__.py` (the read-only command set only)
- Reads: `brain/spec/requirements.md` RUN-18, OUT-02, OUT-11, OUT-12, SRC-03, SRC-08, IN-04, IN-13, IN-14, RUN-17, RUN-19; `brain/contracts/portraits-package.md`
- Checks:
  - blocking: F-66 both answers on a fixture database (teachers on each list, portraits in each state, a main, preferences, a queued teacher, a teacher with suggestions waiting) validate against `teachers.schema.json` and show every field RUN-18 names
  - blocking: F-66 every file path listed exists in the fixture archive; each download name follows OUT-11's form for each role
  - blocking: F-66 the filters (`--with-portraits`, `--search` on names and aliases, `--list`) select as they say
  - blocking: F-66 both make no network request and write nothing, and answer while another connection holds a write transaction (WAL)
  - blocking: F-66 no secret, and no fake secret, appears in either answer
- Test data: a fixture database and archive built from F-24's, F-45's, F-64's and F-65's fixtures (read-only)
- Side effects: none
- Parkable: no
- Size: M

### F-68: The app's Portraits section, extended
- Phase: 5b
- Goal: The app's fixed list of calls, its plain-words guide and the status cover the new taps and views (RUN-14). Main example: `app-calls.json` lists `teachers` and `teacher-show` (read only), `teacher-add`, `teacher-edit`, `teacher-remove`, `teacher-import` (owner taps), `teacher-import-preview` and `teacher-template` (read only), `prefer` and `prefer-clear`, `queue-add` and `queue-remove` (owner taps), `queue-list` (read only), and the run call's `start_at` (a one-off run at a set time, started by the workstation's helper); every entry names a command that exists and a schema that validates its answer. Failure example: an entry that writes (add, import, prefer, queue) marked `read_only` or allowed to Hermes fails the card. It creates:
  - the new entries in `src/portraits/cli/schemas/app-calls.json`, with `upload: true` on `teacher-import` and `teacher-import-preview` (the helper places the owner's file in `/scratch/portraits-work/imports/` and passes its path);
  - in `src/portraits/control.py` and `status.schema.json`: the waiting items gain `preferences_to_choose` (RUN-17's lapsed preferences) and each teacher to identify says which list it's on (`authors` suggestions are lines for `authors.csv`; `added` ones are edits to the entry, IN-14); the status gains `owner_queue` (the teachers queued for tonight);
  - in `docs/nexus-ai-interface.md`: the Teachers page (search, filters, counts), the teacher page (each portrait's versions side by side on the dark page colour, the original, the halftones in both colours, the cut-out; a download button per file using its download name; the preferred chips per use; how it was matched), the add-teacher form, the import (template, preview, then confirm), and the queue (Run now, Add to tonight, Run at a set time).
- Covers: RUN-14
- Defers: RUN-13 (the helper, the upload's placement and the one-off timer are the workstation's)
- Depends on: F-66
- Owner input: none
- Owns: `src/portraits/cli/schemas/app-calls.json`, `src/portraits/cli/schemas/status.schema.json`, `src/portraits/control.py`, `docs/nexus-ai-interface.md`
- Reads: `brain/spec/requirements.md` RUN-14, RUN-17..RUN-19, IN-13..IN-15; `brain/handoffs/workstation.md` §6; `brain/decisions.md` D-85..D-89
- Checks:
  - blocking: F-68 every entry in `app-calls.json` names a command that exists, with a schema its answer validates against (on fixtures); every call that writes, starts, spends or ships is `owner_tap` and not allowed to Hermes; the read-only ones write nothing
  - blocking: F-68 the status on a fixture database shows `preferences_to_choose`, each teacher to identify with its list, and `owner_queue`, and validates against `status.schema.json`; F-59's and F-22's status checks still pass
  - blocking: F-68 `docs/nexus-ai-interface.md` names every call in `app-calls.json` (a test compares the two lists)
- Test data: F-59's fixture database, extended with F-64's, F-65's and F-67's records (read-only)
- Side effects: none
- Parkable: no
- Size: S

### F-69: Phase 5b gate
- Phase: 5b
- Goal: Prove it: the owner's view works end to end, offline. Main example: a fixture `authors.csv` with four teachers syncs; a CSV of three teachers previews and imports (one new, one matching an author, one refused by row); one more is added by hand; the two added teachers are queued for tonight; the nightly works them first and publishes portraits with all their files, cut-outs included; their packages carry the cut-outs and the stand-in takes them; the owner prefers a portrait per use; the stand-in's `try_again` on a preferred waiting portrait moves the preference to its replacement, and its turn-down of another clears that one, which the status lists. Failure example: a fake secret in any file, package, `preferred.json` or `--json` answer the story made fails the card. This is Phase 5b's gate card; the verifier adds its tests here. It creates nothing: it's a gate.
- Covers: AC-01, AC-02 (with the cut-out, D-85)
- Defers: none
- Depends on: F-68
- Owner input: none
- Owns: none
- Reads: `brain/spec/requirements.md` STY-10, IN-14, IN-15, RUN-14, RUN-17..RUN-19, OUT-11, OUT-15; the contracts
- Checks:
  - blocking: `pytest` (the full suite)
  - blocking: F-69 the story above, every answer validating against its schema, every package against the contract with its files matching their checksums
  - blocking: F-69 `portraits teachers` and `--id` show the story's teachers, lists, portraits, files (each existing), preferences and queue as they stand at each step
  - blocking: F-69 removing an added teacher keeps their portraits, and the next nightly doesn't queue them
  - blocking: F-69 every network request went to a replayed source, GitHub's replay or the stand-in on loopback; no model call outside F-17's stub
  - blocking: F-69 a scan of every file, package, `preferred.json`, log line and `--json` answer the story produced finds none of the fake secrets
- Test data: F-26's stub world and the stand-in, extended
- Side effects: none
- Parkable: no
- Size: M

## Phase 6: Prove it on the workstation

These cards run on the workstation after its install, by the owner from nexus-ai or by the workstation's Claude Code. Their tests are `tests/live/test_<slug>_*.py`, marked `@pytest.mark.live`, and run only there, as the `portraits` account (the long runs through the workstation's units: `portraits-run.service`, `portraits-trial.service`, `portraits-survey.service`); their results (reports, `result.json` files) are copied into the repo by the workstation's Claude Code for the cards that need them. Claude never installs or deploys on the workstation.

### F-27: First live run on the workstation
- Phase: 6
- Goal: Prove it: the install works, and a few real teachers go end to end with the local models, with the cloud off and no delivery. Main example: as the `portraits` account, `doctor` is all green, `sync` loads the list, and `run --teachers charles-fillmore` (then two more teachers) publishes portraits whose files all pass their checkers. Failure example: any request to a host off the egress list, or any cloud call, fails the card. It creates nothing: it's a prove-it card.
- Covers: RUN-13, RUN-15, PIP-24, PIP-25
- Defers: AC-07 (F-60), OUT-15 and OUT-16 live (F-47)
- Depends on: F-26, F-69 (the install follows Phase 5b, D-89)
- Owner input: O-9, O-10, O-16, O-17, O-18, O-19 (the workstation's side of the hand-off, relayed to its planning chat)
- Owns: none (prove it: the tests come from the test author, and the code is already merged)
- Reads: `brain/spec/requirements.md` RUN-13, RUN-15, RUN-16, PIP-24, PIP-25; `brain/handoffs/workstation.md`
- Checks:
  - blocking, live, needs O-16, needs O-17, needs O-18: F-27 `portraits doctor --network --json`, as the `portraits` account, reports no problem
  - blocking, live, needs O-9, needs O-10: F-27 `portraits sync` loads the active rows of `authors.csv` through GitHub, and a second sync changes nothing
  - blocking, live: F-27 `portraits run --teachers charles-fillmore`, then two more teachers named in the card's packet, publish at least one portrait each through the local models; every file passes its checker, the spend ledger is empty and the time ledger holds every step
  - blocking, live: F-27 `Outgoing/` stays empty (no `deliver`), and no request left for a host off RUN-13's list (the run's request log)
  - blocking, live, needs O-16: F-27 stopping `portraits-run.service` mid-teacher and starting it again resumes with no repeated model call (the step cache's hits)
  - report, live: F-27 the worker-card time per step and per portrait, against `worker_card.max_minutes_per_night`; the marker came and went; any waits for another job's marker or a call
  - report, live: F-27 the portraits themselves, on the dark page colour, for the owner's look
  - report, live: F-27 the model files in use (from settings), each with its SHA-256 and the licence its model card states; the Real-ESRGAN and BiRefNet ONNX exports' inputs and outputs, against what settings describe
- Test data: none
- Side effects: live (on the workstation)
- Parkable: no
- Size: M
- Stop if: the local model server (the workstation's shared `vision-model.service`) or ComfyUI isn't installed or doesn't answer (the workstation's planning installs them)


### F-60: Local versus cloud models, side by side
- Phase: 6
- Goal: Prove it, and switch: run the side-by-side (F-28) on the workstation on about 30 portraits per step, local against the cloud; each step whose local result passes AC-07 stays or becomes `local`, and a step that fails is set to `cloud`, if the owner keeps the cloud on. The steps: pre-check, same-photograph tie-break, draft check, note kind, and the enhance (the local chain against the cloud edit). Main example: the pre-check agrees with the cloud on at least AC-07's share of verdicts, so it stays local. Failure example: the side-by-side's cloud spend passing $10 fails the card. It changes only the `models` block of `src/portraits/config.py`: each step's `models.steps.<step>.route`, from the recorded result.
- Covers: AC-07
- Defers: TRI-02..TRI-06 (the recipe trial: F-52, F-50)
- Depends on: F-27
- Owner input: O-4 (the OpenRouter key, optional; without it this card is parked and every step stays local)
- Owns: `src/portraits/config.py` (the `models` block only)
- Reads: `brain/spec/requirements.md` AC-07, PIP-24, PIP-25, RUN-04; `brain/decisions.md` D-79
- Checks:
  - blocking, live, needs O-4: F-60 `portraits trial --side-by-side --count 30` finishes on the workstation within $10 (`side_by_side`), and its `result.json` covers every step
  - blocking: F-60 the settings' backend for each step matches the recorded result's verdict, and nothing else in `config.py` changes (the recipe's hash is unchanged)
  - report, live: F-60 per step: the agreement, the disagreements with both answers, the seconds per call locally, and the cloud cost; for the enhance, the board, for the owner's look and veto
- Test data: the side-by-side's `result.json` from `/archive/portraits/trial/<trial_run_id>/`, copied into `tests/fixtures/f60/` by the workstation's Claude Code
- Side effects: live (on the workstation); paid (≤ $10)
- Parkable: yes (only when the owner gives no OpenRouter key: the steps stay local, and the result says no comparison was made)
- Size: M
- Stop if: the side-by-side would pass $10


### F-52: The recipe trial
- Phase: 6
- Goal: Prove it: the trial runs on the workstation with the backends F-60 settled, within $27, and its result names a winner for F-50 to apply. Main example: `survey` and `trial` finish, and the result scores every contender on about 20 survey originals and the owner's three. Failure example: the trial's spend passing $27 fails the card. It creates nothing: it's a prove-it card.
- Covers: TRI-02
- Defers: TRI-06 (F-50)
- Depends on: F-60
- Owner input: none
- Owns: none (prove it)
- Reads: `brain/spec/requirements.md` TRI-01..TRI-09, PIP-20
- Checks:
  - blocking, live: F-52 `portraits survey`, then `portraits trial`, finish on the workstation (over more than one night if the worker card's time runs out, resuming from the cache), with the trial's cloud spend at most $27
  - blocking, live: F-52 the result names a winner by TRI-04, with every contender scored, and the board exists
  - report, live: F-52 each item's expected outcome held (for example, the group photo refused at the pre-check)
  - report, live: F-52 the engraving results, for the owner's verdict on `allowed_media` (D-47)
  - report, live: F-52 PIP-20's thresholds on the survey's real pairs, flagging any two sittings of one teacher that would be judged "same"
- Test data: none
- Side effects: live (on the workstation); paid (≤ $27)
- Parkable: no
- Size: M
- Stop if: the trial would pass $27


### F-50: The trial's winner in the settings
- Phase: 6
- Goal: Write the trial's result into the settings with a new `recipe_version` (TRI-06). The trial runs on the workstation and can't change the repo, so this card does. Main example: the recorded result's winning route, blend and thresholds land in `config.py` under a new version. Failure example: changing the recipe without a new version fails STY-05's check. The owner can veto it in the milestone pull request. It changes only the recipe block of `src/portraits/config.py`.
- Covers: TRI-06, AC-05
- Defers: none
- Depends on: F-52
- Owner input: none
- Owns: `src/portraits/config.py` (the recipe block)
- Reads: `brain/spec/requirements.md` TRI-04, TRI-06, STY-05, PIP-20; `brain/decisions.md` D-47, D-56
- Checks:
  - blocking: F-50 the settings hold the recorded result's winning route and blend, and any thresholds it changed, under a new `recipe_version`
  - blocking: F-50 STY-05's hash check passes for the new version
  - blocking: F-50 F-16's parity test still uses its frozen 0.5.0 copy, and passes
  - report: F-50 the change, for the milestone's notes: the winner, its scores, cost and time, and the engraving results
- Test data: the trial's `result.json`, copied into `tests/fixtures/f50/` by the workstation's Claude Code
- Side effects: none
- Parkable: no
- Size: S
- Stop if: the recorded result has no winner


### F-29: The examples against the hand-made targets
- Phase: 6
- Goal: Prove it: with the trial's defaults, the tool reproduces the owner's three hand-made portraits closely enough. Main example: each example passes "compare with target", and the code measures meet TRI-08. Failure example: an example appearing in any portrait, candidate, change or package fails the card (D-13). It creates nothing: it's a prove-it card.
- Covers: TRI-08, IN-09, AC-04
- Defers: none
- Depends on: F-50
- Owner input: none
- Owns: none (prove it)
- Reads: `brain/spec/requirements.md` TRI-08, IN-09; `design/portraits/README.md`
- Checks:
  - blocking, live: F-29 `portraits trial --examples` finishes on the workstation within $3, reusing the trial's cache
  - blocking, live: F-29 the examples appear in no portrait, candidate, change or package, and nothing of theirs is in `Outgoing/`
  - report, live: F-29 "compare with target" passes for each example
  - report, live: F-29 the code measures at the owner's framing meet TRI-08: overlap ≥ 0.85, tone error ≤ 0.08, dots across 110 ± 2, no STY-06 problems
- Test data: none
- Side effects: live (on the workstation); paid (≤ $3)
- Parkable: yes (the measures are reported; the first delivery doesn't depend on this card)
- Size: S


### F-47: First delivery and the schedule on
- Phase: 6
- Goal: Prove it: the first real packages reach the library's approval queue, a decision made there comes back, and the nightly timer is switched on. Main example: `portraits deliver` packages F-27's portraits; the workstation's shipping step (run by its `library-ship` account; proposed, Q-30) ships them to the intake bucket under `portraits/<teacher_id>/<portrait_id>-v<N>/`; they appear in the library's queue; the owner approves one there, and the next `portraits poll` applies it. Failure example: a package the library refuses fails the card. This is Phase 6's gate card; the verifier adds its tests here. It creates nothing: it's a prove-it card and Phase 6's gate.
- Covers: OUT-15, OUT-16, RUN-08, RUN-16
- Defers: RUN-04 (the first pass is watched over the nights it takes, on the release checklist)
- Depends on: F-27, F-50
- Owner input: O-11, O-15, O-19 (the library's side of the hand-off, relayed to Rev1's chat)
- Owns: none (prove it)
- Reads: `brain/plan/release-checklist.md`; `brain/spec/requirements.md` OUT-15, OUT-16, RUN-04, RUN-08, RUN-16; `brain/handoffs/library-api.md`
- Checks:
  - blocking: `pytest` (the full suite)
  - blocking: F-47 the settings carry the trial's `recipe_version` (F-50)
  - blocking, live: F-47 `portraits deliver --json` makes a valid package for each waiting portrait, and nothing else changes in `Outgoing/`
  - blocking, live, needs O-15, needs O-19: F-47 the workstation's shipping step (the `library-ship` account) sends them to the intake bucket under `portraits/<teacher_id>/<portrait_id>-v<N>/`, manifest last (answers under `portraits/_answers/`), and the library's queue shows them
  - blocking, live, needs O-11: F-47 after the owner approves one in the library, `portraits poll --json` applies it once (the `approve` naming its package), and a second poll changes nothing
  - blocking, live: F-47 with `portraits-nightly.timer` switched on (the owner's tap), the first nightly's report shows the sync, the poll, the run, the packages and the database copy in `/archive/portraits/System/`, and the first pass `active`
  - report, live: F-47 for the owner: teachers with no candidate, teachers skipped for missing ids, the worker-card time and the spend so far
- Test data: none
- Side effects: live (on the workstation); external write (packages shipped to the library's intake by the workstation); paid (the first pass, ≤ $100, only when the cloud fallback is on)
- Parkable: no
- Size: S
- Stop if: the library hasn't built its side (intake of portrait packages and the outbox endpoint; `brain/handoffs/library-api.md`, relayed by the owner, O-19)


---

## Withdrawn

- **F-20 · Model-drawn outline:** *withdrawn* by D-49. The outline is drawn by code (F-15).
- **F-33 · Internet Archive book plates:** *withdrawn* by D-24.
- **F-36 · Deploys and the health check:** *withdrawn* 2026-12-09 by D-75. The tool runs locally on the workstation; its health is `doctor` and `status` (F-22, F-59).
- **F-49 · Jobs started over the web:** *withdrawn* 2026-12-09 by D-75. Long runs are systemd units the nexus-ai app starts (F-25, F-59); nothing is reachable over the web.
- **F-44 · API: reads, change feed, files, keys:** *withdrawn* 2026-12-09 by D-76. The tool serves no API; portraits go out as packages (F-58).
- **F-46 · Admin site:** *withdrawn* 2026-12-09 by D-77. The owner's interface is the nexus-ai app's Portraits section (F-59).
