# Status

**Phase 5 (pipeline, delivery and the app) is built and audited** (2026-12-12) on `phase/5-pipeline`: twelve cards and the gate, then Gemini Neon's 20 findings fixed in six batches (D1–D6, one left for later); full suite **2,510 passed**. **Its milestone pull request (#6) was merged into `main` on 2026-12-13,** at the owner's request (as D-83, D-84). Next: Phase 5b, then the workstation install and Phase 6. **Phase 5b, "the owner's view", is planned** (D-85..D-89, T-28): the cut-out photo, the tool's own added teachers and their import, preferred versions, browsing and downloads, and queueing teachers for tonight; seven cards, F-63..F-69, built before the install. The install then takes Phases 5 and 5b together. Last updated 2026-12-12 by Claude.

**Where planning is:**
- **New direction, 2026-12-09 (D-74..D-79):** Claude builds the tool card by card with Library-AI Rev1's process; the Coding Harness is no longer involved. The tool runs **locally on the owner's AI workstation**, in **Python**, from a **Portraits section in the nexus-ai app**; portraits go to the library as **delivery packages** through the same intake bucket as the books, and the library's decisions come back by **the tool polling** an outbox. Checks and the enhance step use **local models first** (cloud only as a switched-on fallback).
- **The plan is rewritten for it** (planning round of 2026-12-09): requirements, architecture v3, sources, the two contracts (package and outbox, with an offline check), the build plan, the release checklist, the build playbook and briefs, and **53 feature cards** (draft 6) in six phases with gate cards.
- **Two hand-offs written** for the owner's other chats: [handoffs/library-api.md](handoffs/library-api.md) for Rev1's chat (four yes/no decisions; Rev1 must build intake of portrait packages and the outbox endpoint) and [handoffs/workstation.md](handoffs/workstation.md) for the AI-Workstation chat (account, folders, units, firewall, the shared vision model, shipping, backups; with a draft install prompt).
- The earlier planning (D-01..D-61, T-01..T-23) still stands where D-74..D-79 don't replace it: sources, match rules, style, versions, checks, rights records, failure policy. The harness files are kept in `history/harness/`.

## Where things stand

