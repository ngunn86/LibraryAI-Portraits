# Hand-off to the library's planning: portraits arrive as packages

**From:** Nexus Portraits planning, 2026-12-09. **For:** the Library-AI (Rev1) chat, relayed by the owner.
**Read in Rev1 at:** `dd5fcb3` (main, round 31). Nothing in Rev1 was changed; every Rev1 change below is a suggestion for a Rev1 planning round.
**Contracts** (in ngunn86/LibraryAI-Portraits, `brain/contracts/`; copy them unchanged, with the commit):
- `portraits-package.schema.json` + sample: **"nexus portraits package 1"**, draft 1, with its answer document "nexus portraits answer 1" (OUT-15);
- `portraits-outbox.schema.json` + sample: **"nexus portraits outbox 1"**, draft 1, the route Rev1 would serve (OUT-16);
- `portraits-package.md` (plain words, with the table of the tool's words and Rev1's) and `check_contracts.py`.

The portraits API of 2026-10-19 (draft 8) is **withdrawn**; nothing of it was built on either side.

## What changed here

| Decision | What it means for the library |
|---|---|
| D-74 | Claude builds the tool directly, card by card, with Rev1's own process. The Coding Harness is out, so **the tool is no longer the harness's proving project** (readiness gate G10) |
| D-75 | The tool runs on the owner's AI workstation, not on a web server: no Northflank, no URL, no admin site |
| D-76 | **Portraits are pushed, like the books.** Each finished portrait is a package (its files and `manifest.json`); the workstation ships it to the library's intake bucket under `portraits/`. **Decisions come back by the tool polling** a small library endpoint with a portraits key. The library never reaches the workstation |
| D-77 | The owner runs the tool from the nexus-ai app. Approving portraits stays in the library's queue |
| D-78, D-79 | Python, and local models first. No change for the library, except `made_with` in the manifest says which route made each portrait |

Unchanged: up to three portraits per teacher, each a different photograph; the three versions at 1,000 and 500 px; every file with its own licence and credit; `replaces` and the swap (D-40, D-61); approximate date and best-known corrections (D-41); turn-down reasons; readers see only an approved portrait or the blank one.

## Decisions for the owner to relay (recommendation: yes to all)

1. **Take portraits from the intake bucket's `portraits/` prefix**, as library-pipeline's hand-off proposes for books: a second door beside FB-04's `DriveDoor`, reading `portraits/<teacher_id>/<portrait_id>-v<N>/manifest.json` (N = 1, 2, … counting re-issues of the same portrait), checking every file's SHA-256, then making a queue item. Same bucket, same read-only key, same 60-day rule.
2. **Serve `GET /api/v2/portraits/outbox?after=<cursor>`**: the admins' decisions and requests, oldest first, each with a library-made id, applied once by the tool.
3. **Bring back a narrowed portraits key** (API-063): allowed that one route, nothing else.
4. **Replace G10** (the harness proved on this tool) with nothing for the portraits: Rev1's gate no longer depends on this project.
5. **Accept the cut-out photo** (added 2026-12-12, D-85 here): two more optional files in each package, `cutout-1000.png` and `cutout-500.png` (roles `cutout-1000` and `cutout-500`), the photograph itself in the portraits' square crop, cut out on transparency. The library may keep and show them, or ignore them; the contract already lists them.

## Exactly what Rev1 would change

