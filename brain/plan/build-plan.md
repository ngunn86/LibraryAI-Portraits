# Build plan

**Status (2026-12-09):** rewritten for the owner's new direction (D-74..D-79): built by Claude card by card, run locally on the AI workstation, packages pushed to the library, the nexus-ai app as the interface, Python, local models first. Proposed by Claude where not marked otherwise. The cards are in [features.md](features.md); the practice of building them is in [../reference/build-process.md](../reference/build-process.md).

## 1. The shape of the work

| Phase | What | Cards, in build order | Who | Cloud AI spend |
|---|---|---|---|---|
| **0 · Planning** | Notes, decisions, contracts, style prototype, reviews, hand-offs | — | Claude with the owner; other AI tools review | none |
| **1 · Foundations** | The package, venv, `pytest`, `ruff` and the CLI frame with `--json`; settings and secrets; SQLite records, queue and step cache; the archive file store; the delivery package contract in code; the phase's gate | F-01, F-51, F-04, F-37, F-03, F-53 | Claude, in its cloud workspace | none |
| **2 · Teachers and sources** | The authors list, the outbound client, Wikidata, GitHub fetch and sync, licences and credits, the rights log, Commons, LoC, Wellcome, finding ids, the coverage survey; the phase's gate | F-02, F-06, F-08, F-31, F-07, F-32, F-09, F-10, F-34, F-35, F-38, F-54 | Claude | none (free public APIs, for the recordings only) |
| **3 · Imaging** | The prototype moved into the package (image IO, YuNet, helpers), face and crop, descreen, tone and halftone, mask and outline, alignment and blend, versions and `render_portrait`, same photograph (code layers), the local enhance chain; parity with the prototype is the gate | F-39, F-12, F-13, F-14, F-15, F-30, F-41, F-42, F-56, F-16 | Claude | none |
| **4 · Models** | The model client (local endpoint, optional OpenRouter, JSON schema, ledger, budgets, stub), pre-check, enhance and cut-out (local chain first, edit fallback, cloud last), draft check and compare, same-photograph tie-break, note kind (F-57, its own card; F-45 uses it); the phase's gate | F-17, F-18, F-19, F-21, F-43, F-57, F-55 | Claude | none (stubbed) |
| **5 · Pipeline, delivery and the app** | Candidates, publishing locally, one teacher end to end, queue and run reports, later runs, delivery packages, the library's decisions and requests (poll and apply), the library stand-in, the trial and the side-by-side offline (F-28: their code and boards, run live in Phase 6), the nexus-ai interface, commands and `doctor`; the offline end-to-end run is the gate | F-11, F-24, F-23, F-25, F-48, F-58, F-45, F-05, F-28, F-59, F-22, F-26 | Claude | none |
| **5b · The owner's view** | The cut-out photo, the tool's own added teachers and their import, preferred versions, browsing and downloads, queueing teachers for tonight, and the app's calls for them; the offline story is the gate (D-85..D-89) | F-63, F-64, F-65, F-67, F-66, F-68, F-69 | Claude | none (one free recording) |
| **— · The install** | The workstation's planning installs the tool from Phase 5b's milestone (D-89) ([../handoffs/workstation.md](../handoffs/workstation.md)): account, folders, venv, units, firewall, the shared `vision-model.service`, shipping by `library-ship`, the nexus-ai Portraits section | — | The workstation's Claude Code; the owner approves and runs one line (O-16..O-18) | none |
| **6 · Prove it on the workstation** | First live run (no delivery); local versus cloud side by side; the recipe trial; the winner into the settings; the examples; the first delivery and the nightly timer on | F-27, F-60, F-52, F-50, F-29, F-47 | The owner from nexus-ai, or the workstation's Claude Code; Claude builds the code changes (F-50, and any fix) in the cloud | the side-by-side test (≤ $10, AC-07), the trial (≤ $30, TRI-07, mostly local), the first pass (≤ $100, only for cloud steps still switched on) |

