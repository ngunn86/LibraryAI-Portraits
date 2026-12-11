# CLAUDE.md: Nexus Portraits

Read this first. `AGENTS.md` and `GEMINI.md` point here, so every agent works from the same rules.

## What this project is

Nexus Portraits is a **local Python tool on the owner's AI workstation** (D-75, D-78). It reads the owner's list of New Thought teachers (library-pipeline's `authors.csv`, through GitHub). For each teacher it:

- finds up to 3 different public-domain or openly licensed photographs that certainly show them, from the adopted sources by strict match rules (`brain/spec/sources.md`);
- turns each into portraits in the owner's halftone style:
  - white dots and a thin white outline on transparency;
  - a black-and-white version with a black edge;
  - both at 1,000 and 500 px;
- checks the drafts, with local models first and the cloud only as a fallback (D-79);
- keeps each portrait, by teacher, with its original and a full rights record, on the archive drive (`/archive/portraits/`).

**How the owner runs it:** from a Portraits section in the **nexus-ai app** (D-77). The app calls the tool's commands (`portraits <command> --json`) and starts its long runs as systemd units; starting, shipping and spending are the owner's taps. There is no admin website.

**How portraits reach the library (D-76):** each finished portrait becomes a **delivery package** (its files and a `manifest.json`). The workstation ships packages to the library's intake bucket, as it does the books. The library's decisions (approve, turn down, try again, find another, the main portrait) come back by **the tool polling** a library endpoint. Admins approve portraits in the library's own queue. Nothing the tool makes goes live by itself.

**Who builds it:** Claude, card by card, with Library-AI Rev1's process (D-74). The Coding Harness is no longer involved; its files are in `brain/history/harness/`.

## Where things stand

**Phases 1–4 are built and on `main`** (2026-12-11): foundations, teachers and sources, imaging, and models, audited and fixed. The current state is in [brain/status.md](brain/status.md).

- The **planning round of 2026-12-09** rewrote the plan for the owner's new direction (D-74..D-79): built by Claude, run on the workstation, packages pushed to the library, the nexus-ai app as the interface, Python, local models first.
- The earlier planning (T-01..T-23, D-01..D-61, through [brain/tracker.md](brain/tracker.md)) still stands where D-74..D-79 don't replace it: the sources, match rules, style, versions, checks, rights records and failure policy.
- `prototype/` (Python, recipe 0.5.0) is the working recipe. It is **moved into the package** in Phase 3, not ported.
- **Next:** the owner's second review round of `main`; then **Phase 5** (pipeline, delivery and the nexus-ai interface).

## Repo map

| Path | What it holds |
|---|---|
| `brain/README.md` | Index of the notes and their conventions (IDs, status words, how to edit) |
| `brain/status.md` | Where planning stands, what's blocked, what's next, session log |
| `brain/tracker.md` | The planning tracker: every topic, in dependency order, with status and an append-only log |
| `brain/decisions.md` | Decision log (D-numbers), with dates and who decided |
| `brain/open-questions.md` | Open questions (Q-numbers), each with a proposal, waiting for the owner |
| `brain/brief/` | The owner's briefs, verbatim. v2 (2026-10-19) is current, as extended by the decisions |
| `brain/spec/requirements.md` | **The normative requirements**, with stable IDs. This is what gets built and tested |
| `brain/spec/architecture.md` | The local tool: Python package layout, the workstation install, SQLite, files, models, settings, secrets |
| `brain/spec/sources.md` | Image sources: which to adopt, match rules, rights evidence, the rights log |
| `brain/contracts/` | Contracts shared with the library: **the delivery package** (`portraits-package.*`, D-76) and **the decisions outbox** (`portraits-outbox.*`), plus the teacher list's form |
| `brain/plan/build-plan.md` | Phases, gates, owner inputs, testing approach, spend plan and risks |
| `brain/plan/features.md` | **Feature cards in build order**: what gets built, one card at a time, with acceptance checks |
| `brain/plan/release-checklist.md` | The owner's steps around the first delivery |
| `brain/reference/` | How the build runs: the conductor's playbook (`build-process.md`) and the test author's and builder's briefs, from Rev1. Rev1 files copied unchanged go in `brain/reference/rev1/`, with their commit |
| `brain/handoffs/` | Documents for the owner's other chats, **kept current**: `workstation.md` (what the workstation's planning installs and runs for the tool) and `library-api.md` (what Rev1 adopts: receiving packages, the outbox endpoint, the portraits key) |
| `brain/topics/` | Longer discussions of tracker topics (for example T-01, where it runs) |
| `brain/reviews/` | Feedback from reviewing agents and the milestone audits. See its README |
| `brain/history/harness/` | Retired Coding Harness files (D-74), kept for the record |
| `brain/rulings.md`, `brain/gotchas/` | Written during the build by the conductor: card rulings (never owner decisions) and gotchas about the code |
| `design/portraits/` | The owner's three hand-made portraits (the style target) and their originals; see its README |
| `prototype/` | The Python recipe (0.5.0), its fixtures and outputs, the prompts, and `parity/` (per-operation references the moved code is checked against) |
| `models/` | The YuNet face detector (MIT), committed so the build and tests never download it; see its README |