**Stylized portraits** (`brain/spec/portraits.md`):
- **Intro paragraph:** "the library pulls finished portraits ... from the tool's own API" → "the workstation pushes finished portraits as packages through the intake bucket, and the tool polls the library's portraits outbox for decisions (D-76 there)". The contract is `portraits-package.schema.json`, not `portraits.manifest.schema.json`.
- **PORT-090:** rewrite. The portraits intake (a scheduled job, as SEC-077) reads new packages from `portraits/` in the intake bucket, oldest `made` first; validates the manifest and every file's checksum; copies the files into the files bucket; makes the queue item (PORT-060) and the people screen's records (PORT-061); matches by `teacher_id` (DATA-011); refuses an unmatched teacher or a missing licence by name in the daily email (as now). `replaces_waiting` withdraws the waiting queue item; `replaces` makes it a swap; `request_id` closes the request; `supersedes` is a new version of the same portrait (`-v2` naming `-v1`; the files may be the same when only the record was corrected; back to the queue if a file changed). The library's decisions and requests go into the outbox (OUT-16 here) instead of being sent. *Test:* the tool's sample packages import unchanged; a bad checksum waits, an unmatched teacher is refused by name; each admin action appears once in the outbox in the contract's shape.
- **PORT-091:** rewrite: the tool is a local Python tool on the owner's workstation (D-74, D-75, D-78 there), built by Claude, not the harness's proving project; it completes against its own contracts and a library stand-in (its F-05). Drop "one completed harness run on the hosted tool" from the *Test*.
- **PORT-016** (tool snapshot): "runs on the owner's PC" → "runs on the owner's AI workstation, nightly and when the owner starts it from the nexus-ai app"; it takes the library's requests from the outbox (PORT-090).
- **PORT-041:** "as the tool's API delivers it" → "as the tool's package delivers it"; `synced_at` with the tool's change cursor → `taken_at` with the package name. Map the tool's words on intake (`credit` → `credit_line`, `licence_url` → `licence_link`, `matched_by`, `source`; the table in `portraits-package.md`). The package's `files` carry the original, its viewing copy, the four versions, the cut-out photo at two sizes (D-85), the enhanced copy and the mask; the library may keep only what it shows.
- **PORT-060:** "which the sync sends to the tool" → "which goes into the portraits outbox". **Try again's choices:** the crop (closer or wider) and the outline can't change under one recipe; the tool answers them `refused` (`crop_note`, `outline_note`). Suggest dropping those two choices, or keep them and show the tool's answer. Turn it down asks the reason (`not_this_teacher`, `do_not_use`, `quality`, `other`).
- **PORT-061:** "a note field the sync sends to the tool" → "requests that go into the outbox" (`another_original`, `try_link`); Remove is `turn_down`. The tried originals and why each was set aside: the tool no longer serves its records; drop that part, or show only the tool's answers (`portraits/_answers/`).