- **No harness proof.** The throwaway test and gate G10 are gone with the harness (D-74); their notes are in `../history/harness/`.
- **No deploys and no environments** (D-75). Phases 1–5 are built and tested in Claude's cloud workspace; nothing touches the workstation until the install.
- **Who does what:**
  - **Claude** conducts the build: it spawns a fresh test author, builder and reviewer for each card, runs the tests, merges cards into the phase branch, writes the phase's notes and the review packet, and keeps the hand-offs current. It never merges a milestone, deploys or installs anything.
  - **The owner** merges one pull request per phase, pastes each review packet into Gemini Neon and saves the reply, approves the install and the model downloads, places the secrets, and taps Run, Trial and Deliver in the nexus-ai app.
  - **The workstation's planning and its Claude Code** write and run the install (`install-portraits.sh` in the AI-Workstation repo), build the Portraits section of nexus-ai, and run Phase 6's live checks with the owner's OK.
  - **The library's chat (Rev1)** builds the receiving side: taking packages from the intake bucket, the outbox endpoint and the portraits key ([../handoffs/library-api.md](../handoffs/library-api.md)).

The project is done when AC-01..AC-07 in [../spec/requirements.md](../spec/requirements.md) are met.

## 2. Phase 0: planning tasks left

| # | Task | Needs | State |
|---|---|---|---|
| P0-1 | Copy in Rev1's portrait files; reconcile every `tool` PORT line (requirements §10) | O-1 | **Open:** Rev1 is readable here; its receiving side for packages and the outbox isn't planned yet (O-19) |
| P0-2 | The owner's decisions on the tracker topics | the owner | **Done** for T-01..T-23 (D-31..D-61), and the new direction (D-74..D-79) |
| P0-3 | Style prototype (D-16) | O-2 | **Done:** recipe 0.5.0. It is moved into the package in Phase 3 (F-39), with `prototype/parity/` as the reference |
| P0-4 | Trial set curation (TRI-02) | the coverage survey | **Moved into the build:** F-28 picks the set from F-38's report, with the owner's veto |
| P0-5 | Contract files | — | **Done 2026-12-09:** the delivery package and the decisions outbox (`../contracts/`), replacing the OpenAPI contract (D-76) |
| P0-6 | Review rounds by other AI tools, merged | P0-2 | Argon's round merged 2026-10-20. From Phase 1 on, Gemini Neon audits each milestone (§4) |
| P0-7 | Start Phase 1: a status line saying the build has begun, and the branch `phase/1-foundations` from `main` | the owner's review of this round's proposals (`../open-questions.md`) | Next |
| P0-8 | ~~Adapt to the harness~~ | — | *withdrawn* 2026-12-09, D-74 (done 2026-10-23; superseded) |
| P0-9 | Rewrite the plan for D-74..D-79: requirements, architecture, contracts, cards (features draft 6), this plan, the release checklist, the hand-offs | — | **Done** 2026-12-09 |
| P0-10 | Copy Rev1's playbook and the two agent briefs into `../reference/`, adapted to Python and the cloud-workspace tests | — | **Done** 2026-12-09 |
| P0-11 | Relay the two hand-offs (O-19): `../handoffs/workstation.md` to the AI-Workstation planning chat, `../handoffs/library-api.md` to Rev1's chat | the owner | Next |

## 3. Inputs only the owner can supply

The conductor reads the **Status** column: a card whose owner input isn't `done` waits, and the build goes on with the others. `withdrawn` inputs aren't needed by any card. Secrets go only in `/etc/portraits/env` on the workstation (root:portraits, 640), never in chat or the repo (IN-11, RUN-13).