| Piece | State |
|---|---|
| Tracker | [tracker.md](tracker.md). T-01..T-23 decided (T-01, T-06, T-08, T-19, T-21, T-23 re-decided by D-74..D-79); T-24 and T-25 redone for the Claude build; T-27 withdrawn (harness); T-09 waits for Rev1 to adopt the hand-off |
| Briefs | v1 (2026-10-17) and v2 (2026-10-19), in `brief/`. v2 is the brief, as extended by the decisions |
| Requirements | [spec/requirements.md](spec/requirements.md): rewritten for the local tool; OUT-13, OUT-14, RUN-11 withdrawn; RUN-13..RUN-16, OUT-15, OUT-16, PIP-24, PIP-25, AC-07 added |
| Architecture | [spec/architecture.md](spec/architecture.md) v3 (proposed): a Python package (`nexus-portraits`, import `portraits`) on the workstation, SQLite, files under `/archive/portraits/`, systemd units run by the nexus-ai app, local model servers |
| Contracts | [contracts/](contracts/): the delivery package and the decisions outbox (JSON Schemas, samples, `check_contracts.py`, passing). The old API is in `contracts/withdrawn/` |
| Sources | [spec/sources.md](spec/sources.md): Wikidata/Commons, the LoC and Wellcome (D-46) |
| Build plan and features | [plan/build-plan.md](plan/build-plan.md) and [plan/features.md](plan/features.md) (draft 6: 53 cards, format 1; F-36, F-44, F-46, F-49 withdrawn; F-56..F-60 new) |
| Build process | [reference/build-process.md](reference/build-process.md), with the test author's and builder's briefs: Rev1's process, with tests run in Claude's cloud workspace |
| Decisions | D-01..D-89 (D-78 and D-79 confirmed by the owner 2026-12-09; D-80..D-82 the owner's answers to Q-30..Q-32) |
| Open questions | [open-questions.md](open-questions.md): Q-29..Q-33 (the round's proposals) |
| Style prototype | Recipe 0.5.0 (`prototype/`), moved into the package in Phase 3 |
| Reviews | Format and prompt in [reviews/README.md](reviews/README.md). Argon's round merged 2026-10-20 |

## The build (2026-12-09/10)

| Phase | Branch | Cards | Suite on the gate | Notes and review packet |
|---|---|---|---|---|
| 1 Foundations | `phase/1-foundations` | F-01, F-51, F-03, F-37, F-04, gate F-53 | 245 passed | [notes](reviews/phase-1-notes.md), [packet](reviews/phase-1.md) |
| 2 Teachers and sources | `phase/2-teachers-sources` | F-02, F-06, F-08, F-07, F-32, F-09, F-31, F-10, F-34, F-38, F-35, F-61, gate F-54 | 695 passed | [notes](reviews/phase-2-notes.md), [packet](reviews/phase-2.md) |
| 3 Imaging | `phase/3-imaging` | F-39, F-14, F-12, F-42, F-13, F-15, F-30, F-56, F-41, gate F-16 | 513 passed | [notes](reviews/phase-3-notes.md), [packet](reviews/phase-3.md) |
| 4 Models | `phase/4-models` (holds Phases 1–3 too) | F-17, F-57, F-43, F-18, F-21, F-19, gate F-55 | 1,174 passed; 1,238 with every phase merged | [notes](reviews/phase-4-notes.md), [packet](reviews/phase-4.md) |
| 5 Pipeline, delivery and the app | `phase/5-pipeline` | F-11, F-24, F-23, F-25, F-58, F-05, F-28, F-48, F-45, F-59, F-22, gate F-26 | **2,377 passed** | [notes](reviews/phase-5-notes.md), [packet](reviews/phase-5.md), [JSON samples](reviews/phase-5-json-samples.md) |
| 5b The owner's view | `phase/5b-owners-view` | F-63, F-64, F-65, F-67, F-66, F-68, gate F-69 | *planned* | [cards](plan/features.md) (Phase 5b), D-85..D-89 |
| Neon's Phase 5 fixes | `phase/5-pipeline` | 6 batches (D1–D6) | **2,510 passed** | [triage and how it went](reviews/phase-5-gemini-triage.md) |
| Neon's fixes | all four branches | 14 batches (F-62 folded into B4c) | phase/1 346, phase/2 969, phase/3 731, phase/4 **1,681 passed** | [triage and how it went](reviews/phases-1-4-gemini-triage.md) |

- F-62 (Phase 4 cleanup) was built inside batch B4c of Neon's fixes.
- The rulings are in [rulings.md](rulings.md); the code gotchas in [gotchas/](gotchas/).
- All source responses in the tests are hand-made (the cloud workspace can't reach the sources); real recordings in Phase 6.

## Waiting on the owner

1. **Phase 5's audit:** paste [reviews/phase-5.md](reviews/phase-5.md) to Gemini Neon (the prompt is in the chat); then merge Phase 5's pull request once its findings are fixed.
2. **Relay the two hand-offs** (O-19): `handoffs/library-api.md` to the Library-AI Rev1 chat, `handoffs/workstation.md` to the AI-Workstation chat.
3. Later, as the build reaches them: the owner inputs in [build plan §3](plan/build-plan.md) and the [release checklist](plan/release-checklist.md).

## Next steps, in order

1. Triage Neon's audit of Phase 5 and fix it as before.
2. The workstation install (the AI-Workstation chat, from [handoffs/workstation.md](handoffs/workstation.md)), then Phase 6 on the workstation.

## Session log

- **2026-10-17:** Brief v1. Claude reviewed it and proposed a stand-in library server, a style prototype first, and a code-drawn outline contender.
- **2026-10-19:** Brief v2: no dependency on the library; input is `teachers.csv`, output a Drive folder.
  - Claude reviewed it: authority match undefined; re-runs could pay twice; deliver through a synced folder.
  - Repo created. The GitHub connection was made, but pushes are refused until the Claude app is installed on the repo.
  - Claude wrote the planning notes: rules, requirements, architecture, contracts, decisions, questions, build plan and feature cards.
- **2026-10-19 (later):** The owner installed the Claude GitHub App; Claude's push to `main` works.
  - The owner's sample portraits arrived (in `Sample Portraits/`, committed on the owner's PC only). Claude moved them to `design/portraits/targets/` and `originals/`, under teacher-id names, and noted their sizes.
  - The targets are 500 px; the originals are small (250–340 px wide).
- **2026-10-19 (later):** The owner answered three questions:
  - the example originals are of unknown source, for evaluating the processing only (D-13);
  - credit metadata must be complete (D-14);
  - the harness is designed in a separate chat (D-15).
  The examples are to be used to evaluate the processing steps, so the style prototype goes ahead (D-16). Claude started the prototype (P0-3).
- **2026-10-19 (later):** Style prototype (P0-3), recipe 0.1.0.
  - Measured the owner's portraits: 45° grid, 110 cells across, line 6 px with a 2 px gap at 1,000 px, crop by eye-to-mouth distance.
  - Built the recipe in code and reproduced all three: figure overlap 0.88–0.97, tone error 0.05–0.07.
  - The code-drawn line matches the owner's, which supports Q-05.
  - Known gap: the stand-in cut-out is weak on a dark suit against a dark background (Holmes).
  - Fixtures and reference outputs saved for F-16.
- **2026-10-19 (later):** Owner feedback on the board:
  - Fillmore and Cady are book prints with a dot pattern, so descreen with an edge-preserving blur (D-17).
  - The owner's own method blended a subtly AI-enhanced copy at about 50% before the halftone.
  - The owner's AI cut-out did better than the stand-in.
  Recipe 0.2.0 adds descreening: a screen is detected in Fillmore and Cady, not in Holmes, and the texture is cleaner. The enhanced blend is added as PIP-13 and F-30 (align, then blend), pending Q-21, since it changes STY-04. The owner's cut-out tool becomes a trial contender (Q-18, Q-22).
- **2026-10-19 (later):** The owner adopted the AI-enhanced blend with the safeguards (D-18). All AI goes through OpenRouter with one key (D-19). There are no in-between files, so Claude proposes the prompts (D-20).
  - Recipe 0.3.0: one OpenRouter image call per original gives a restored copy on flat green, which supplies both the 50% blend (aligned, in the frame) and the cut-out.
  - Proposed models: Nano Banana Pro to start, with Nano Banana 2 and GPT Image 2 as challengers.
  - Mechanics checked on synthetic copies. Prompts are in `prototype/prompts/`.
- **2026-10-19 (later):** The owner asked how the larger AI copy is aligned. Claude explained, drew `prototype/out/alignment-explainer.png`, and added a local face-drift check (recipe 0.3.1).
  - The edge-preserving blur stays (D-23), and the AI copy now gets it too.
  - Claude read library-pipeline read-only (commit 363aa14). Its `collection/authors.csv` (182 active authors, 71 with dates, no Wikidata ids) becomes the source of `data/teachers.csv`, with stable ids and enrichment (D-22, IN-12, IN-13).
  - Sources widened at the owner's request (D-21). `spec/sources.md` proposes Wikidata/Commons, LoC, Internet Archive book plates (new rule R4: a pre-1931 book by or about the teacher, with a caption naming them) and Wellcome now; Smithsonian, NYPL and DPLA later. It also adds a permanent rights log (SRC-12).
  - New cards F-31 to F-35.
- **2026-10-19 (later):** Owner's new requirements (D-24..D-30):
  - no book extraction (Internet Archive omitted);
  - plan the other picture sources and detail them at the formal review;
  - up to 3 different portraits per teacher, checked visually;
  - three versions (original, white dots, black-and-white clipped to the outline);
  - organised by teacher;
  - an API for the library;
  - plan in dependency order with a tracker.
  Claude created `brain/tracker.md` (T-01..T-26), withdrew R4, SRC-13, F-33 and Q-24, and marked the run-based delivery as under rework. Next: T-01.
- **2026-10-19 (later):** T-01 discussion. The owner leans towards fully hosted, for the harness test. Claude's feasibility review is in `topics/T-01-where-it-runs.md`: feasible, since the AI runs at OpenRouter and the code steps need a small instance; build in layers; a deploy spike picks the host (Replit first, Railway or Render as the fallback). Tracker T-27 added (the harness's deploy duties).
- **2026-10-19 (later):** T-01 decisions D-31..D-35:
  - fully hosted, with a two-way API;
  - the authors list through GitHub (read-only token);
  - an admin page;
  - extra keys are fine, kept to a minimum;
  - the owner can deploy by hand from Replit (phone).

  Host options beyond Replit compared against ten requirements (Railway, Render, DigitalOcean, Cloud Run). Recommendation: Replit (the Rev1 rehearsal), or Railway for automatic deploys and staging.
- **2026-10-19 (later):** Railway explored in depth (notes in T-01). The owner may move Library-AI there too. Claude wrote `handoffs/harness-throwaway-test.md` (HT-01..HT-29), the throwaway hosted app the harness must build, deploy, test and tear down before feature work, and will keep it updated. The owner is checking Railway in the other chat.
- **2026-10-19 (evening):** Relayed from the library's planning:
  - host Railway, Replit spike skipped (D-36);
  - the library adopts this project's API, OpenAPI file and three-portrait scope (D-37);
  - approval and the main portrait are decided in the library and reported back (D-38).

  T-01 and T-05 closed, T-09 mostly decided, Q-09 superseded. Rev1's shared hosting review isn't on GitHub yet (latest Rev1 commit 2026-10-18), so it's copied once pushed. Next: T-02.
- **2026-10-19 (evening):** T-02 opened. Mock-ups of the black-and-white version's edge (A white line, B no line, C black edge) on light, dark and coloured pages. Proposals in `topics/T-02-three-versions.md`: original byte for byte plus a viewing copy; the white version at 1,000 px only; the black-and-white version as option A; version names; working files kept internally.
- **2026-10-19 (evening):** **T-02 decided** (D-39).
  - Black-and-white version: option C, black edge.
  - Original: kept byte for byte, with a PNG viewing copy.
  - The white and black-and-white versions come at 1,000 and 500 px.
  - The AI-enhanced copy and the cut-out mask are offered to the library.

  Recipe 0.4.0 makes them, and the outputs are in `prototype/out/versions/`. STY-08, STY-09 and OUT-11 added, OUT-05 amended, T-15 mostly decided. Next: T-03.
- **2026-10-19 (evening):** **T-03 decided** (D-40).
  - A different portrait means a different photograph; only the best copy of a photograph is kept.
  - Which three: the best-known image (Wikidata P18) first, then the best quality spread across life.
  - A better copy of an approved portrait is offered to the library.
  - A turned-down photograph returns only as a clearly better copy.

  PIP-14..PIP-17 added. Next: T-04.
- **2026-10-19 (evening):** **T-04 decided** (D-41): no category scheme. Only an approximate date is kept, to spread the three across life, and the library can correct it. PIP-18 added. Next: T-06.
- **2026-10-19 (evening):** **T-06 decided** (D-42).
  - Files live in the tool's Railway bucket, and the library keeps its own copy of everything it pulls.
  - Replaced and turned-down portraits are kept as history.
  - Backups cover the database only, at first.
  - The admin page is read-only: browse and run status.

  OUT-12 and OUT-13 added; OUT-01 and OUT-09 withdrawn. Next: T-07.
- **2026-10-19 (evening):** T-07 drafted as a full proposal (`topics/T-07-records.md`). Waiting for the owner's look; then T-08.
- **2026-10-19 (night):** T-07 accepted as proposed (D-43). T-08 opened, with the API's conventions mirroring the library's own.
- **2026-10-19 (night):** **T-08 decided** (D-44): one key, pull only, requests handled right away.
  - Wrote the OpenAPI contract (draft 1), its samples, a plain-words page, an offline check, and a hand-off note for the library chat.
  - OUT-14 added; IN-06 and IN-07 amended.

  Next: T-10.
- **2026-10-19 (night):** **T-10 decided** (D-45).
  - Active authors only.
  - Missing dates and Wikidata ids are filled only when Wikidata and the LoC name authority agree.
  - Teachers still unidentified are skipped and listed for the owner, with suggested additions for `authors.csv`.

  Q-01, Q-12, Q-13 and Q-26 resolved. Next: T-11.
- **2026-10-19 (night):** **T-11 decided** (D-46), after a review that checked each source against its documentation.
  - First build: Commons, the LoC and Wellcome, with no keys.
  - Smithsonian only if the coverage survey shows gaps.
  - NYPL dropped: its API was retired on 1 August 2026.
  - DPLA not used.

  Next: T-12.
- **2026-10-19 (night):** **T-12 decided** (D-47): engravings, drawings and paintings are accepted, and the trial decides. R3 also matches on LoC name ids. Next: T-13.
- **2026-10-19 (night):** **T-13 decided** (D-48).
  - Stylized portraits of public-domain originals are CC0, and credit "Portrait by New Thought Nexus, adapted from …".
  - CC BY and CC BY-SA originals pass their terms on (SRC-11).
  - Q-16 resolved. API draft 2 adds each file's licence link.

  Next: T-14.
- **2026-10-19 (night):** **T-14 decided** (D-49): the owner accepted the board as the starting point, with the outline drawn by code only. Model-drawn outlines are dropped. Cut-out limits proposed (PIP-19). Next: T-16.
- **2026-10-19 (night):** **T-16 decided** (D-50). Copies and different photographs are told apart by a fingerprint, feature matching (prototyped: copies 56–330 points, different ≤ 19) and a model tie-break. When unsure, it's the same photograph. PIP-20 added. Next: T-17.
- **2026-10-19 (night):** **T-17 decided** (D-51): a failed draft gets one remake with a fresh AI copy. The black-and-white version is checked by code. Q-06 and Q-07 resolved. Next: T-18.
- **2026-10-19 (night):** **T-18 decided** (D-52): Claude Haiku 5.5 for pre-checks, Claude Sonnet 5.5 for draft checks and tie-breaks. `same_photo.md` and `precheck.md` v2 written. Next: T-19.
- **2026-10-19 (night):** **T-19 decided** (D-53).
  - Nightly runs, with library requests handled at once.
  - Sources searched again monthly.
  - The owner hears through the library's daily email, the admin page and Railway's alerts.
  - Try-again notes guide a fresh AI copy.

  Next: T-20.
- **2026-10-20 (just after midnight):** **T-20 decided** (D-54).
  - Caps: $100 for the first run; then $10 a night and $30 a month; $30 for the trial.
  - The owner sets a credit limit on the OpenRouter key.
  - Owner inputs updated for the hosted app (O-4, O-8..O-11).

  Next: T-21.
- **2026-10-20:** **T-21 decided** (D-55): one admin password; the same OpenRouter key in every environment, with low caps off production. RUN-10 added. Next: T-22.
- **2026-10-20:** **T-22 decided** (D-56): the trial compares the three enhance models. The checker picks the winner and the owner can veto. Each result is also shown without the blend. Q-19 resolved. Next: T-23.
- **2026-10-20:** **T-23 decided** (D-57).
  - TypeScript, like the library, so the harness rehearses the same toolchain.
  - `spec/architecture.md` rewritten (v2, hosted). It includes a porting spike for the image steps (OpenCV.js) with a fallback for each known gap.
  - The Python prototype stays as the reference.

  Q-15 resolved. Next: T-24.
- **2026-10-20:** T-24 proposed in full: the testing approach rewritten for TypeScript (node:test, PGlite, contract and smoke tests). Next: T-25, the feature cards.
- **2026-10-20 (overnight):** Consistency pass and card drafts, at the owner's request, before the outside reviews.
  - `spec/requirements.md` consolidated: every ID kept, each item restated for the hosted API app with its origins.
  - B2 items whose new wording needs the owner's OK are gathered as Q-27.
  - `plan/build-plan.md` rewritten: phases, Phase 0 states, harness workflow in TypeScript, spend, risks (R-13 porting, R-14 retired APIs, R-15 the library's readiness).
  - Feature cards redrafted (`plan/features.md`).
  - The API contract (draft 3) adds the teacher's LoC name id.
- **2026-10-20 (overnight, later):** A fresh-eyes consistency review (a separate agent) found 25 issues, all fixed.
  - **The biggest:**
    - full teachers would never be searched for better copies (raised as Q-28);
    - the trial's environment, now production before the release, so its cache carries over;
    - the environment rules: pull-request copies stubbed, staging by hand.
  - **The contract (draft 4):** the source and match vocabulary unified, a `skipped` search state, where ids and dates came from, `replaced` and `another_original` defined, and the health fields.
  - **Elsewhere:**
    - the outbound allowlist gains the bucket endpoint;
    - the admin password moves to the database;
    - LoC pacing is set at 87 s for 30 calls;
    - the trial gets sub-budgets;
    - stale decisions are marked superseded;
    - the library hand-off note is updated;
    - a prompt is added for classifying Try-again notes.
- **2026-10-20 (morning):** The owner answered both questions.
  - **Q-27 → D-58:** the bulk-upload zip is dropped, and B2's checks are restated for the API.
  - **Q-28 → D-59:** full teachers are searched monthly for better copies, and the first-run cap is a total for the first pass.

  No questions are open. The PORT reconciliation waits for Rev1's push.
- **2026-10-20 (afternoon):** **Argon's review merged** (19 points, all accepted; D-60 and D-61 from the owner). Requirements PIP-21..PIP-23 and TRI-09 added; the contract is draft 5 and the cards draft 3. Making the porting references showed the prototype's crop had been measured with a different face detector, so recipe 0.5.0 re-measures it with YuNet (committed in `models/`). The references are in `prototype/parity/`.
- **2026-10-21:** **Adapted to the Coding Harness** (its instructions of 2026-10-20). The owner chose a 24-hour veto window (D-66), one OpenRouter key (D-67) and the admin front page (D-68); the harness chat's decisions are D-62..D-65. RUN-11 (jobs over the web) and RUN-12 (a real health check) added; the trial moved to staging, so production's first deploy is the release; 18 cards in format 1, with F-49..F-55 new. Questions for the harness chat in `handoffs/harness-questions.md`.
- **2026-10-22:** **The harness's updated instructions** (to HD-59) merged from the owner's PC, where the harness chat had committed them before that copy had our adaptation commits. Applied: card tests run by path with TAP (`test_card`), unique test names, what each card creates (in the 18 converted cards' goals), contracts before tests on size L cards, fast-forward merges, `deploy.starts_at: F-36`, pull-request copies based on staging and a health check naming its environment, database and bucket (contract draft 7), soft per-card caps (D-69). The questions for the harness chat are still open.
- **2026-10-23:** **Hosting moved to Northflank** (the harness chat's HD-60, recorded as D-70, superseding D-36), after Railway disclosed on 2026-10-21 that attackers may have read customers' environment variables. Claude's choices with it (proposed): Cloudflare R2 for files (three buckets, a token each, pull-request copies under a prefix); templates in `northflank/`; empty, seeded preview databases living at most 3 days; production building the promoted commit through its own release flow (backup, migrate, deploy); `PORTRAITS_ENV`; a liveness route `/api/v1/live` (contract draft 8). Updated: requirements (IN-11, SRC-01, OUT-12, RUN-01, RUN-05, RUN-07, RUN-09..RUN-12, TRI-06), architecture, `harness.yaml`, cards F-36, F-37, F-49, F-51, F-17, F-50, the build plan (owner inputs, new O-14; environments; hosting cost about $25 a month for production plus staging while it runs), the release checklist, the throwaway test (HT-32 tightened, HT-33 added), T-01, and the harness questions (8 to 12 new; 7 settled).
- **2026-10-23 (later):** **All cards in format 1** (D-71). The harness chat's sample check passed and its twelve answers came back (HD-65). Claude converted the other 34 cards (features draft 5), each with what it creates, main and failure examples, Owns, Reads and marked checks; reworded F-47's Side effects; added `spend: /api/ops/spend` to `harness.yaml`; and wrote the credential names into the cards and the build plan. To pass the harness's real `harness cards check` (run here on a read-only clone of the harness repo), F-01 became the only card that changes `package.json`, with the packages listed in the architecture. F-36 now depends on F-03 and F-41 on F-30, with `renderPortrait` in F-41; F-35's suggestions live on the teacher's record (T-07). The checker says "All good".
- **2026-10-23 (evening):** **The harness's Northflank layout** (HD-70, recorded as D-72): a shared build service in staging, web and worker deployment services in each project, the `pr-copy` preview blueprint (6 hours), production deploying staging's tested build. With no release workflow, the app migrates itself at start-up under a lock, and the nightly schedule moved from a cron job into production's worker. F-36 makes a `Dockerfile` and a setup note instead of templates. Updated: requirements, architecture, cards (F-01, F-25, F-31, F-36, F-47), `harness.yaml`, build plan, release checklist, throwaway test, harness questions.
- **2026-10-24:** The harness's three hosting rules (HD-71) recorded as D-73: copies name everything after themselves, API roles with project permissions only, CD off. Architecture, O-8, build plan, release checklist, throwaway test and harness questions updated.
- **2026-12-09:** **New direction** (D-74..D-79). The owner no longer waits for the Coding Harness: Claude builds the tool with Rev1's process. No web server: the tool runs locally on the AI workstation, from the nexus-ai app, and pushes portraits to the library the way the books go (packages through the intake bucket), with decisions coming back by polling. Claude proposed Python (D-78) and, after researching local models, local checks and enhancement first (D-79: a vision model on the worker card shared with library-pipeline, Real-ESRGAN and BiRefNet, a Qwen image-edit fallback, the cloud last). Parallel agents rewrote the requirements, architecture (v3), contracts (package and outbox), build plan, release checklist, playbook and briefs, and the 53 cards (draft 6); a reconciliation pass made them agree. Hand-offs written for Rev1's chat and the workstation's chat. Harness files moved to `history/harness/`.
- **2026-12-09 (23:10):** The owner said yes to all the recommendations: D-78 (Python) and D-79 (local models first) confirmed; D-80 `library-ship` ships portraits, D-81 Python 3.13+, D-82 one shared vision model. Q-30..Q-33 resolved; Q-29 waits for Rev1's chat. The Phase 1 build starts.
- **2026-12-10 (overnight):** **Phases 1–4 built** by the playbook with many parallel agents: 38 cards and four gates merged, with locked tests first, a fresh review for each card (second looks on fix commits) and a verifier for each gate. The recipe in the package matches the prototype (figure overlap 1.000). Three cross-card bugs found by gates and reviews were fixed (held originals turning refused, the owner's list ids being overwritten, a stale worker writing to a reclaimed job). One merge went in on a red suite because a helper hid the failure; fixed and the helper corrected. Phase notes, review packets, gotchas and rulings written; milestone pull requests opened; waiting for the owner's review.
- **2026-12-10 (evening):** Gemini Neon's audit of Phases 1–4 arrived (14 must-fix, 15 should-fix, 4 nits) and was triaged: all accepted but three parts; fixes in 14 batches on `review/<batch>`, F-62 folded in.
- **2026-12-10 (night):** **All 14 fix batches merged** into the phase branches, each with locked regression tests, a builder, a fresh review and, for four batches, fixes and a second look (licence parsing, spend and retries, the offline guard, LoC images). Phases merged forward; phase/4 holds everything, 1,681 tests passing. Rulings written; PIP-25 (enhance prompt v2), the host list (`thumb.wikimedia.org`) and the workstation hand-off updated. The pull requests are ready to merge.
- **2026-12-11:** At the owner's request, Claude merged pull requests #1–#4 into `main` (D-83), after merging `main` into each phase branch so GitHub saw one merge base. `main` matches the tested phase/4 code; its full suite passed (1,681). The owner is running another review round before Phase 5.
- **2026-12-12:** Neon's round 2 audit (on `review/round-2`) triaged: all 18 findings accepted, no owner decision needed. Fixed in 7 batches on `fixes-round-2`, each with locked tests, a builder, a review and second looks where asked (three batches needed one: CC licence text, an endpoint error message, a non-ASCII header booked as spend). Six locked tests changed by ruling. Full suite 2,003 passed. Pull request #5 opened; Phase 5 duties noted on F-25's card.
- **2026-12-12 (afternoon to night):** Pull request #5 merged (D-84). **Phase 5 built:** F-11 and F-24 (built earlier) rechecked and merged, then F-23, F-25, F-05, F-58, F-28, F-48, F-45, F-59, F-22 and the gate F-26, each with locked tests, a builder, a review and, for eight cards, fixes and a second look. About twenty rulings where cards' tests met. Full suite 2,377 passed. The workstation hand-off's §6 now points at the tool's `app-calls.json` and status schema. Notes, packet and JSON samples written; milestone pull request opened.