**Security and operations** (`brain/spec/security-and-operations.md`):
- **SEC-077:** "calling the portraits tool's API ... sending the library's decisions" → "reading new portrait packages from the intake bucket's `portraits/` prefix, hourly; skipped, not failed, while the prefix is empty or the intake key isn't set (rule 12)". Decisions need no job: the outbox is read on request.
- **SEC-010's table:** remove `PORTRAITS_API_URL` and `PORTRAITS_API_KEY`. The intake bucket's read-only key (from library-pipeline's hand-off) covers portraits too.

**API** (`brain/spec/api.md`, `brain/contracts/api.openapi.json`):
- **API-063:** revive, narrowed: the portraits key, made by the site owner, stored only as a hash, shown once, allowed `GET /api/v2/portraits/outbox` and nothing else (no `POST /api/v2/portraits`, no `GET /api/v2/portraits/requests`, no `GET /api/v2/teachers`). *Test:* the key is refused on every other route; every other key is refused on the outbox (`out_of_scope`).
- **A new API line** after API-063 for the outbox route itself: oldest first, `after`/`limit`/`next_cursor`/`more`, items kept at least 90 days, 410 `cursor_too_old`, Rev1's `Error` shape. The shape is `portraits-outbox.schema.json`.
- **API-062:** narrow to "the API takes no uploads": books and portraits both arrive through the intake bucket (Drive no longer, per library-pipeline's hand-off).
- **`api.openapi.json`:** its portraits routes are stale even today (API-063 is withdrawn, yet `/api/v2/portraits/requests`, `POST /api/v2/portraits`, `toolKey`, `PortraitRecord`, `PortraitTeacher`, `PortraitRequest` and the `toolKey` on `/api/v2/teachers` remain). Replace them with the outbox route and a `portraitsKey` scheme.

**Admin** (`brain/spec/admin-experience.md`):
- **ADMIN-123:** tool keys: add the portraits key back, "for the portraits outbox (API-063)", beside library-pipeline's.
- **ADMIN-127:** the job list's "the portraits sync" becomes "the portraits intake" (SEC-077); the count stays.

**Contracts** (`brain/contracts/`):
- **README:** the portraits row → "The portraits package and outbox (`portraits-package.schema.json`, `portraits-outbox.schema.json`, from LibraryAI-Portraits) | PORT-090, API-063 | the workstation → the intake bucket; the library → the tool's poll". Its "Portraits manifest (2026-10-17)" bullet under Claude's choices goes.
- **`portraits.manifest.schema.json` and its sample:** retire (to history), with `validate.py`'s entry for them; add the two new schemas and samples to `validate.py`.

**Owner's checklist** (`brain/owner-checklist.md`):
- **O-25:** rewrite: "make the portraits key in Keys (ADMIN-123) and place it in the tool's `/etc/portraits/env` on the workstation" (it's this project's O-11). Due: before the tool's first delivery. If late: no decisions reach the tool; portraits still arrive in the queue.
- **O-26:** unchanged in substance. The shared `teacher_id` now also comes in each portrait package's `teacher` block, beside `wikidata_qid`, `lcnaf_id`, name and dates.

**Readiness, status and plan:**
- **G10** (`brain/fable-notes.md`, the readiness gate table, and the lines that cite it): withdraw for the portraits tool (this project's D-74). If the harness is still to be proved before Rev1, it needs another project; that's for Rev1's and the harness's chats.
- **`brain/open-questions.md`:** the line "The portraits tool's repo: its host (Northflank ...)" and item 15 → "The portraits tool: settled 2026-12-09 as a local tool on the workstation that pushes packages (its D-74 to D-79); Rev1 adopts the package and outbox contracts at a planning round".
- **`brain/status.md` item 11:** "the harness's proving project, a standalone app ... with Rev1's build environment contract as its first real configuration" → "a local tool on the workstation, built by Claude, that delivers portraits as packages through the intake bucket and reads decisions from the outbox (PORT-091)". The status table's portraits row: owner input "the tool's repo and keys; its harness run (G10)" → "the portraits key (O-25)".
- **`brain/build-plan.md`:** phase 8's "the portraits sync" → "the portraits intake and outbox"; the Stylized teacher portraits work area's done-when → "the tool's sample packages import into the queue unchanged with their versions and the original's record; a bad checksum waits and an unmatched teacher or missing licence is refused by name; each decision and request appears once in the outbox in the contract's shape"; the lines at "The portraits tool, the harness's proving project" (Releases), "Alongside: ... the portraits tool (G10)" and "The portraits tool is the harness's proving project" (Notes for mapping the build), updated to match.

## What this project would like back

1. **Adoption** of the two contracts at a Rev1 planning round, or the changes Rev1's builders want. The package is this project's contract; the outbox becomes Rev1's once adopted.
2. **The library's API host name** when it's known, for the tool's network allowlist (SRC-01) and the workstation's firewall rule.
3. **New portraits waiting** in the daily admin email (D-53), now counted from the intake.

## Change log

- **2026-12-12:** the cut-out photo (D-85): two optional files and roles, `cutout-1000` and `cutout-500`, in the package contract (changed in place, since Rev1 hasn't built its intake yet); decision 5 above.
- **2026-12-09, same round:** package folders are named `<portrait_id>-v<N>`, not by a file's hash, so a re-issue with a corrected record can keep the same files (contracts and check updated).
- **2026-12-09:** rewritten for D-74..D-79: the portraits API (draft 8) withdrawn; packages through the intake bucket and the outbox route proposed.
- 2026-10-19 to 2026-10-23: the portraits API hand-off (drafts 1 to 8), now in `brain/contracts/withdrawn/`.