| ID | What | Needed by | Status | Notes |
|---|---|---|---|---|
| O-1 | Rev1's latest planning pushed to GitHub (the library chat), including its portrait spec, so Claude can copy what this project needs into `brain/reference/rev1/` unchanged | P0-1 | done | Rev1 is readable here (2026-12-09). Its side of D-76 is O-19 |
| O-2 | The three hand-made portraits and their originals | P0-3 | done | 2026-10-19 (`design/portraits/`); sources unknown, so test use only (D-13) |
| O-3 | The teacher list. **Taken from library-pipeline's `authors.csv`** (D-22, D-45, read-only). The owner adds the dates and ids the tool suggests (F-35; listed in the nexus-ai Portraits section) in `authors.csv`, including its optional `wikidata_qid` and `lcnaf_id` columns (D-60) | Ongoing | done | The list exists; adding suggestions is ongoing |
| O-4 | **Optional** (D-79): the tool's own OpenRouter key, only for the cloud fallback and the side-by-side test (F-60). Placed by the owner in `/etc/portraits/env` as `OPENROUTER_API_KEY`. **Its limit at OpenRouter, in steps** (proposed): $40 with no reset from F-60 (the side-by-side test's $10 and the trial's $30); raised by $100 at the first delivery only if a step still uses the cloud; then $30 a month | F-60 (and F-52 or F-29 only if a cloud contender runs) | not done | A key separate from other projects, so spend is easy to see. Without it, everything runs locally and F-60 compares only what it can (the cards say how) |
| O-5 | ~~The delivery folder~~ | — | withdrawn | D-42 |
| O-6 | The Claude GitHub App installed on this repo (Q-20) | — | done | 2026-10-19 |
| O-7 | ~~The harness, ready to run~~ | — | withdrawn | 2026-12-09, D-74: Claude builds the tool directly |
| O-8 | ~~A Northflank account and projects~~ | — | withdrawn | 2026-12-09, D-75: no hosting |
| O-9 | A read-only, fine-grained GitHub token for library-pipeline, limited to that repo's contents (D-32), placed in `/etc/portraits/env` as `GITHUB_TOKEN` | F-27 (the first live sync) | not done | Phase 2's tests use a recorded `authors.csv`; the live fetch is first checked in Phase 6 |
| O-10 | A contact email address for the tool's User-Agent (D-46), one meant for the app rather than a personal one | The recordings of F-07, F-08, F-09, F-10, F-34, F-35 and F-38 (Phase 2); every live check (Phase 6) | not done | Wikimedia's 2026 limits require it. It isn't a secret: the owner gives it in chat once, Claude passes it to the recording commands as `USER_AGENT_CONTACT` (never committed), and the owner puts it in `/etc/portraits/env` on the workstation. Without it, tests use a placeholder and the live client refuses calls to the sources |
| O-11 | **The library's portraits key** (D-76), made by the owner in Rev1's Keys screen once Rev1 has built the outbox, and placed in `/etc/portraits/env` as `LIBRARY_PORTRAITS_KEY`. The library's address is the setting `library.api_base` (it may also be set there as `LIBRARY_API_URL`, which isn't a secret) | F-47 (the first poll) | not done | It lets the tool read the library's decisions and requests, nothing else. Shown once in Rev1 |
| O-12 | Answer Q-27 (the zip, and the restated acceptance checks) | Before F-05 | done | 2026-10-20 (D-58) |
| O-13 | ~~Test credentials per environment~~ | — | withdrawn | 2026-12-09, D-75: no environments; tests need no credentials |
| O-14 | ~~Cloudflare R2 buckets of the tool's own~~ | — | withdrawn | 2026-12-09, D-75: files on the archive drive; the intake bucket is the library's (O-15) |
| O-15 | **Write access to the library's intake bucket for portraits** (D-76): in Cloudflare, a key that can write the intake bucket (`library-intake`) under `portraits/`, placed by the owner in the settings of the workstation's existing ship account (`library-ship`, proposed; Q-30). If R2 can't limit a lasting key to a prefix (open, Q-30), `library-ship`'s own intake key is used: it already reaches only that bucket. Claude does the dashboard clicks; the owner signs in and places the key | F-47 (the first shipment) | not done | The tool itself never holds it: shipping is the workstation's job (OUT-15) |
| O-16 | **Approval of the workstation install:** the one install prompt ([../handoffs/workstation.md](../handoffs/workstation.md), at its end), pasted to the workstation's Claude Code after Phase 5's milestone, and the one `sudo` line it gives | Phase 6 (F-27) | not done | The install is reversible; its undo steps go in the workstation's runbook |
| O-17 | **Approval of the model downloads** (D-79), from their official publishers with recorded hashes (the workstation's rule 12): Qwen3.8-27B and its vision file (library-pipeline's plan says it may already be on disk), Gemma 4 31B (fallback, and the alternate checker for the same-family rule, PIP-09), the upscaler and cut-out files (to verify: the box has Real-ESRGAN `realesr-general-x4v3` as PyTorch and BiRefNet's portrait model, not x4plus or HR matting as ONNX; an ONNX export may be needed), and later ComfyUI with Qwen-Image-Edit-2511 (the edit fallback; its licence checked on its model card at download). Each file is named in the settings with its SHA-256, never hard-coded | F-27 (the checks and the local chain); Qwen-Image-Edit only by F-60's fallback check | not done | All Apache-2.0, MIT or BSD. Not to be used, for their licences: CodeFormer, RMBG-2.0, the 4x-UltraSharp upscalers, FLUX.1 Kontext [dev] |
| O-18 | **Firewall exceptions for the `portraits` account** (RUN-13): out only to the sources (Wikidata, Commons and `upload.wikimedia.org`, the loc.gov hosts, Wellcome), `api.github.com`, the library's API host, and `openrouter.ai` only if O-4 is placed; loopback only to the local model servers | F-27 | not done | The workstation's rule 4: the owner approves each new network rule |
| O-19 | **Relay the two hand-offs:** `../handoffs/workstation.md` to the AI-Workstation planning chat, and `../handoffs/library-api.md` to Rev1's chat, so each can plan its side | Now (P0-11); the workstation's side by F-27, the library's side by F-47 | not done | Claude keeps both files current and says when they change (CLAUDE.md, rule 7) |

## 4. Building with Claude

The build follows Library-AI Rev1's process ("Building with Claude before the harness", in Rev1's `brain/build-plan.md`), as D-74 decided. The step-by-step practice, the traps and how to resolve conflicts are in [How a phase is built](../reference/build-process.md); the agents' briefs are beside it (`test-author-brief.md`, `builder-brief.md`). This section holds the rules.