## When you're a build agent

The build is run by a Claude session, the **conductor**, which spawns fresh subagents for each card: a **test author**, a **builder** and a **reviewer** (see `brain/reference/build-process.md`). If your prompt says you're one of them, this file's planning rules (reading the notes in order, recording decisions, updating status) don't apply to you:

- read what your brief names (`brain/reference/test-author-brief.md` or `builder-brief.md`, your card, the specs it covers), and any other file you need;
- change only the files your card's `Owns` lists (a test author: the card's acceptance tests, `tests/acceptance/test_<slug>_*.py` with slug `f07` for F-07, and its fixtures in `tests/fixtures/<slug>/`). Never edit `brain/`, the cards, the contracts, `design/`, `prototype/parity/` or the locked tests of any card;
- commit only to the card's branch (`build/<card>`), and only when your prompt asks; never merge, deploy or install anything on the workstation;
- if a spec or a test looks wrong, stop and explain in `BLOCKED.md`. The conductor rules, or asks the owner;
- a reviewer changes nothing: it gives a verdict.

The rest of this file (the rules below, and the build section at the end) still applies.

## Rules for every agent

1. **The owner decides.**
   - Items marked **fixed** come from the owner. Don't change them; raise a question instead (a build agent writes `BLOCKED.md`).
   - Items marked **proposed** are Claude's suggestions; the owner can veto. Reviewers are welcome to challenge them.
   - Items marked **open** point to a question in `brain/open-questions.md`.
   - The owner delegates technical choices: go with the best suggestion, mark it *proposed*, and bring the owner only what they must decide, briefly.
2. **IDs are permanent.** Never renumber requirements (`SCOPE-`, `IN-`, `SRC-`, `STY-`, `PIP-`, `OUT-`, `RUN-`, `TRI-`, `AC-`), features (`F-`), owner inputs (`O-`), risks (`R-`), decisions (`D-`) or questions (`Q-`). Retire an ID by marking it *withdrawn* (with the date and the decision), and add new IDs at the end of their group.
3. **Other projects are read-only from here:** Library-AI---Rev1, library-pipeline and AI-Workstation. Never write to them.
   - Anything this project needs from Rev1 is copied into `brain/reference/` unchanged, with the source commit noted.
   - The tool reads library-pipeline's `collection/authors.csv` (IN-12) and nothing else of it.
   - What the tool needs from the workstation (its account, folders, units, firewall, model servers, shipping) goes through [brain/handoffs/workstation.md](brain/handoffs/workstation.md); the workstation's own planning installs it. What it needs from the library goes through [brain/handoffs/library-api.md](brain/handoffs/library-api.md).