**The roles.** One Claude session, the **conductor**, runs the build. It never writes a card's code or its locked tests itself. For each card it spawns:
- a fresh **test author**, who sees only the card, the specs it covers and the code it builds on, and writes the card's acceptance tests first;
- a fresh **builder**, who builds to those tests;
- a fresh **reviewer**, who reads the card's commits and gives a verdict, never code; when it asks for fixes, a second fresh reviewer reads just the fix commits;
- for a gate card, a fresh **verifier**, who writes the gate's tests from the specs, the diff and the checkout.

**One card's loop**
1. **Pick** the next card whose *Depends on* are all merged and whose owner inputs are `done` (§3), in the cards' order. Cards that don't depend on each other may be built at the same time, each on its own branch, and merged one at a time in the cards' order.
2. **Tests first.** The test author writes `tests/acceptance/test_<slug>_*.py` (slug `f12` for F-12: `test_f12_*.py`), each case named `test_<slug>_…`, with its fixtures in `tests/fixtures/<slug>/`. Any recording named in the card's `Test data` is made first, once, with network (O-10). The conductor checks the tests fail on the code as it stands, for the right reason (a missing module or a failed assertion, never a syntax error), then the test author commits them as "`<card>`: acceptance tests (locked)". F-01, the setup card, skips this step.
3. **Build.** The builder changes only the card's `Owns`, may add its own unit tests, and pushes `build/<card>`. If a locked test looks wrong, it writes `BLOCKED.md` and stops.
4. **A locked test changes only through its test author,** after a ruling the conductor records in `../rulings.md` when the change is more than a plain mistake in the test. A ruling is never an owner decision.
5. **Tests.** The conductor runs them in its cloud workspace, on the card's final commit, in a clean venv (below). Every named case must run and pass.
6. **Review.** A must-fix or should-fix goes back to the builder; nits are done at once or collected for the phase's cleanup. A fix needing a file outside the card's `Owns` is a ruling first (the card's `Owns` widened in a planning round), then the fix.
7. **Merge** into `phase/<n>-<name>` with `--no-ff`, with a message saying what the card built, the test result with its short SHA, and how the review went.

**Tests in the cloud workspace** (no check runner on the workstation; D-74). Python 3.13 and `pip` work there, and OpenCV 5.0 with `cv2.FaceDetectorYN` was checked on 2026-12-09.
- A clean venv per check: `python3.13 -m venv /tmp/venv-<card>`, then `pip install -e .` with the test extras F-01 defines.
- The card's own tests by path: `pytest tests/acceptance/test_<slug>_*.py`; then the whole offline suite, `pytest`; then `ruff check`.
- What can't run there (the GPU, the real models, the workstation's units) is tested through stubs and small fixtures (§5) and first meets the real thing in Phase 6.

**Branches and merging** (as Rev1, owner 2026-12-06)
1. *A card* merges, by Claude, into its phase's branch (`phase/1-foundations`, `phase/2-teachers-sources`, `phase/3-imaging`, `phase/4-models`, `phase/5-pipeline-delivery`, `phase/6-workstation`), made from `main`, once its tests pass and the reviewer signs it off. Nothing reaches `main` card by card.
2. *A milestone* is the end of each phase (Phase 5, the longest, may be split in two). It is one pull request from the phase branch into `main`, opened by Claude with a plain-language summary of what now works and the test results. **The owner merges it,** after Gemini Neon's audit is triaged.
3. *A planning round* goes on `planning/<name>` and is merged into `main` by Claude once its notes are written, since its decisions were made in chat; Claude says so in chat. During a phase, only between cards.
4. **Claude never pushes a card straight to `main`, never merges a milestone, never deploys and never installs on the workstation.** The owner can have any merge reverted, a milestone's included.

**Gemini Neon audits.** At each milestone Claude writes a review packet, `../reviews/phase-<n>.md` (for example `phase-1.md`): what changed, its commits, the requirement IDs, and the risks to look at hard. The owner pastes it into Gemini Neon and saves the reply beside it as `phase-<n>-gemini.md`. Claude triages it (`phase-<n>-gemini-triage.md`), fixes what it accepts on the phase branch (regression tests first, then the fix, the tests and a fresh review), and brings the owner only the decisions that are theirs, before the owner merges. A finding changes nothing until it's decided and written into the notes.

**Each phase's close** (owner, 2026-12-08, in Rev1: documentation at every phase and after every review round):
- the gate card (its verifier's tests) and a cleanup card for the held nits;
- the phase's notes, `../reviews/phase-<n>-notes.md`: how it went, the rulings, what the reviews caught;
- updates to `../reference/build-process.md` and the two briefs for whatever changed in the practice;
- new code gotchas in `../gotchas/`;
- decisions, status, open questions, the release checklist and the hand-offs where they changed;
- the review packet, then the milestone pull request.

**What the owner does during the build:** merge one pull request per phase; paste each review packet into Gemini Neon and save the reply; answer the few decisions Claude brings, as a short yes/no list. Nothing else until the install.

**Never change, to make a test pass:** a *fixed* requirement; a contract (the package, the outbox); the style rules. Recipe numbers change only through the trial: F-50 writes them, with a recipe version bump.

**The install hand-off.** The workstation's planning gets [../handoffs/workstation.md](../handoffs/workstation.md) now (O-19), so it can plan the account, the units, the firewall lines, the shared `vision-model.service`, shipping by `library-ship` and the Portraits section in nexus-ai alongside the build. F-59 fixes the JSON answers the app reads, so the section can be built against F-05's stand-in and fixture answers before the tool exists. **After Phase 5b's milestone merges** (D-89; Phase 5's merges first), Claude updates the hand-off with the commit to install and gives the owner the install prompt (O-16). The workstation's Claude Code writes and checks `install-portraits.sh`, the owner runs its one `sudo` line, and `portraits doctor --json` must pass before Phase 6 starts. Later fixes are installed by running the same script again with a newer commit.

**Phase 6 on the workstation.** Its cards are prove-it cards: their checks are short scripts in the repo (`tests/live/test_<slug>_*.py`, marked `@pytest.mark.live`, never run by the default `pytest`), run on the workstation as the `portraits` account, by the workstation's Claude Code with the owner's OK or from the owner's taps in nexus-ai. They report counts, file checks and spend, never keys or the contents of a key. Claude reads the results through the desktop app, or the owner pastes the `--json` summary. A code change Phase 6 needs (F-50, a fix) is built in the cloud like any card, merged into `phase/6-workstation`, and installed by re-running the install script.

## 5. Testing approach (D-09: features work reasonably well and without bugs)

*Rewritten 2026-12-09 for the Python tool on the workstation (D-78). Proposed by Claude.*