4. **Keys never go in the repo, chat, logs, reports, packages or JSON answers.** On the workstation they live in `/etc/portraits/env` (root:portraits, 640), placed by the owner, and are read at start (IN-11, RUN-13). Tests never need a real key.
5. **Originals come only from the adopted sources in `brain/spec/sources.md`, by the match rules in `SRC-03`.**
   - The tool never reads Library-AI's scans or the owner's reference shelf.
   - Its one network client (`net/client.py`) refuses every host not on the allowlist (SRC-01): the sources (Wikidata, Commons, `upload.wikimedia.org` and `thumb.wikimedia.org`, the loc.gov hosts, Wellcome), `api.github.com` for the teacher list, the library's API host for the decisions poll, `openrouter.ai` only when the cloud fallback is switched on, and the local model servers on loopback. The workstation's firewall enforces the same list for the `portraits` account.
   - The tool never uploads: shipping packages is the workstation's job (OUT-15).
6. **Testing follows the owner's standard: features work reasonably well and without bugs.**
   - No scientific evaluation and no coverage targets.
   - Tests run offline: fixtures, recorded source responses, a stub model client, a fake clock. GPU and model steps are tested through stubs and small fixtures.
   - **Live checks only in Phase 6, on the workstation**, on cards whose side effects allow them; paid (cloud) calls only there, and never past the spend cap.
7. **Notes are edited in place.**
   - When the owner settles something, Claude records it in `brain/decisions.md` (dated) and updates the affected requirement's status.
   - `brain/status.md` is updated at the end of each working session.
   - The two hand-offs are kept current, each with a change-log line: `brain/handoffs/workstation.md` whenever a decision changes the install, accounts, paths, units, network, models or shipping; `brain/handoffs/library-api.md` whenever it changes the package, the outbox or the portraits key.
8. **Reviewers write in `brain/reviews/` and don't edit the spec directly.** Claude merges accepted points and records the decisions.
9. **Plain language for the owner** (a beginner), with exact names (paths, commands, fields) where the build needs them. Link rather than repeat.

## During the build

The build follows Rev1's process; the practice is in [brain/reference/build-process.md](brain/reference/build-process.md), the cards in [brain/plan/features.md](brain/plan/features.md), the phases and gates in [brain/plan/build-plan.md](brain/plan/build-plan.md).

- **One card at a time**, in the order of the cards, once every card in its *Depends on* is merged.
- **Tests first:** a fresh test author writes the card's acceptance tests on `build/<card>` and commits them as locked. A fresh builder builds to them. A locked test changes only through its test author, after a ruling recorded in `brain/rulings.md`.
- **The conductor runs the tests** in Claude's cloud workspace, in a clean venv, on the card's final commit (`pytest`). There is no check runner on the workstation.
- **Review:** a fresh reviewer reads the card's commits; when it asks for fixes, a second fresh reviewer reads just the fix commits.
- **Merge:** Claude merges a card into its phase branch (`phase/<n>-<name>`, `--no-ff`) once its tests pass and the reviewer signs off. At the end of each phase, the owner merges **one pull request per milestone** into `main`, after a Gemini Neon audit is triaged. Planning rounds go on `planning/<name>` and Claude merges them into `main` once their notes are written, and tells the owner.
- **Never** push a card straight to `main`, merge a milestone, deploy, or install on the workstation. The install is the workstation's planning's job (Phase 6 starts after it).
- **Paid calls only in Phase 6 checks marked *paid* or *live*, under the spend cap.** Stubbed cards must not need a key.
- If a card is stuck, it's parked only if it says *Parkable: yes*; otherwise the conductor stops and tells the owner.
- Never change a **fixed** requirement, a contract or the style rules to make a check pass. A build agent writes `BLOCKED.md` instead.
- **At each phase's close:** the phase's notes in `brain/reviews/`, updates to `brain/reference/` (the playbook and briefs), and the code gotchas in `brain/gotchas/`.