- **One command:** `pytest`, offline. The one HTTP client (`net/client.py`) refuses every host in tests, and no keys are set. `ruff check` runs beside it.
- **The database in tests:** a fresh SQLite file per test in a temporary folder, migrated by the same numbered SQL files (`db/schema/*.sql`). No server.
- **Files in tests:** a temporary archive root standing in for `/archive/portraits/`.
- **Per-card checks:** each check on a card is a test case named with the card's slug (`test_f12_…`), in `tests/acceptance/test_<slug>_*.py`, written first by the test author and locked. One card's checks run by path. The builder may add its own unit tests, never editing the locked ones.
- **Fixtures:**
  - recorded responses from Wikidata, Commons, loc.gov, id.loc.gov and Wellcome, recorded once through the client's record mode (with O-10) and replayed;
  - a stub model client with canned JSON answers for the checks, and stand-ins for the enhance chain's steps (Real-ESRGAN, BiRefNet, ComfyUI, the cloud image model) that return small fixture images. The real model files are never downloaded in tests;
  - small images: synthetic ones made in tests, the owner's three originals (test only, D-13), and a few public-domain images;
  - **the prototype's references** (`prototype/parity/`, `prototype/out/`, `prototype/fixtures/`): the moved code must match them within the tolerances in `../spec/architecture.md` (F-16). It is the same code tidied, so they should match closely;
  - **same-photograph pairs:** the prototype's doctored copies, plus the real pairs the coverage survey records (two sittings of one teacher included), for PIP-20;
  - an `authors.csv` sample;
  - a fake clock for schedules, budgets and the poll's cursor.
- **Contracts:** every package manifest the tool writes is validated with `jsonschema` against `../contracts/` (`portraits-package.*`), and so are the samples. The library stand-in (F-05) answers the outbox in the shape of `portraits-outbox.*`; the tests apply each decision and request, resend it safely, and check a key refused.
- **The nexus-ai interface:** each command's `--json` answer is checked against its documented shape (F-59), and `control.py`'s status from a fixture database.
- **Live checks** (`live`, Phase 6 only, on the workstation): real sources, the real local models, and paid calls only on cards whose side effects allow them, under their budgets. A check that only uses free public APIs is still `live`, since it runs there.
- **Not machine-tested:** whether a portrait looks good. The trial's board and the side-by-side boards (JSON plus images under `/archive/portraits/trial/<trial_run_id>/`, shown by the nexus-ai app; no HTML page), the owner's eye and the library's approval judge that.
- **Not wanted:** coverage targets, evaluation suites, statistical scoring.

## 6. Spend plan

| Where | Paid by | Limit |
|---|---|---|
| Coding and reviewing during the build | The owner's Claude subscription | Subscription limits |
| Milestone audits | The owner's Gemini, pasted by hand | — |
| Recordings and the coverage survey | Free public APIs, with a polite client (SRC-09) | — |
| **Local models** (the checks, the enhance chain, the cut-out) | Electricity: the worker card is capped at 210 W, so tens of cents a night | The worker card's time budget per night (RUN-15), measured in F-27 |
| F-60, local versus cloud side by side (about 30 portraits per step; the cloud side only) | The tool's OpenRouter key (O-4) | ≤ $10 (AC-07); estimate $5–8 |
| F-52, the recipe trial, and F-29, the examples | The key, only for a cloud contender; local contenders cost nothing | $30 trial budget (TRI-07), as $27 + $3 |
| The first pass (after F-47) | The key, only for steps still on the cloud after F-60 | $100 cap (D-54); $0 if every step is local |
| After that | The key, only for cloud steps and fallbacks | $10 a night, $30 a month (D-54) |
| Hosting | none (D-75) | — |
| Files | The workstation's archive drive, snapshotted and backed up with its datasets (RUN-16) | A few GB: about 180 teachers, at most 3 portraits each |
| The intake bucket | The library's Cloudflare R2 intake bucket (its account); packages are deleted after 60 days by its lifecycle rule | A few GB at most, within R2's free tier |

## 7. After the build

- **F-47 is the first delivery.** The first packages are shipped, the library's approval queue receives them, and the nightly timer is switched on. The owner works through the [release checklist](release-checklist.md).
- **From then on**, every night (RUN-08, through `portraits-nightly.timer`), when the worker card is free:
  - the teacher list is synced, and the queue runs: requests first, then new teachers, then later runs;
  - each finished portrait becomes a package in `/archive/portraits/Outgoing/`, which the workstation ships to the intake bucket;
  - teachers with open slots are searched again monthly.
- **The library's decisions** come back by the poll (`portraits-poll`, after each night's run and hourly through the day, *proposed*): approvals, turn-downs and the main portrait are applied at once; requests are queued first and done in the next run, or sooner if the owner taps Run.
- **The owner's routine:** a glance at the Portraits section in nexus-ai when it lists something waiting (teachers to identify, held originals, anything stuck). Approving portraits happens in the library.
- **Smithsonian** is added as a source only if the survey shows gaps (D-46).

## 8. Risks

| ID | Risk | What reduces it |
|---|---|---|
| R-1 | Matching the hand-made style is tuning by eye | The prototype settled the recipe in planning (D-49); the code is moved, not ported, and F-16 checks it against the prototype's outputs |
| R-2 | ~~A model-drawn outline doesn't sit on the dots~~ | *Gone:* the outline is drawn by code (D-49) |
| R-3 | Few certain matches. Many teachers may have no Wikidata image, no depicts-tagged Commons file and no dated LoC record | Accepted: the rules are fixed. Finding ids (IN-13) opens more rules; the survey (F-38) measures coverage first; the library can paste links (`try_link`) |
| R-4 | Model files, versions or (cloud) prices change | Model names, files, hashes and prices live in the settings; `doctor` checks the local servers answer and the files match before a run |
| R-5 | The vision checker passes bad drafts or fails good ones | The library's approval is the final gate; the trial calibrates it; "compare with target" is tested on the examples |
| R-6 | Cloud spend overruns | Cloud is optional (D-79); a budget check before every paid call (night, month, teacher, trial); the key's own limit (O-4) |
| R-7 | ~~This is the harness's first project~~ | *Withdrawn* 2026-12-09, D-74: Claude builds it with Rev1's tested process |
| R-8 | ~~Drive sync order, WSL mount quirks~~ | *Gone:* no Drive folder (D-42) |
| R-9 | Wikimedia or LoC rate limits or blocks (Wikimedia tightened its limits in 2026) | An identifying User-Agent, pacing to published limits and caching (SRC-09); tests replay recordings |
| R-10 | The enhanced copy quietly changes a face | The local chain is not generative (D-79); a 50% blend; alignment and the drift check refuse moved features; the edit and cloud fallbacks get the same checks, and a draft from the Qwen-Image-Edit fallback is checked by Gemma 4 31B, never the editor's family (PIP-09); the board shows the no-blend version; the library's approval |
| R-11 | Two copies of one photograph kept as two portraits, or two photographs merged | PIP-20's three layers; thresholds checked on the survey's real pairs; when unsure, the same (D-50); the library's approval |
| R-12 | Most active authors have no dates | IN-13 fills dates when Wikidata and the LoC name authority agree; the rest are listed for the owner |
| R-13 | ~~Porting the image steps to TypeScript~~ | *Withdrawn* 2026-12-09, D-78: Python; the prototype is moved into the package |
| R-14 | A source retires its API, as NYPL did on 1 August 2026 | Sources sit behind one interface; the survey shows what each contributes; losing one source doesn't stop the others |
| R-15 | **The library's receiving side isn't built yet** (D-76): Rev1's PORT-090 and SEC-077 still have the library pulling from a hosted tool | The hand-off goes to Rev1 now (O-19); the package and outbox contracts are fixed here and versioned; F-05's stand-in proves the tool's side alone; packages wait in `Outgoing/` until the library is ready, and nothing is lost meanwhile |
| R-16 | **Local model quality:** Qwen3.8-27B checks, or the local enhance chain, fall short of the cloud | Code decides first where it can (D-79); the fallback Gemma 4 31B; each step moves to local only after the side-by-side test (F-60, AC-07); the cloud stays behind a setting; the library's approval |
| R-17 | **ROCm on the R9700 (gfx1201):** image input misbehaves on one backend, or a server crashes on the worker card | llama-server's ROCm build is already used on the box; library-pipeline's planned model test checks image input on ROCm and Vulkan first; the model service is shared with the library (one thing to get right); BiRefNet and Real-ESRGAN run on the processor through `onnxruntime` by default |
| R-18 | **Worker-card contention:** sermon, music and library jobs leave little time, or a stale busy marker blocks the card | The portraits run comes after sermon, music and library (RUN-15), finishes the current portrait and waits; a time budget per night; a marker whose process is gone is ignored; nothing is urgent, so a late night costs nothing |
| R-19 | **Licences** of a model or a source change, or a model with a non-commercial licence slips in | The allowed list (Apache-2.0, MIT, BSD) and the not-to-use list are in D-79 and O-17; downloads are pinned with their hashes; image rights follow SRC-03 and the rights log |
| R-20 | **The cloud workspace can't run the GPU steps or the real models,** so the first real run may find what stubs hid | Small stubs that keep the real call shapes; `doctor` checks every server and file; F-27 runs a few teachers end to end before any delivery; fixes go through the normal card loop |
