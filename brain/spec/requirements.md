# Requirements: Nexus Portraits

**Status: rewritten 2026-12-09 for D-74..D-79.** Built by Claude card by card (no Coding Harness), run on the owner's AI workstation (no web server), written in Python, delivering portraits as packages the workstation ships to the library, with the library's decisions fetched by polling, a Portraits section in the nexus-ai app as the owner's interface, and local models first.

This file is normative. "Must" is required; "should" is the default unless a good reason is recorded. Every requirement has:

- **an ID**, which is permanent;
- **a status:** *fixed* (the owner's), *proposed* (Claude's, open to review), *open (Q-nn)* or *withdrawn*;
- **an origin:** B2 = the current brief, B1 = the first brief, C = Claude, D-nn = a decision in [../decisions.md](../decisions.md);
- **Verify:** how a machine, or rarely the owner, confirms it. `F-nn` names the feature card that builds the check ([../plan/features.md](../plan/features.md)). Checks run offline in Claude's cloud workspace; checks marked *live* run on the workstation in Phase 6.

Conventions are in [../README.md](../README.md).

> **Rewritten 2026-12-09** for the owner's new direction (D-74..D-79):
> - **Withdrawn:** OUT-13 (the admin site; replaced by RUN-14), OUT-14 (the tool's API; replaced by OUT-15 and OUT-16), RUN-11 (jobs started over the web).
> - **Rewritten:** SCOPE-01, SCOPE-02, SCOPE-04, IN-06..IN-08, IN-10, IN-11, SRC-01, PIP-02, PIP-03, PIP-09, PIP-10, PIP-13, PIP-20, PIP-22, OUT-02, OUT-03, OUT-06, OUT-07, OUT-10..OUT-12, RUN-01, RUN-03..RUN-10, RUN-12, TRI-03..TRI-07, TRI-09, AC-02, AC-03, AC-05, and the smaller wording elsewhere (no admin page, no bucket, no staging).
> - **New:** RUN-13..RUN-16, OUT-15, OUT-16, PIP-24, PIP-25, AC-07.
> - Setting names: the recipe's values keep the Python prototype's `snake_case` names (for example `enhance_blend`), under `recipe.`; every other setting has a dotted name (`library.api_base`, `models.cloud.enabled`, `models.steps.<step>.route`, `worker_card.max_minutes_per_night`, `restore.edit_fallback.damage_threshold`, `models.steps.draft_check.alternate`). The settings module is `src/portraits/config.py`; see [architecture.md](architecture.md), *Settings*.
> - Reconciled the same day with the cards of features draft 6 (each *Verify:* names live cards only).
>
> **2026-12-12, the owner's view (D-85..D-89, T-28):** new STY-10 (the cut-out photo, kept on the workstation only), IN-14 and IN-15 (the tool's own added teachers and importing them), RUN-17..RUN-19 (preferred versions, browsing, the queue); amended IN-01, OUT-11, OUT-15 and RUN-14. Built in Phase 5b (F-63..F-69).
>
> **Consolidated 2026-10-20** after tracker topics T-01..T-23 (D-31..D-57), with the owner's two calls of the consistency pass (D-58, D-59) and Argon's review merged (PIP-21..PIP-23, TRI-09; D-60, D-61). The history of each change is in [../decisions.md](../decisions.md) and in git.
>
> **One thing is still open:**
> - **PORT reconciliation (section 10):** Library-AI---Rev1's PORT-090 and PORT-091 still describe the library pulling from a hosted tool built by the harness. Rev1 will change them to the push design (packages and the outbox poll, D-76), through the hand-off [../handoffs/library-api.md](../handoffs/library-api.md).

---

## 1. Scope

**SCOPE-01 · What the tool does** *fixed* · B2, D-25, D-26, D-27, D-28, D-76
For every teacher on the owner's list, the tool:

- finds up to three different public-domain or openly licensed photographs that certainly show them;
- makes three versions of each: the original, the white version and the black-and-white version, the last two at 1,000 and 500 px;
- checks each portrait;
- keeps everything by teacher, with a full rights record, and offers it to the library as **delivery packages** that the workstation ships (OUT-15).

**SCOPE-02 · Independent of the library** *fixed* · B2, D-76
- Nothing in the tool depends on Library-AI running.
- The only links between them are outgoing from the workstation:
  - the packages, which the workstation's ship job copies to the library's intake bucket (OUT-15);
  - the tool's poll of the library's outbox for decisions and requests, with the library's portraits key (OUT-16).
- The library never reaches the workstation, and nothing on the workstation is reachable from the internet.

**SCOPE-03 · Nothing goes live from the tool** *fixed* · B2, D-38
- Every portrait waits for an admin's approval in the library.
- The tool never serves images to the library's readers.

**SCOPE-04 · Out of scope** *fixed* · B2, D-53, D-75, D-76, D-77
These are other projects' work, not this project's:

- **Library-AI's build:**
  - the library's side of the delivery (taking packages from the intake bucket, its own copies, the outbox endpoint);
  - the approval queue and the main-portrait choice;
  - the people screen, the credits page and the blank portrait;
  - the library's daily admin email;
  - choosing which teachers exist beyond the list, and editing the library's records.
- **The workstation's planning** (hand-off `../handoffs/workstation.md`):
  - the install script, the `portraits` account, its firewall rule and its systemd units (RUN-13);
  - the ship job that copies packages to the intake bucket (OUT-15; proposed: the existing `library-ship` account, Q-30);
  - the Portraits section of the nexus-ai app and its control helper (RUN-14);
  - the local model servers (`llama-server`, ComfyUI) and the downloads of their models (PIP-24, PIP-25);
  - snapshots, backups and the off-site copy (RUN-16).

---

## 2. Inputs

**IN-01 · Teacher list** *fixed* · B2, D-22, D-45, D-60
- The tool's teachers come from library-pipeline's `collection/authors.csv`, read-only (IN-12), and from the owner's own added teachers, kept by the tool (IN-14, D-86). They are stored in the tool's database.
- Each teacher has:
  - `teacher_id`;
  - `name` and `aliases`;
  - `born` and `died`;
  - `wikidata_qid` and `lcnaf_id`, from the authors list's optional columns of the same names (D-60), or found by the tool (IN-13);
  - `key_works` (from the authors list's column of that name), used only to tell apart people who share a name (SRC-06b);
  - `notes` (from the authors list's stream and tier).

*Verify:* F-02, F-31 fixtures.

**IN-02 · Bad rows are reported by name, the rest load** *fixed* · B2; details *proposed* · C
- An active row that can't make a teacher is reported with its row number and reason, and the other rows load. The reasons are:
  - a missing name;
  - a date form that can't be read (only `YYYY-YYYY`, `d. YYYY`, `b. YYYY` or blank are read, D-45);
  - impossible dates (death before birth, a lifespan over 120 years, a future year);
  - a malformed `wikidata_qid` (not `Q` followed by digits) or `lcnaf_id` (not like `n79021164`) in the optional columns (D-60).
- Refusals appear among the owner's waiting items in the status (RUN-14) and in the run report (OUT-06).

*Verify:* one fixture per reason; each is reported with its row, and the other rows load (F-02).

**IN-03 · A broken list stops the sync before anything is spent** *proposed* · C
- The sync stops, keeps the previous teachers unchanged and reports why, before any search or model call, when `authors.csv`:
  - isn't UTF-8;
  - has no header;
  - lacks the `name`, `status` or `dates` column;
  - has no active rows.

*Verify:* fixtures: the read stops before any other client is called (F-02); the previous teachers stay unchanged (F-31).

**IN-04 · Which teachers can be searched, and by which rules** *fixed* · B2, D-45, D-47

| The teacher has | Match rules that may be used |
|---|---|
| A Wikidata id (checked, SRC-06) | R1, R2, R3 |
| A LoC name id, or both years | R3 |
| Neither, after IN-13 | None: skipped and listed among the owner's waiting items (RUN-14), with what to add to `authors.csv` |

*Verify:* F-31, F-35 fixtures.

**IN-05 · Notes are never used for matching** *fixed* · B2
`notes` is for the owner only. No code path reads it for searching or matching.
*Verify:* a test proves that changing a teacher's notes doesn't change their candidates (F-11).

**IN-06 · Requests from the library** *fixed* · B2, D-44, D-53, D-76; format *proposed* · C
- Requests arrive as items of the library's outbox, fetched by the tool's poll (OUT-16), and are queued for the next run at once, ahead of the teachers (RUN-02). There are three kinds:
  - `try_again`: a new draft from the same original. The note guides a fresh enhanced copy, through the next enhance route (PIP-10, PIP-25) and the draft check. A note about the crop or the outline can't change one portrait under one recipe (STY-05), so such a request is refused with that reason, suggesting `another_original`.
    - **On a waiting portrait,** the new draft replaces it at once (OUT-07).
    - **On an approved portrait,** the new draft is offered with `replaces` set, and the approved one stays until the library approves the new one: the swap (PIP-17).
    - The note's kind (restoration, crop, outline or other) is judged by the local check model (PIP-24) with the prompt `note_kind.md` v2, stubbed in tests.
    - **A cut-out or silhouette fault counts as restoration,** because a fresh enhanced copy brings a new cut-out. Examples: an ear, hair or a shoulder cut off, or background left inside the line.
    - "Crop" means changing the zoom, centring or framing; "outline" means changing the line's style, thickness or colour.
  - `another_original`: the portrait becomes `turned_down` (reason `other`), its photograph is set aside, and the slot is filled from the next photograph.
  - `try_link`: try a pasted link on an adopted source (SRC-04).
- **Turned back at once, when the item is applied:**
  - a link that isn't on an adopted source, or not in a form SRC-04 accepts: refused, `bad_link`;
  - an unknown teacher or portrait, `try_again` or `another_original` without a portrait, or either on a portrait that is turned down or replaced: recorded as `conflict`, with a short note saying which.
- **The request's life cycle:**
  1. The poll stores the item with the library's id (IN-08), checks it as above, writes it as `queued` and queues a priority job.
  2. The run classifies the note and does the work. Meanwhile the request is `working`.
  3. It ends `done`, with `result_portrait_id` set to the **new** portrait it published. A remake always gets a new portrait id. The old portrait becomes `replaced` at once if it was waiting, or when the library approves the new one if it was approved. Its answer (OUT-15) names the new portrait.
  4. Or it ends `refused`, with `refused_reason`, one of:
     - `bad_link`;
     - `crop_note` or `outline_note`;
     - `licence_refused` or `licence_held`;
     - `precheck_failed` or `draft_failed`;
     - `no_candidates`;
     - `cap_reached`.

     A refusal, like a conflict, goes back to the library in the item's answer (OUT-15).

*Verify:* the note's kind with canned answers (F-57); scenario tests against the library stand-in (F-45, F-26).

**IN-07 · Decisions from the library** *fixed* · B2, D-38, D-44, D-76
- Decisions arrive as items of the library's outbox (OUT-16):
  - **approve:** the portrait becomes `approved`. Approving a portrait with `replaces` set is the swap: the old portrait becomes `replaced` (PIP-17, D-61).
  - **turn_down,** with a reason (`not_this_teacher`, `do_not_use`, `quality`, `other`): the portrait becomes `turned_down`, and its photograph is set aside (PIP-11, PIP-17).
  - **set_main:** an approved portrait becomes the teacher's main one, and the previous main is unset.
  - **correct:** the approximate date or the best-known flag is replaced, and never overwritten by a later run (PIP-18).
- A decision that can't apply in the portrait's state is recorded as `conflict`, changes nothing, and is reported to the library in the item's answer (OUT-15).
- **Main-portrait rules** (argon-13):
  - only an approved portrait may be `main`, and a teacher has at most one;
  - when a swap replaces the main portrait, `main` passes to the new portrait;
  - when the main portrait is turned down, `main` is cleared, and the teacher has none until the library sets one.

*Verify:* scenario tests against the library stand-in, including both main-portrait cases (F-45, F-26).

**IN-08 · Requests and decisions are applied once** *proposed* · C, D-76
- Every outbox item carries the library's own id. The tool stores it before applying the item.
- An item seen again with the same id changes nothing.
- The same id with different content is recorded as `conflict`, applied no further, and reported in the status (RUN-14).

*Verify:* repeat-poll tests (F-45).

**IN-09 · The owner's examples** *fixed* · B2, D-13
- `design/portraits/` holds the owner's three hand-made portraits (`targets/`, the style target) and their originals (`originals/`), for Charles Fillmore, Emilie Cady and Ernest Holmes.
- Their source is unknown, so they are test inputs and style targets only, and are **never published or packaged** (D-13).

**IN-10 · Settings** *fixed* · B2; layout *proposed* · C, D-78
- One committed settings module, `src/portraits/config.py`, holds everything except secrets:
  - the recipe (under `recipe.`, with the prototype's names), `RECIPE_VERSION` and `recipe_hash` (STY-05);
  - for each model step, its route (`models.steps.<step>.route`: `local` or `cloud`), endpoint and model id, and whether the cloud may be used at all (`models.cloud.enabled`, off by default) (PIP-24, PIP-25);
  - the cloud caps and the worker card's time budget (`worker_card.max_minutes_per_night`) (RUN-04, RUN-15);
  - the rules for who is due a search (RUN-02, RUN-08);
  - the sources and their pacing;
  - the paths of the install (RUN-13), with tests using temporary folders;
  - the library's API address (`library.api_base`, which `LIBRARY_API_URL` overrides; OUT-16);
  - the User-Agent's name and version. Its contact comes from `USER_AGENT_CONTACT` in the secrets file (O-10), with a placeholder in tests.
- An invalid setting stops any command at start, naming the setting.
- See [architecture.md](architecture.md).

*Verify:* unit tests (F-51).

**IN-11 · Secrets live outside the repo** *fixed* · B2, D-55, D-75; details *proposed* · C
- Secrets live in one file on the workstation, `/etc/portraits/env` (owner `root`, group `portraits`, mode 640), placed by the owner:
  - `GITHUB_TOKEN`, read-only for library-pipeline's contents (O-9);
  - `LIBRARY_PORTRAITS_KEY`, the library's portraits key for the outbox poll (O-11);
  - `OPENROUTER_API_KEY`, only if the cloud fallback is wanted (O-4; optional);
  - `USER_AGENT_CONTACT` (O-10; not a secret, but kept out of code).
  - `LIBRARY_API_URL` may also be set there (not a secret; it overrides `library.api_base`). Machine settings that aren't secret go in `/etc/portraits/local.toml`.
- They are never written to the repo, logs, reports, the status answers, manifests or answer files.

*Verify:* no fake secret appears in any output of the settings, the model client, the poll, the status or `doctor` (F-51, F-17, F-45, F-59, F-22); scans of every file and answer the Phase 1 gate and the end-to-end run produce find none (F-53, F-26).

**IN-12 · Teacher list from the pipeline's authors** *fixed* · D-22, D-32, D-45, D-60; details *proposed* · C
- The sync reads `authors.csv` from the private library-pipeline repo through the GitHub API, with a read-only token limited to that repo's contents. It never writes there.
- **Only `active` rows** are read: 182 on 2026-10-19, the pipeline's own rule.
- **Mapping:**
  - `name` → `name`;
  - `aliases` → `aliases`, split on `;` and used for matching;
  - `dates` → `born` and `died` (IN-02);
  - the optional `wikidata_qid` and `lcnaf_id` columns → the same fields, with `ids_from = list` (D-60);
  - `key_works` → `key_works`, split on `;`, with each title's bracketed year and edition note removed;
  - stream and tier → `notes`.
- **Stable ids:** a `teacher_id` is made once, as a slug of the name, and kept in the database.
  - A renamed author keeps their id. There's no id column in `authors.csv`, so rows are matched to existing teachers in this order, never by row position:
    1. the same `wikidata_qid` or `lcnaf_id`;
    2. the same normalised name;
    3. a name or alias of the row matching a name or alias of the teacher, with compatible years where both have them.
  - A clashing slug gets `-2` and is reported.
  - An author no longer active is marked `on_list = false`, never deleted, and their portraits are kept.
- The sync runs nightly (RUN-08) and by command.

*Verify:* a fixture `authors.csv` syncs to the expected teachers; a rename keeps the id; a second sync changes nothing (F-31).

**IN-13 · Finding missing dates and ids** *fixed* · D-45; method *proposed* · C
- For a teacher without a Wikidata id or dates, the tool looks in two independent places:
  - Wikidata (SRC-06b);
  - the LoC name authority (id.loc.gov), whose headings carry life dates.
- It accepts an id and dates **only when both agree** on the person and both years. It then also records the LoC name id (`lcnaf_id`). This works for teachers with no dates at all, the ~110 who need it most. The method is SRC-06b.
- Anything less is listed among the owner's waiting items (RUN-14) with its evidence, and written as a CSV of suggested additions for `authors.csv`, `/archive/portraits/System/suggested-authors.csv`. The owner makes them there; the tool never writes to library-pipeline.
- A teacher still without a Wikidata id, a LoC name id or both years is skipped and listed (IN-04).

*Verify:* fixtures where both agree (accepted), disagree (listed only) and only one has data (listed only) (F-35).

**IN-14 · The tool's own added teachers** *fixed* · D-86; details *proposed* · C
- **Beside `authors.csv`,** the tool keeps the owner's added teachers in its database (`added_teachers`), each with the same fields as an authors-list row: `name`, `aliases`, `dates`, the optional `wikidata_qid` and `lcnaf_id`, `key_works` and `notes`. Each entry also keeps when it was added, and whether it is `active` or `removed`.
- **Added from the app,** one at a time (`portraits teacher add`), or many at once by import (IN-15). An entry is checked as an authors-list row is (IN-02); a refused entry is answered with its reason and nothing is stored.
- **One set of teachers.** The sync (IN-12) reads both lists and makes one set, matching each entry to existing teachers by IN-12's order (ids, then the normalised name, then names and aliases with compatible years):
  - a new entry that matches an existing teacher is refused as a duplicate, naming that teacher;
  - when `authors.csv` later gains the same person, the two become one teacher, its `teacher_id` unchanged; `authors.csv`'s row wins for every field, and the added entry stays, marked as also on the authors list;
  - each teacher records which lists it is on (`lists`: `authors`, `added`, or both).
- **Searched like any teacher.** An added teacher's Wikidata id is checked (SRC-06a), missing ids and dates are looked for (IN-13), and IN-04's rules decide what may be searched. Adding a teacher runs these checks for that teacher at once (Wikidata and id.loc.gov, read only; no model call, no spend), and the answer says what may be searched or what to add.
- **Editing and removing:** `portraits teacher edit` changes an entry's fields (checked again, as at adding); `portraits teacher remove` marks it `removed`. A removed teacher who isn't on `authors.csv` is no longer searched, as an author no longer active (IN-12): nothing is deleted, and their portraits are kept.
- **Suggestions for an added teacher** (IN-13) are shown in the app as edits to the added entry, not as lines for `authors.csv`.
- The tool still never writes to library-pipeline (IN-12).

*Verify:* add, edit and remove change the set as above; a duplicate is refused by name; an added teacher later found in `authors.csv` becomes one teacher with the same id; a second sync changes nothing; a removed added teacher isn't queued and keeps their portraits (F-64).

**IN-15 · Importing a list of teachers** *fixed* · D-86; format *proposed* · C
- **`portraits teacher import <file.csv>`** adds many added teachers at once. The file uses `authors.csv`'s column names: `name` (required), `aliases`, `dates`, `wikidata_qid`, `lcnaf_id`, `key_works`, `notes`, and optionally `status` (`active` by default; other rows are skipped). Other columns are ignored. A template with the header and one example row ships with the tool.
- **`--dry-run`** answers what would happen, row by row, and changes nothing: new teachers, rows matching an existing teacher (named), and rows refused with their row number and reason (IN-02, IN-03's file checks).
- **Without `--dry-run`** it adds the new rows, refuses the rest by row, and answers the same lists. Importing the same file again adds nothing. The id checks of IN-14 run for the new teachers, at most `teachers.import_check_limit` (50) at once; the rest are checked by the next sync.
- **Limits:** at most 1 MB and 2,000 rows; UTF-8; a file over a limit, without a header or without `name` is refused whole, naming why.
- The app hands the tool the file through the workstation's helper, which places it where the `portraits` account can read it (`handoffs/workstation.md` §6).

*Verify:* a fixture file previews and imports as above; a re-import adds nothing; each refusal names its row; a file over a limit is refused whole (F-64).

---

## 3. Sources, rights and matching

**SRC-01 · Adopted sources only, enforced in code** *fixed* · B2, D-21, D-46; host list *proposed* · C, D-75, D-76, D-79
- Originals come only from the adopted sources:
  - Wikidata with Wikimedia Commons;
  - the Library of Congress (Prints & Photographs);
  - Wellcome Collection;
  - the LoC name authority, which identifies teachers and supplies no pictures.
- Smithsonian Open Access is added only if the coverage survey (SRC-14) shows gaps.
- **Not used:** NYPL (its API was retired on 1 August 2026), DPLA, the Internet Archive and book plates (D-24, D-46).
- The outbound client may contact only these hosts, listed in settings:
  - the adopted sources' hosts, including those that serve their files:
    - `www.wikidata.org`, `commons.wikimedia.org`, `upload.wikimedia.org` and `thumb.wikimedia.org` (Commons' preview links, Neon 2.2);
    - `www.loc.gov`, `loc.gov`, `tile.loc.gov` and `id.loc.gov`;
    - `api.wellcomecollection.org` and `iiif.wellcomecollection.org`;
  - `api.github.com`, for the teacher list only (IN-12);
  - the library's API host (from `library.api_base`), for the outbox poll only (OUT-16);
  - `openrouter.ai`, only while `models.cloud.enabled` is on and the key is set (PIP-24, PIP-25);
  - the local model servers on loopback (`127.0.0.1`, at the ports in settings): `llama-server` and ComfyUI.

  Any other host is refused before a request leaves the process. This also enforces SRC-10.
- The workstation's firewall rule for the `portraits` account allows the same list (RUN-13), so code and firewall agree. The intake bucket isn't on it: the tool never uploads (OUT-15).
- **Redirects** are followed by hand, and each target is checked against the same list (argon-11).

*Verify:* a request to any other host fails without network access, and `openrouter.ai` is refused while every route is local (F-06).

**SRC-02 · Allowed licences, in two tiers** *fixed* · B2; edge cases *proposed* · C
- **Tier 1:**
  - public domain (any Commons public-domain mark);
  - CC0;
  - the Library of Congress's "No known restrictions on publication";
  - Wellcome's public domain mark.
- **Tier 2:** CC BY (any version) and CC BY-SA 2.0 or later.
- **Held for the owner, never processed:** CC BY-SA 1.0. Its adaptations can't be relicensed under a later version (SRC-11), so it's stopped here, before any model step, and listed among the owner's waiting items (RUN-14).
- **Refused, always:**
  - NC and ND licences;
  - fair use or non-free;
  - unknown or missing rights;
  - GFDL alone;
  - custom "attribution" terms that aren't CC BY;
  - the LoC's "rights status not evaluated" or any restriction.
- A file under several licences is taken under the most open allowed one (GFDL with CC BY-SA becomes CC BY-SA).
- Anything the classifier can't map is refused and logged with the raw licence text.

*Verify:* a table test over real licence strings recorded from Commons, the LoC and Wellcome (F-07).

**SRC-03 · Certain matches only, in order** *fixed* · B2, D-24, D-47
A file counts as showing the teacher only by one of these rules, in this order:

1. **R1:** the image on the teacher's Wikidata item (P18).
2. **R2:** a Commons file whose structured data says it depicts the teacher's Wikidata item (P180).
3. **R3:** a picture record on the LoC or Wellcome that names the teacher with matching life dates (SRC-05), or carries the teacher's LoC name id.

These never count:
- membership of a Commons category;
- a filename or caption that only mentions the name;
- a name match without dates or id;
- any search-result ranking.

R4 (book plates) is *withdrawn* (D-24); see `sources.md`.

*Verify:* recorded-response fixtures for each rule, plus negatives: a category-only file, a name-only LoC record and a record with the wrong dates (F-09, F-10, F-34).

**SRC-04 · A pasted link is the owner's match** *fixed* · B2, D-47; limits *proposed* · C
- A link in a `try_link` request is accepted as the owner's own match (`matched_by: owner_link`).
- It must point to an adopted source, and its licence must pass SRC-02.
- **The link is read without fetching the web page.** These forms are accepted:
  - **Commons:** `commons.wikimedia.org/wiki/File:<title>` or an `upload.wikimedia.org/…/<title>` file link, giving `File:<title>`. A thumbnail link (`…/thumb/…/<title>/<width>px-<title>`) gives the title from the folder before its last part;
  - **LoC:** `(www.)loc.gov/item/<id>`, `(www.)loc.gov/pictures/item/<id>` or `(www.)loc.gov/resource/<id>`, giving the item `<id>`;
  - **Wellcome:** `(api.)wellcomecollection.org/(catalogue/v2/)works/<id>`, giving the work `<id>`.
- Anything else is refused (`bad_link`, IN-06).

*Verify:* fixtures (F-45).

**SRC-05 · The name-and-dates match, precisely** *proposed* · C, D-47
A LoC or Wellcome record matches when either of these holds:

- **its name heading carries a LoC name id equal to the teacher's** `lcnaf_id`; or
- **both of these hold:**
  - a name heading (for example `Fillmore, Charles, 1854-1948`), reordered to forename and surname and normalised (case, accents, punctuation), equals the teacher's name or an alias;
  - its dates equal the teacher's birth and death years.

A heading without dates or id never matches.
*Verify:* fixtures with an id match, a matching heading, a near miss and an undated heading (F-10, F-34).

**SRC-06 · Checking and finding Wikidata ids** *fixed* · D-45; checks *proposed* · C
- **(a) A given id is checked:** the item must be a human (Q5), and where the teacher has years, the item's must equal them. On a mismatch the teacher is skipped and listed ("the Wikidata id may be wrong").
- **(b) A missing id is found** (IN-13) like this, for teachers with or without years:
  1. **Wikidata:** humans whose label or alias equals the teacher's name or an alias, normalised, with both a birth and a death year. Their years must match any the teacher already has.
  2. **The LoC name authority:** a name record for the same name, with life dates.
  3. **The two must name the same person:**
     - the Wikidata person's LoC id (P244) is that name record;
     - their years agree in both places.
  4. **When several Wikidata people qualify** (names collide; there's a linguist called Charles J. Fillmore, for one), the teacher's key works from `authors.csv` must pick out exactly one. That one must have a notable work (P800), or be the author (P50) of a work, whose title matches a key work. Otherwise nothing is accepted.
     - Works by P50 are found with Wikidata's own search on `www.wikidata.org` (`haswbstatement:P50=<Q-id>`), never the query service, whose host isn't allowed (SRC-01).

  An accepted id is recorded as `resolved_by_tool` and offered for `authors.csv`.
- **(c) Otherwise** the teacher is skipped and listed (IN-04).

*Verify:* fixtures for a good id, wrong years, a non-human id, an undated teacher resolved by the P244 link, two same-name people resolved by key works, two not resolvable, and none (F-08, F-35).

**SRC-07 · The best copy of a photograph** *fixed* · B2, D-40; method *proposed* · C
- Among the copies of one photograph (PIP-15), the order is:
  1. licence tier;
  2. then pixel count, largest first;
  3. then the pre-check's damage rating, once known.
- The best copy is pre-checked first. If it fails for damage, the next copy is tried (PIP-21).
- Exact duplicates (the same SHA-256, or the same file reached by two rules) are merged, keeping the strongest rule.
- Set-aside photographs are excluded (PIP-12).
- Which photographs fill the slots is PIP-16.

*Verify:* unit tests (F-11).

**SRC-08 · The original's record** *fixed* · B2, D-14
Every original considered keeps, enough to credit it properly:

- `source` (`commons`, `loc` or `wellcome`), `source_id` (the source's own id), the item link and the file link;
- title, creator and date as given;
- the licence as given, its link and its tier (1 or 2);
- the credit line (SRC-11);
- `matched_by` (`wikidata_p18`, `commons_p180`, `name_dates`, `lcnaf_id` or `owner_link`), `matched_to` and the match evidence;
- the medium (from the pre-check, D-47);
- size in bytes, pixel dimensions and SHA-256.

These are the field names of the `source` record in the portrait's `record.json` and in its package's manifest (OUT-02, OUT-15).

The creator may be recorded as unknown when the source says so. The source, item link, licence and credit line are **never blank**; a candidate without them is refused.
*Verify:* every record in the end-to-end run is complete, and a candidate without a credit line is refused (F-32, F-26).

**SRC-09 · Polite access** *fixed* · D-46 (User-Agent, limits); details *proposed* · C
- Every request carries a User-Agent with the app's name, version and a contact address from the secrets file (O-10). It's an address set up for the app, never a personal one in the repo. Wikimedia's 2026 limits give unidentified clients far less.
- Each source is paced to its published limit:
  - the LoC JSON API: 20 requests a minute (a 1-hour block above that), and 150 a minute for images and media;
  - Wikimedia and Wellcome: one request at a time.
- Retries back off on 429 and 5xx. An HTML CAPTCHA page counts as a 429.
- Responses are cached, so a resumed run doesn't fetch twice. Tests replay recorded responses.

*Verify:*
- the client's headers;
- pacing: calls to the LoC are spaced evenly, one every 3 seconds, so 30 calls take at least 87 seconds on a fake clock;
- retries: a 429 and a CAPTCHA page both back off (F-06).

**SRC-10 · Never the library's own scans or the reference shelf** *fixed* · B2
The tool has no setting, path or code that reads Library-AI's scans, library-pipeline's library on the workstation (`/archive/library/`) or the owner's reference shelf. SRC-01 enforces this for the network; the `portraits` account has no read access to `/archive/library/` (RUN-13).
*Verify:* SRC-01's test (F-06). The `portraits` account's lack of read access to `/archive/library/` is set by the install (RUN-13, hand-off `../handoffs/workstation.md`).

**SRC-11 · Licences and credits of every file** *fixed* · D-48
Every file of a portrait (OUT-11) records its own `licence`, `licence_url` and `credit`.

| Original's licence | `original`, `original-view` | Adaptations: `white-*`, `bw-*`, `enhanced`, `mask` |
|---|---|---|
| Public domain, CC0, "no known restrictions" | As the source gives it | **CC0 1.0** (D-48) |
| CC BY (any version) | As the source gives it | **CC BY 4.0**, crediting the original's author and licence |
| CC BY-SA 2.0 or later | As the source gives it | **CC BY-SA 4.0** (ShareAlike; a permitted later version) |
| CC BY-SA 1.0 | As the source gives it | Held for the owner, never published automatically |

**Credit lines:**
- **Original:** "<title or the teacher's name>, <date>. <Creator, or Photographer unknown>. <Holder and collection>. <Licence>."
  - Example: "Charles Fillmore, c. 1895. Photographer unknown. Library of Congress, Prints & Photographs Division. No known restrictions on publication."
- **Adaptations:** "Portrait by New Thought Nexus, adapted from: <original credit>" (D-48). The enhanced copy and the mask read "AI-assisted restoration by …" and "Cut-out mask by …".
- **CC BY and CC BY-SA:** the line also carries the original's title, author, source link and licence link, as the licences require.

*Verify:*
- fixtures for each row;
- a CC BY-SA 1.0 original is held at the licence step, before any model step (F-07), so none reaches publishing;
- every file of every fixture portrait has a licence, a link (null only where the source gives none) and a credit (F-24).

**SRC-12 · The rights log** *proposed* · C, D-21
- Every original considered, **including the refused ones**, gets one permanent row in the database. The row holds:
  - SRC-08's fields;
  - the rights evidence quoted raw;
  - the verdict (tier 1, tier 2, `held` or refused) and its reason;
  - the outcome: used, a copy of another, failed the pre-check, or set aside.
- The raw source record (JSON) is kept. Nothing is researched twice.
- After each run the log is written as a CSV, `/archive/portraits/System/rights-log.csv`, and the held originals are among the owner's waiting items (SRC-02, RUN-14).

*Verify:* the end-to-end run leaves one row per original considered, refusals included, and a second run adds no duplicates (F-32, F-26).

**SRC-13 · Finding plates in books** *withdrawn* (D-24). The method is kept in `sources.md`, in case plates are ever needed.

**SRC-14 · Coverage survey** *proposed* · C, D-46
- A survey run searches every active teacher on every adopted source, and reports what each would find:
  - candidates by match rule;
  - licence tier;
  - size.
- It downloads no files, makes no model calls and creates no portraits.
- Its report shows each source's coverage and the teachers with nothing. That decides whether Smithsonian is worth its key (D-46), and it supplies the trial set (TRI-02) and real same-photograph pairs (PIP-20).
- The same code serves as `run --dry-run`.

*Verify:* offline, the report's counts match recorded fixtures (F-38); *live*, on the workstation, it completes for all active teachers within the sources' limits (F-52).

---

## 4. The style

**STY-01 · Halftone** *fixed* · B2
- A one-colour halftone: round white dots on a 45° grid, about 110 across the square (measured on the owner's portraits: Fillmore 109, Holmes 111).
- Dot size follows tone. Dark tones are left transparent, so the page shows through as the shadows.
- **Contrast is lifted a little,** so the face reads in dots:
  - levels come from the face's own tones;
  - then a gamma;
  - then a light unsharp mask.

  The numbers are in the recipe (`prototype/recipe.py`, moved into `src/portraits/imaging/`).

*Verify:* on a synthetic gradient, frequency analysis finds the dot pitch and the 45° angle, and dots grow with brightness (F-14).

**STY-02 · Outline** *fixed* · B2; bottom edge *proposed* · C
- One thin, smooth white line just outside the head and shoulders, following the hair's overall shape rather than single strands.
- Where the shoulders run off the bottom, the line runs off with them.
- 6 px wide, 2 px outside a smoothed silhouette, at 1,000 px. The dots are clipped to the same silhouette. The head is smoothed gently, the shoulders harder.

*Verify:* on fixtures, the line is one connected piece, within its width, a set distance outside the figure (F-15).

**STY-03 · Crop** *fixed* · B2; measured values *proposed* · C
- A square, head and shoulders, with the head near the top.
- The face fills most of the width, the shoulders run off the bottom, and there's no background.
- Measured on the owner's three portraits with YuNet's landmarks (recipe 0.5.0): eye-to-mouth distance 0.221 of the side, eye line at 0.449 of the height, face centred. (Recipe 0.4.0 had 0.237 and 0.443, measured with a different detector, SCRFD, which places the mouth corners differently. The owner's framing is the same; only the landmarks it's measured from changed.)

*Verify:* on fixtures, the eye line, the eye-to-mouth distance and the centre fall within the settings' ranges (F-12).

**STY-04 · The likeness stays the photo's own** *fixed* · B2, D-18, D-49
- The dots and the outline are always made by code.
- The dots come from the original's tones, blended with an aligned, enhanced copy (PIP-13, made by PIP-25's routes) that contributes at most `enhance_blend` (0.5) of the tones.
- No image model draws the dots or the line. No model-made image reaches the portrait except through that aligned, checked and recorded blend.
- The likeness is always checked against the original (PIP-09).

*Verify:* by construction: the halftone's only input is the cropped, blended tone image. A test checks the blend share (F-30).

**STY-05 · One recipe for every teacher** *fixed* · B2
- One set of settings applies to every teacher.
- Each portrait records `recipe_version` and `recipe_hash`, a hash of the recipe settings.
- Changing any recipe setting requires a new `RECIPE_VERSION`.

*Verify:* a test fails if the recipe's hash changes without a version change (F-51).

**STY-06 · The white version (master)** *fixed* · B2; exact test *proposed* · C
`white-1000.png` is a 1,000 × 1,000 PNG with an alpha channel:
- every pixel with any opacity is pure white, and the shape is carried by alpha alone;
- the corners and everything outside the figure and line are fully transparent.

*Verify:* a checker run on every master in every test and before publishing (F-15).

**STY-07 · The target** *fixed* · B2, D-16, D-49, D-78
- The owner's three hand-made portraits are the target.
- The starting recipe is the Python prototype's recipe (`prototype/recipe.py`, `prototype/out/`). The owner accepted 0.4.0 as close enough to build on (D-49), and the trial may tune it.
- **Recipe 0.5.0** (2026-10-20) keeps 0.4.0's look and changes two things (`prototype/README.md`):
  - the crop's constants are measured with YuNet, the detector the tool uses (STY-03);
  - the drift check (PIP-13) is measured inside the inner face, so a box edge on the hair can't count as drift.
- The prototype's code is **moved** into the package (`src/portraits/imaging/`) and tidied, not ported (D-78). `prototype/parity/` and `prototype/out/` stay as the references.

*Verify:* the package reproduces `prototype/out/` from `prototype/fixtures/`, and each operation its `prototype/parity/` reference, within the tolerances in [architecture.md](architecture.md) (F-39, F-16).

**STY-08 · The black-and-white version** *fixed* · D-26, D-39; exact test *proposed* · C
Made by code from the master's own layers, with nothing new to tune:
- inside the figure: white where the master has dots, black everywhere else;
- the master's gap and line are drawn **black** (option C), so the figure sits on an 8 px black margin;
- transparent outside the line's outer edge, so its footprint is exactly the master's;
- 1,000 × 1,000, 8-bit RGBA PNG, the same crop as the master.

*Verify (`check_bw`, from `prototype/recipe.py`, now in `imaging/checks.py`):*
- every visible pixel is grey (R = G = B);
- the top corners are transparent;
- it is opaque everywhere the master shows (F-41).

**STY-09 · Small copies** *fixed* · D-39; method *proposed* · C
- The master and the black-and-white version also come at 500 × 500 px.
- They are scaled down from the 1,000 px files by area averaging with premultiplied alpha.

*Verify:* STY-06's checker and `check_bw` pass at 500 px (F-41).

**STY-10 · The cut-out photo** *fixed* · D-85; method *proposed* · C
- **The photograph itself in the halftones' frame:** the same square crop as the master (STY-03), cut out along the figure, the person on transparency, with no dots and no outline. A 1,000 × 1,000 8-bit RGBA PNG, and a 500 px copy made by STY-09's method.
- **Its pixels:** the enhanced copy (PIP-13), sampled into the frame through the alignment the blend uses, when the blend used it (`enhanced_used`); otherwise the original in the frame. Colour is kept as the source has it. When the original carries a printed screen (PIP-05 found one) and the copy isn't used, the descreened grey is used instead, so the screen doesn't show.
- **Its alpha:** the master's anti-aliased figure (`layers["figure"]`), so it fills exactly the inside of the halftones' line.
- **Made by code** in `render_portrait`, with no model call and no new recipe setting (STY-05). If the builder finds a setting is needed, that is a ruling, with a new `RECIPE_VERSION`.
- It isn't judged by the draft check, which judges the white master (PIP-09).

*Verify (`check_cutout`):* fully transparent wherever the master's figure is zero, the corners included; opaque inside the face box; the master's size and crop; the 500 px copy passes the same (F-63).

---

## 5. The pipeline, per teacher

**PIP-01 · Choose** *fixed* · B2, D-40
For each open slot (PIP-14), take the next photograph by PIP-16 that hasn't been set aside, and its best copy by SRC-07, in the step order of PIP-21.
*Verify:* F-23 scenarios.

**PIP-02 · Pre-check the original before spending more** *fixed* · B2, D-52; output and model *proposed* · C, D-79
- A vision model confirms:
  - exactly one person;
  - the face fully in view;
  - a face box at least `min_face_px` (90) source pixels wide (the owner's originals: 108–183);
  - no heavy damage.
- It returns a structured verdict with the reasons:
  - an approximate face box;
  - the medium;
  - an age estimate (PIP-18);
  - a damage rating;
  - any caption, as written, with the person it names. A caption naming someone else fails.
- **Code answers first where it can** (PIP-24): whether a printed dot pattern is present comes from the frequency check (PIP-05), not the model.
- A failing original is set aside with its reason, and nothing more is spent on it.
- **The face box comes back as fractions** (0..1) of the width and height. Code turns it into pixels and checks `min_face_px` itself, since the model doesn't know the picture's size.
- **Model:** the local check model (PIP-24); prompt `precheck.md` v2, with its answer schema forced. It is sent the copy's preview, as a PNG (PIP-21, PIP-22).
- **Medium:** any medium that passes is used (D-47). A setting (`allowed_media`) can turn engravings off after the trial.

*Verify:* stubbed responses drive the pass and fail paths (F-18). The live behaviour is judged in the side-by-side test (AC-07) and the trial.

**PIP-03 · Cut-out** *fixed* · B2, D-19; method *proposed* · C, D-79
- The cut-out is made by **BiRefNet** matting (PIP-25), run by code: no generative call.
- It runs on the enhanced copy of the route in use (PIP-25). When no enhanced copy can be used (it fails alignment or drift, PIP-13), it runs on the descreened working region itself (PIP-23).
- The matte is turned into the mask by a fixed threshold in settings. The mask is mapped back onto the original's own size and position, through the alignment and, for a working region (PIP-23), the region's offset and scale. It is kept as `mask.png` (OUT-11).
- The mask is cached by the step cache (RUN-03), so a resumed or later run on the same copy doesn't compute it again. A remake through another route (PIP-10) brings a new copy and a new mask.
- **If the mask fails PIP-19's limits,** the draft fails for its cut-out. PIP-10's one remake applies (the next route); a second failure sets the original aside.
- The keyed green cut-out of the cloud design (`cutout_keyed.md`) is withdrawn (D-79).

*Verify:* a stub test proves a second try on the same copy makes no new matting call; a mask outside PIP-19's limits fails the draft (F-19, F-23, F-56).

**PIP-04 · Crop, by code** *fixed* · B2; method *proposed* · C
- A similarity transform from five face landmarks (eyes, nose, mouth corners).
- The scale comes from the eye-to-mouth distance, which holds steady when the head turns. The eye line sits at a set height, with the face centred.
- The landmarks come from YuNet, a local face detector with a permissive licence (MIT), run through OpenCV's `cv2.FaceDetectorYN` and committed in `models/`.
  - YuNet finds faces of about 10 to 300 px, so an original over 640 px on its long side is searched on a copy reduced to 640 px, and the results are scaled back.
  - YuNet reports boxes as x, y, width and height; code turns them into corners (x0, y0, x1, y1), the form the recipe uses.
- **If no face is found,** as can happen with engravings, five landmarks are estimated from the pre-check's face box. With width w, height h and centre cx, the proportions are where YuNet's landmarks sit inside its own box on the owner's three originals (`landmarks_from_box`, from `prototype/recipe.py`):
  - eyes at (cx ± 0.22 w, y0 + 0.39 h);
  - nose at (cx, y0 + 0.58 h);
  - mouth corners at (cx ± 0.19 w, y0 + 0.74 h).

  The crop then runs unchanged. On the three originals, a crop made this way from YuNet's box puts the eye line within 0.03 of the side of the real crop's, at a scale within 10%.

*Verify:* synthetic and fixture images (F-12).

**PIP-05 · Descreen and edge-preserving blur, by code** *fixed* · B2, D-17, D-23; method *proposed* · C
- It runs on the original, before cropping, since a print screen's spacing is in the original's pixels. It works on the working region of PIP-23.
- **A printed dot pattern is detected by frequency analysis.** It counts when compact peaks stand well above their surroundings in at least two directions. Its peaks and their first harmonics are notch-filtered.
- **Every original gets an edge-preserving (bilateral) blur,** stronger when a screen was found. Its size is set in dot cells, so it suits any original size.
- What was found and applied is recorded.

*Verify:* the owner's Fillmore and Cady originals are detected as screened and Holmes isn't; a synthetic screen's peaks drop by a set factor (F-13).

**PIP-06 · Halftone, by code** *fixed* · B2
The halftone is made straight onto transparency, to STY-01.
*Verify:* STY-01 and STY-06 checks (F-14, F-15).

**PIP-07 · Outline, by code** *fixed* · D-49
- Code smooths the cut-out mask (gently for the head, harder for the shoulders), widens it by the gap and strokes the line at the set width.
- It is deterministic and free.
- B2's image-model outline is *withdrawn* (D-49).

*Verify:* fixtures (F-15).

**PIP-08 · Composite** *fixed* · B2
Code lays the line over the dots and writes the master (STY-06).
*Verify:* F-15.

**PIP-09 · Check the draft** *fixed* · B2, D-51, D-52; output and model *proposed* · C, D-79
- A vision model checks each draft once, on `white-1000`. The other versions are checked by code (STY-08, STY-09).
- **Model:** the local check model (PIP-24), prompt `draftcheck.md`, with its answer schema forced. A model never grades a copy its own family made: a draft whose enhanced copy came from the Qwen edit fallback (PIP-25) is checked by the alternate check model (`models.steps.draft_check.alternate`, Gemma 4 31B), and settings check at start that a cloud check model's family differs from the cloud image model's.
- **The criteria are:**
  - the outline hugs the figure;
  - the cut-out is clean;
  - no moiré;
  - the face reads and matches the **original**;
  - the crop matches the examples.
- **What it sees, in this order** (as `draftcheck.md` says):
  1. the original's viewing copy (PIP-22);
  2. the draft on the dark page colour;
  3. the three examples, on the same colour.

  The colour is `check_page_rgb` (28, 30, 38) in settings.
- **What it returns:** per criterion, pass or fail with a 1–5 score and short notes. A draft passes only when every criterion passes.
- The notes go into the portrait's record.
- A "compare with target" mode scores a draft against a hand-made portrait (TRI-08).

*Verify:* stubbed responses, including the switch to the alternate check model for an edit-fallback copy (F-21); the family rule at start-up and at call time (F-51, F-17).

**PIP-10 · Remaking a failed draft** *fixed* · B2, D-51; route order *proposed* · C, D-79
- A failed draft is remade **once, with a fresh enhanced copy from the next enhance route** (PIP-25), which brings a new cut-out too. That is the only step that can come out differently.
  - The local chain is deterministic: run again, it gives the same copy. So a remake never reruns the route that made the failed draft; it takes the next one in order: the edit fallback, then the cloud image model if it's switched on.
  - When no route is left, the original is set aside.
- A remake never re-asks the checker about the same draft.
- A failure a new copy can't change sets the original aside at once: the crop, or a cut-out limit (PIP-19) when there was no usable enhanced copy.

*Verify:* failure-policy scenarios: a failed chain draft is remade through the edit fallback; with no route left, the original is set aside (F-23).

**PIP-11 · Failure policy** *fixed* · B2, D-40, D-51; counting *proposed* · C
- Two failed drafts set an original aside.
- **Per teacher, per run:**
  - at most **6** originals reach drafting (two tries for each of three slots);
  - at most **12** are pre-checked. Pre-check failures don't count toward the 6.
- Slots still empty stay empty until a later run.
- A turn-down from the library (IN-07) sets aside every copy of that photograph. A clearly better copy may come back once (PIP-17).
- On a later run, only new candidates are tried. The monthly search (RUN-08) is what finds them.

*Verify:* scenarios (F-23).

**PIP-12 · Set-asides are remembered** *proposed* · C
- Every set-aside (photograph, copy, reason, date, run) persists in the database.
- A set-aside photograph is never tried again, except:
  - as a clearly better copy (PIP-17);
  - or through a library `try_link`.
- Set-asides are listed in each teacher's status (RUN-14) and the run report.

*Verify:* a two-run scenario (F-23).

**PIP-13 · Blend in an enhanced copy** *fixed* · D-18, D-19, D-56; details *proposed* · C, D-79
- **The copy.** After descreening, an enhanced copy of the original is made by the enhance route in use (PIP-25): the local chain first, then the edit fallback, then, only if switched on, the cloud image model.
- **Alignment.** Code aligns every copy to the original first (ECC on a similarity or affine transform), because image models shift and rescale what they redraw. The local chain's copy is geometrically close by construction, but it is aligned and checked the same way.
  - Below `enhance_min_align` (0.90) the copy isn't used, and the original is used alone.
- **Local drift check.** After aligning, dense optical flow measures how far details inside the face still sit apart. It's measured inside the face box shrunk by `drift_box_inset` (0.15) on each side, so the box's edge on hair or background can't count as drift (recipe 0.5.0).
  - Above `enhance_max_drift_cells` (0.7 of a dot cell, 95th percentile) the copy isn't used.
  - Prototype (0.5.0): good copies 0.14–0.31; copies with features moved by about 1.2 cells 0.95–1.08.
- **Blend.** The copy gets the same edge-preserving blur as the original, then is blended at `enhance_blend` (0.5) **in the portrait's own frame**, so its extra resolution survives.
- **Records.** The copy is kept (`enhanced.png`) even when not used, with:
  - the route and the model or models;
  - the prompt version, for a generative route;
  - the alignment and drift scores;
  - whether it was used, and why not.
- **Cost:** one copy per original per route. A remake is the only second copy (PIP-10). The local routes cost worker-card time (RUN-15); only the cloud route costs money (RUN-04).

*Verify:* synthetic copies (larger, sharpened, rescaled, shifted) align (correlation ≥ 0.99 in the prototype) and blend without double edges; a moved-feature copy is refused (F-30).

**PIP-14 · Up to three portraits per teacher** *fixed* · D-25, D-40; setting *proposed* · C
- A teacher has at most `max_portraits_per_teacher` (3) portraits that are being made, waiting or approved.
- Turned-down and replaced portraits don't count; their slot is filled from the next photograph.
- **`replaces` is set only on an offer in place of an approved portrait** (PIP-17, D-61, IN-06). Such an offer doesn't take a slot of its own: it's an offer for that portrait's slot. If the library approves it, the approved one becomes `replaced`, so the count stays at most 3. An approved portrait has at most one open offer.
- A draft that supersedes a **waiting** portrait replaces it at once (OUT-07) and carries no `replaces`.

*Verify:* scenario: 5 different photographs give 3 portraits; a turn-down frees a slot for the 4th (F-23).

**PIP-15 · Different photographs, not copies** *fixed* · D-40, D-50
- Each portrait is a **different photograph**: another sitting, age or pose.
- Scans, crops, retouches and prints of one photograph are **copies**. They are grouped by PIP-20, and only the best copy is used (SRC-07).
- The other copies stay in the rights log as copies, so a better copy is recognised later.

*Verify:* fixtures: copies group together; two sittings don't (F-11, F-42).

**PIP-16 · Choosing which three** *fixed* · D-40; spread *proposed* · C
When more different photographs pass than there are free slots:
1. The teacher's **best-known image** comes first: Wikidata's main image (P18), or a copy of it. Without one, the best-quality photograph comes first.
2. Then the best quality, **spread across the teacher's life**, by approximate date (PIP-18).

**The rule, step by step** (argon-13):
- Quality order is licence tier, then damage rating, then pixel count.
- Each further slot takes the best-quality dated photograph at least `min_spread_years` (10) from every photograph already chosen.
- If none is that far, it takes the dated one whose nearest chosen year is furthest away (ties go to quality).
- With no dated photographs left, it takes the best undated one.

*Verify:* unit test: P18 is kept; of two similar photographs from the same years and one from another decade, the other decade's wins (F-23).

**PIP-17 · Later runs: better copies and turn-downs** *fixed* · D-40, D-59, D-61; details *proposed* · C
- **A clearly better copy of an approved portrait** is offered as a new waiting portrait with `replaces` set. The approved one stays until the library approves the new one, which is the swap. Finding one needs the teacher to be searched again even when their slots are full, which they are, monthly (RUN-08, D-59).
- *Proposed:* a clearly better copy of a portrait still waiting replaces it (OUT-07).
- **When all slots are full,** a different photograph that ranks above one of them can be offered in its place (D-61). Examples: the best-known image, or a much better photograph from an uncovered part of life. Precisely:
  1. Code re-runs PIP-16's choice over the teacher's three photographs and the new one.
  2. If the new one is chosen, and the one left out is **approved and not the main portrait**, the new one is drafted and offered with `replaces` set to the one left out.
  3. Otherwise nothing is offered. In particular, nothing displaces a waiting portrait (the library hasn't decided on it yet) or the main portrait.
  4. A teacher has at most one such offer open at a time, and an offer the library turns down isn't made again.

  The library decides; if it approves, the displaced portrait becomes `replaced`.
- **A turned-down photograph** may come back only as a clearly better copy, offered once. It never comes back when the reason was `not_this_teacher` or `do_not_use`.
- *Proposed:* **clearly better** means either:
  - a face at least 1.5× larger in pixels, with no lower licence tier;
  - or the same size, rated clearly less damaged by the pre-check.

*Verify:* scenarios:
- a better copy of an approved portrait gives a marked draft and leaves the approved one untouched;
- turned down for `quality`, a 2× copy is offered once;
- turned down as `not_this_teacher`, it never returns (F-48).

**PIP-18 · Approximate date, and the library's corrections** *fixed* · D-41; method *proposed* · C
- There is no category scheme. Each portrait records an approximate date, used by PIP-16:
  - the source's date (exact or circa);
  - otherwise the pre-check's age estimate plus the birth year, marked as estimated;
  - otherwise unknown, which ranks after dated photographs.
- **The library can correct** the date and the best-known flag (IN-07). A correction is never overwritten.

*Verify:* a source date beats an estimate and an estimate uses the birth year (F-23); a correction survives a re-run (F-48).

**PIP-19 · Cut-out sanity limits** *proposed* · C, D-49
Before the draft check, code refuses a draft whose figure (inside the outline, at 1,000 px) breaks any of these:
- it fills 35–80% of the square (the examples: 53–64%);
- the largest connected piece holds at least 98% of it. This is measured on the raw cut-out in the frame, **before** smoothing: smoothing keeps only the largest piece, so a fragment would otherwise never be seen (argon-4). The other three limits are measured on the smoothed figure;
- the face box lies inside it;
- it meets the bottom edge across at least 40% of the width (the examples: 68–96%).

A refusal counts as a failed draft and names the limit.
*Verify:* the three example masters pass; a floating fragment, a figure cut off above the shoulders and a full square are refused, each naming its limit (F-15).

**PIP-20 · Same photograph or a different one** *fixed* · D-50; method and thresholds *proposed* · C
Each new candidate is compared with the teacher's other candidates and with all their portraits, turned-down ones included.

1. **Fingerprint:** a 64-bit difference hash of the whole picture, with at most 2 bits different, or the same SHA-256. It catches only exact, re-encoded or resized duplicates. A loose face hash could merge two different frontal sittings, since the crop aligns every face the same way (argon-17).
2. **Feature matching:**
   - SIFT points at about 600 px (`cv2.SIFT_create`, in OpenCV's main package);
   - a 0.75 ratio test;
   - RANSAC on a similarity transform (4 px), also tried mirrored.
   - `same_min_inliers` (40) or more means the same photograph; `diff_max_inliers` (20) or fewer means different.
3. **In between, the vision model decides** (the local check model, PIP-24; prompt `same_photo.md`).
4. **If it is unsure, they are the same photograph** (D-50).

Each picture's feature points are computed once and kept. A new candidate is compared with one representative of each existing photograph group, not with every copy.

The prototype (`prototype/same_photo.py`, moved to `imaging/same_photo.py`) scored doctored copies 56–330 and different photographs 19 or less. The thresholds are checked on the survey's real pairs, two sittings of one teacher included, before the build relies on them (TRI-02, TRI-06).

*Verify:*
- copies (crop, rescale, rotation, JPEG, blur, reprint screen, mirror, noise) are the same;
- different photographs are different;
- a pair in between goes to the model stub;
- "unsure" gives "same" (F-42, F-43).

**PIP-21 · The order of steps for one teacher** *proposed* · C (argon-1)
Each step uses only what earlier steps produced:

1. **Gather** candidates from every adopted source, by R1–R3 (SRC-03).
   - Classify their licences (SRC-02) and log refusals.
   - Merge exact duplicates (same source and id, or same file link).
2. **Fetch previews:** a reduced image, at most `preview_px` (1,600) on the long side, from each source's own sized-image service, for at most `max_candidates_per_teacher` (24) candidates, ordered by rule and size.
   - Commons: the largest of Wikimedia's standard thumbnail widths not over 1,600 px. LoC and Wellcome: IIIF, `full/!1600,1600/0/default.jpg`. A file already under 1,600 px is fetched whole.
   - Record each preview's SHA-256, and the original's full width and height from the source's metadata (Commons `imageinfo`; IIIF `info.json` at the LoC and Wellcome).
   - Full originals aren't downloaded yet. Previews live only in memory or in the work folder (`/scratch/portraits-work`), never on the archive drive.
3. **Group copies into photographs** (PIP-20), on the previews, and order each photograph's copies (SRC-07).
4. **Pre-check** the best copy of each photograph not set aside (PIP-02), on its preview, within the per-run cap of 12 (PIP-11). This gives the damage rating, medium, face box and age estimate.
   - The face box is turned into the original's pixels with the width and height from step 2. If a source gave no size, `min_face_px` is checked again on the downloaded original in step 6, before the enhance step.
5. **Choose** which photographs fill the open slots (PIP-16), from those that passed.
6. **Download the full original** of each chosen copy, check its SHA-256, and make the portrait (PIP-03..PIP-13, up to 6 drafts per run).

*Verify:* a scenario where a candidate's pre-check fails picks the next photograph; no full original is downloaded for a photograph that isn't chosen; previews are never written to the archive store (F-11, F-23).

**PIP-22 · What the models are sent** *proposed* · C (argon-2)
- Models never get the original file: Library of Congress masters can be 40 MB TIFFs, which vision models refuse.
- **The pre-check** gets the copy's preview (PIP-21), and **the draft check** the viewing copy (OUT-05), each as an 8-bit sRGB PNG at most 1,600 px.
- **The generative enhance routes** (the edit fallback and the cloud image model, PIP-25) get the descreened working region (PIP-23; the whole descreened original when it's 2,000 px or less), as an 8-bit sRGB PNG at most 1,600 px on the long side. The local chain's steps (Real-ESRGAN, BiRefNet) take the working region in memory.
- **The same-photograph check** gets the two previews, reduced to 800 px.
- Every image sent to a model server is under 5 MB. A larger one is re-encoded smaller before sending.

*Verify:* `model_image` makes an 8-bit sRGB PNG within the limits from a TIFF or CMYK JPEG (F-39); the client refuses anything else before sending (F-17); request-shape tests for each model step: PNG only, size limits, never `image/tiff` (F-18, F-19, F-21, F-43).

**PIP-23 · Working resolution** *proposed* · C (argon-7)
- **An original up to `max_working_px` (2,000 px) on its long side** is processed whole, as the prototype does.
- **A larger one** is processed as a **working region:** the crop's square plus a margin of 25% on each side, cut from the original at full resolution and reduced by area averaging to at most 2,000 px on its long side. Every size the steps use (dot cells, blur radii, landmarks) is in the region's own pixels.
- A 13-megapixel LoC scan is therefore never processed whole, while the crop square keeps more pixels than the 1,000 px frame needs.
- The original itself is kept untouched on the archive drive (OUT-11, OUT-12).
- The halftone's threshold map depends only on the recipe, so it is computed once per recipe and reused.

*Verify:* a 4,000 × 5,000 synthetic original finishes within a time and memory limit set in the card; the owner's examples, already small, are unaffected (F-12, F-13, F-14, F-16).

**PIP-24 · Local models for the checks, code first** *fixed* · D-79; details *proposed* · C
- **The four model checks** are the pre-check (PIP-02), the same-photograph tie-break (PIP-20), the draft check (PIP-09) and the note kind (IN-06).
- **Code decides first where it can:** a printed screen by the frequency check (PIP-05), the same photograph by fingerprint and feature matching (PIP-20), faces and landmarks by YuNet (PIP-04). A model is asked only what code can't answer.
- **Model:** **Qwen3.8-27B** with its vision file, served by llama.cpp's `llama-server` (ROCm build) on the worker card (RUN-15), as an OpenAI-style endpoint on loopback (`http://127.0.0.1:<port>/v1`, from settings). The server is the workstation's shared `vision-model.service` (proposed; also library-pipeline's vision model); the tool only calls it.
- **Alternate:** **Gemma 4 31B**, served the same way (`models.steps.draft_check.alternate`), checks drafts whose copy came from the Qwen edit fallback (PIP-09). If Qwen3.8-27B's vision proves unworkable at the install, Gemma 4 31B takes its place by a settings change.
- **When the local server doesn't answer,** the step stops with "model unavailable" after the settings' retries: the teacher's job waits for the next run, nothing is set aside for it, and it never switches to the cloud by itself.
- **Every request forces a JSON schema** (the step's own schema in `response_format`), with "thinking" off. An answer that doesn't parse or fails the schema is retried once. A second bad answer stops that teacher's job for this run without counting as a failed draft or a failed pre-check; it is retried on the next run and reported.
- **The cloud is optional.** Each step has a route in settings, `models.steps.<step>.route`: `local` or `cloud`. A step goes to `cloud` only if the side-by-side test shows the local model clearly worse (AC-07), and only with `models.cloud.enabled` on and `OPENROUTER_API_KEY` set. Cloud calls fall under the caps (RUN-04); local calls under the time budget (RUN-15).
- **One client** (`models/client.py`) serves both routes, logs every call's spend and time in the ledger, and has a stub for tests.
- Model ids, ports and file names are settings, checked by `doctor` (RUN-12): facts about models go stale.

*Verify:* with the stub client: the schema is forced on every request, a malformed answer is retried once and then stops the job cleanly, a server that doesn't answer stops the step without a cloud call, the alternate model checks an edit-fallback draft, and a `cloud` route is refused while the cloud is off, without the key or past a cap (F-17, F-18, F-21, F-43, F-57, F-55); *live*, on the workstation (F-27), and local against cloud (AC-07, F-60).

**PIP-25 · The local enhance chain** *fixed* · D-79; details *proposed* · C
- **The enhanced copy (PIP-13) and the cut-out (PIP-03) come from a fixed local chain**, not a generative edit:
  1. the recipe's descreen and edge-preserving blur (PIP-05), plus scratch and dust clean-up by code;
  2. a **Real-ESRGAN** upscaler (ONNX, through `onnxruntime`) upscales the working region; the copy is kept at its larger size and aligned (PIP-13);
  3. **BiRefNet** (ONNX) makes the cut-out (PIP-03), always on the copy in use: no route makes a generative cut-out.
- **Which model files, *to verify* at the install:** the workstation already has Real-ESRGAN `realesr-general-x4v3` (PyTorch, for the sermon enlarger) and BiRefNet's portrait model, not x4plus or the HR matting model as ONNX. The files are named in settings with their SHA-256s, never hard-coded, so either can be used.
- **The edit fallback,** for badly damaged photographs: **Qwen-Image-Edit-2511**, through ComfyUI's API on loopback, with the prompt `models/prompts/enhance.md` (version v2, 2026-12-10: it keeps the photograph's own background, with no green screen, since BiRefNet makes every cut-out; any `try_again` note added; the prototype's `enhance_keyed.md` stays in `prototype/` as history). Its licence (Apache-2.0 per D-79) is checked on its model card at download, since the workstation's notes warn that newer Qwen-Image releases may be non-commercial. Its copy then goes through BiRefNet and the same alignment and drift check.
- **The last resort:** the cloud image model through OpenRouter (starting model `google/gemini-3-pro-image`), only when `models.cloud.enabled` is on and the key is set, under the caps (RUN-04).
- **Order of routes for one original:** the chain first, unless the pre-check's damage rating is at or above `restore.edit_fallback.damage_threshold`, when the edit fallback comes first. A remake takes the next route (PIP-10): chain, then edit fallback, then cloud if on.
- **Not used, for their licences** (D-79): CodeFormer, RMBG-2.0, the 4x-UltraSharp upscalers and FLUX.1 Kontext [dev].
- **Model files** (Real-ESRGAN, BiRefNet, Qwen-Image-Edit) are the workstation's, downloaded at the install with the owner's approval (O-17); their paths and SHA-256s are settings, checked by `doctor`; a model file with no SHA-256 is refused at load (Neon 3.3). `onnxruntime`'s CPU threads are capped by `restore.cpu_threads` (default 4). Tests never load them: the adapters (`restore/upscale.py`, `restore/matte.py`, `restore/edit_fallback.py`, `restore/cloud_edit.py`) are tested through stubs and small fixtures. YuNet stays committed in `models/` and is packaged with the tool (`portraits/models/`), with the draft check's three targets (Neon 3.2, 4.4).
- `onnxruntime` runs on the CPU by default; the GPU is a setting. Time on the worker card is logged (RUN-15).
- Each route is used for portraits that will be delivered only after the side-by-side test (AC-07).

*Verify:* with stubbed adapters, the chain produces an aligned copy and a mask that pass PIP-13's and PIP-19's checks on a synthetic image; a high damage rating starts with the edit fallback; a remake takes the next route; the cloud route is refused while `models.cloud.enabled` is off (F-56, F-19, F-23); *live*, on the workstation (F-27), and the side-by-side test (AC-07, F-60).

---

## 6. Output, storage and delivery

**OUT-01 · Delivery folder layout** *withdrawn* (D-31, D-42). Files live on the archive drive (OUT-12) and reach the library as packages (OUT-15, D-76).

**OUT-02 · The portrait's record** *fixed* · B2, D-14, D-37, D-76; format *proposed* · C
- Every published portrait has one record, kept in the database and written as `record.json` beside its files (OUT-12). The same record travels in its package's manifest (OUT-15), without its status and `main`, which the library keeps. It holds:
  - the teacher (`teacher_id`);
  - the portrait's id, status, `main`, `replaces` and `replaced_by`;
  - the photograph id;
  - the approximate date and best-known flag (PIP-18);
  - the original's record (SRC-08);
  - its files with their sizes, SHA-256, licences and credits (OUT-11, SRC-11);
  - whether the enhanced copy was used, and its route (PIP-13);
  - `recipe_version` and `recipe_hash`.
- The check's notes, the attempts and any set-asides are in its history and in the status (RUN-14).

*Verify:* every record and manifest in the end-to-end run validates against the package contract (F-03, F-24, F-58).

**OUT-03 · A portrait appears only when complete** *proposed* · C
- A portrait's files are written to the archive store first.
- Its record and its history are then written in one database transaction, and `record.json` after them.
- Its package is made only from a complete portrait, with `manifest.json` written last (OUT-15).
- A run stopped part-way never leaves a portrait with missing files, or a package with a manifest but missing files.

*Verify:* kill the work mid-portrait and mid-package in a test; no record names a missing file, and no half-made package has a manifest (F-24, F-58).

**OUT-04 · Bad records are never published** *fixed* · B2
A portrait whose record fails the contract, or lacks a licence or credit, isn't published or packaged. It is marked `failed`, its candidate is set aside so later runs don't retry it, and it is named among the owner's waiting items (RUN-14) and in the run report, with the failing field.
*Verify:* a fixture missing its licence is refused, naming the field (F-24).

**OUT-05 · Viewing copy of the original** *fixed* · B2, D-39
- The original is kept exactly as downloaded (OUT-11).
- Its viewing copy is a **PNG**, keeping any transparency, at most 1,600 px on the long side and never enlarged.

*Verify:* a large fixture comes out at 1,600 px, a small one keeps its size, and transparency is kept (F-39, `viewing_copy`).

**OUT-06 · Run report** *fixed* · B2, D-53; contents and place *proposed* · C, D-77
Each run's report is kept in the database, written to `/archive/portraits/System/reports/` (as JSON and as plain text), and shown in the nexus-ai app's Portraits section (RUN-14). It says, in plain words:

- what was done;
- what was spent on cloud calls, in total and per teacher, and the time used on the worker card;
- what was set aside, and why;
- which teachers were skipped, and why;
- which outbox items were applied, and which requests were refused;
- which packages were made;
- which authors-list rows were reported (IN-02);
- the ids and dates suggested for `authors.csv` (IN-13);
- errors;
- whether a cap or the time budget was reached, or the run gave way to another job, a call or the UPS (RUN-15).

*Verify:* a snapshot test of the fixture run's report (F-25).

**OUT-07 · Replacing a waiting draft** *fixed* · B2, D-40, D-42, D-61
- A new draft of the same photograph replaces the one still waiting (a remake on a library `try_again`, or a better copy under PIP-17). It carries no `replaces`: that is only for offers in place of an approved portrait (PIP-14).
- The old one becomes `replaced`, with `replaced_by` set, and keeps its files.
- `replaced` always means **"superseded by the portrait in `replaced_by`"** (D-61). That is one of:
  - a better copy, or a higher-ranked photograph, the library approved in its place;
  - a newer draft that replaced a waiting one.
- The library learns of a replaced waiting draft from the new portrait's package, whose manifest names it as the waiting portrait it replaces (OUT-15).

*Verify:* scenarios: a better copy (F-48) and a `try_again` remake (F-45) replace a waiting portrait; its package carries `replaces_waiting` and never `replaces` (F-58); end to end (F-26).

**OUT-08 · Bulk-upload zip on request** *withdrawn* (D-58): the library pulled everything through the API (D-37, D-42); since D-76 it receives packages (OUT-15).

**OUT-09 · Delivery target** *withdrawn* (D-31, D-42): there is no Drive folder.

**OUT-10 · Samples for the library** *fixed* · B2, D-37, D-58, D-76; mechanism *proposed* · C
- The repo keeps sample packages, sample answer files and sample outbox answers in [../contracts/](../contracts/README.md). They validate against their contracts in the tests.
- **A library stand-in** (F-05) takes packages as the library would (only with the manifest present, every file matching its checksum, the manifest passing the contract) and serves outbox items. The end-to-end run uses it.
- The library's acceptance check of the hand-off: Rev1 takes the sample packages unchanged, and its outbox answers validate against the outbox contract (in Rev1's build).

*Verify:* the samples validate (F-03); the stand-in takes every package of the end-to-end run and its outbox items are applied (F-05, F-26).

**OUT-11 · The files of a portrait** *fixed* · D-26, D-39; names and package contents *proposed* · C, D-76
Each portrait's id is `<teacher_id>-<n>` (for example `charles-fillmore-1`). `n` counts up as portraits are made and is never reused.

| File | What | In the package |
|---|---|---|
| `original.<ext>` | The original, byte for byte as downloaded | yes |
| `original-view.png` | Its viewing copy (OUT-05), since a TIFF original can't be shown in a browser | optional (included) |
| `white-1000.png`, `white-500.png` | The master (STY-06) and its small copy (STY-09) | yes |
| `bw-1000.png`, `bw-500.png` | The black-and-white version (STY-08) and its small copy | yes |
| `cutout-1000.png`, `cutout-500.png` | The cut-out photo (STY-10, D-85) and its small copy | yes |
| `enhanced.png` | The enhanced copy as its route returned it, kept even if refused (PIP-13) | optional (included when present) |
| `mask.png` | The cut-out mask: 8-bit grey, white is the person, mapped back onto the original's size and position through the alignment (PIP-03) | optional (included) |

- Nine are always present on the archive drive (seven before D-85). `enhanced.png` is missing only when no enhanced copy could be made at all; `enhanced_used` is then false, and the history says why.
- **In the package** (OUT-15): the contract requires `original.<ext>` and the four versions; `original-view.png`, `enhanced.png` and `mask.png` are optional there. The tool includes every file the portrait has, as D-39 offered all of them to the library, **except the cut-out photo, which stays on the workstation** (D-85, owner 2026-12-13).
- Download names for people read like `Charles Fillmore - portrait 1 - white 1000.png` (`- cut-out 1000.png` for the cut-out, `- original.jpg` for the original); the browse commands give each file's download name (RUN-18).

*Verify:* the fixture run produces every file per portrait, each passing its own check, and a fixture whose enhance step failed has the other seven (F-24); each package holds the portrait's files, the five required ones always (F-58).

**OUT-12 · Storage** *fixed* · D-42, D-75; layout *proposed* · C
- Files live on the workstation's archive drive, under **`/archive/portraits/`** (D-75). There is no bucket of the tool's own.
- **Layout:**
  - `portraits/<teacher_id>/<portrait_id>/`: the files (OUT-11) and `record.json`, rewritten from the database whenever the portrait changes;
  - `Outgoing/<teacher_id>/<portrait_id>-v<N>/`: the packages (OUT-15), and `Outgoing/_answers/`: the answers to the library's outbox items;
  - `Shipping/`: written only by the workstation's ship job (what it has shipped); the tool reads it for the status;
  - `trial/<trial_run_id>/`: the trial's and the side-by-side test's files (TRI-09);
  - `System/`: the nightly copy of the database (RUN-16), the run reports (OUT-06), `rights-log.csv` (SRC-12) and `suggested-authors.csv` (IN-13).
- **History is kept.** Replaced and turned-down portraits keep their files. Nothing is deleted automatically.
- **Candidates that never become portraits** are logged in the rights log, not stored.
- **The library keeps its own copies** of what it takes (D-42).
- Backups are RUN-16.

*Verify:* the layout and `record.json` match the database; a turned-down portrait's files remain; a failed candidate has a log row and no files (F-24, F-37).

**OUT-13 · Admin page** *withdrawn* 2026-12-09, D-77: there is no admin website or login; the owner's interface is the nexus-ai app's Portraits section (RUN-14). Approvals stay in the library (D-38).

**OUT-14 · The library API** *withdrawn* 2026-12-09, D-76: the tool serves no API. Portraits go to the library as packages (OUT-15), and the library's decisions and requests come back by the tool's poll (OUT-16).

**OUT-15 · Delivery packages** *fixed* · D-76; contract *proposed* · C
- **Each published portrait becomes a package:** a folder `/archive/portraits/Outgoing/<teacher_id>/<portrait_id>-v<N>/`, where `N` (1, 2, …) counts the re-issues of the same portrait. It isn't a file's hash, because a re-issue with a corrected record can keep the same files.
- **It holds** the portrait's files (OUT-11): always `original.<ext>`, `white-1000.png`, `white-500.png`, `bw-1000.png` and `bw-500.png`; and `original-view.png`, `enhanced.png` and `mask.png` when present. And `manifest.json`. Never the cut-out photo (D-85).
- **The manifest is written last** (to a temporary name, then renamed), so a half-made folder is never taken.
- **The manifest** follows the contract `"nexus portraits package 1"` in [../contracts/](../contracts/README.md), modelled on library-pipeline's package contract (draft 1). It carries:
  - `contract`, `package`, `portrait_id`, `teacher_id`, `made`;
  - `supersedes`: the earlier version's folder (`<portrait_id>-v<N-1>`), or null for `v1`;
  - `files`: each file's name, role, SHA-256, bytes, licence, licence link and credit (SRC-11);
  - the portrait's record (OUT-02, without status or `main`), with `replaces` (an offer in place of an approved portrait, PIP-17) or `replaces_waiting` (the waiting portrait this draft replaces at once, OUT-07), never both, and `request_id` when it answers a library request;
  - the teacher's name, `wikidata_qid` and `lcnaf_id`, for the library's matching.
- **A package is never changed once made.** A new version of a delivered portrait (for example a corrected credit) becomes the next package, `<portrait_id>-v<N+1>`, naming the old one in `supersedes`. A new draft is a new portrait and a new package (`v1`).
- **Answers:** once the tool has settled an outbox item (OUT-16), it writes its answer, `/archive/portraits/Outgoing/_answers/<item_id>.json` (contract `"nexus portraits answer 1"`), shipped the same way: applied, a request `done` with its `result_portrait_id`, `refused` with its `refused_reason` (IN-06), or `conflict` (IN-07, IN-08).
- **`portraits deliver`** makes the packages and answers not yet made. It changes nothing when run again. The nightly run calls it last (RUN-08).
- **Shipping is the workstation's:** its ship job (proposed: the existing `library-ship` account, Q-30) copies packages to the library's intake bucket as `portraits/<teacher_id>/<portrait_id>-v<N>/` and answers as `portraits/_answers/<item_id>.json`, files first and manifests last, never overwriting, the route library-pipeline's books take. The tool holds no bucket key and has no network route to the bucket (RUN-13). Whether an R2 key can be limited to the `portraits/` prefix is open (Q-30).
- Trial drafts and the owner's examples are never packaged (TRI-09, D-13).

*Verify:* every package of the end-to-end run validates against the contract and its files match their checksums; a stop before the manifest leaves no manifest; a new version of a portrait names the old package in `supersedes`; a refused request makes an answer with its reason; running `deliver` twice makes nothing new (F-03, F-58, F-26).

**OUT-16 · The library's decisions and requests, polled** *fixed* · D-76; endpoint *proposed* · C (for Rev1 to adopt)
- **The tool asks; the library never calls the tool.** `portraits poll` calls `GET <library.api_base>/api/v2/portraits/outbox?after=<cursor>&limit=<n>` (contract `"nexus portraits outbox 1"`) with the library's portraits key (`LIBRARY_PORTRAITS_KEY`, sent as a bearer token).
- **The answer** lists items oldest first, with `next_cursor`; the tool pages until none are left. Each item has a library-made `id`, a `kind` and its fields:
  - decisions (IN-07): `approve`, `turn_down` (with `reason`), `set_main`, `correct` (with the corrected fields);
  - requests (IN-06): `try_again` (with `note`), `another_original`, `try_link` (with `link`).
- **Applied once** (IN-08): each item is stored with its id before it's applied. The cursor is saved only once every item up to it is stored, so a crash never skips one, and a repeated item changes nothing.
- Requests are queued as priority jobs at once (RUN-02).
- **When:** at the start of every run (RUN-08), hourly and after each run (`portraits-poll.service` and `portraits-poll.timer`, RUN-13), and by command (the app's tap, RUN-14).
- **The library keeps items at least 90 days.** If it answers 410 (the cursor is older than that), the tool asks again without `after` and relies on IN-08 to skip what it has already applied.
- **Errors:** an invalid item is recorded and reported, not applied; it gets a `conflict` answer. A 401, or a library that can't be reached, is reported in the status and the run report, and the run goes on without new items.
- The answer's shape is the outbox contract in [../contracts/](../contracts/README.md). Rev1 builds the endpoint (hand-off [../handoffs/library-api.md](../handoffs/library-api.md)).

*Verify:* against the library stand-in: items applied once, paging to the end, the cursor kept across a crash, an invalid item reported, a 410 answered by asking from the start, a 401 reported (F-05, F-45, F-26); *live*, against the real library (F-47).

---

## 7. Running, state and spend

**RUN-01 · Where it runs** *fixed* · D-75, D-78; details *proposed* · C
- **One install on the owner's Ubuntu AI workstation** (D-75). There are no other copies: no staging, no environments, no deployed previews, no web server.
- It is built in **Python** (the workstation's system Python 3, 3.13 or newer, in the tool's venv), with **SQLite** for the records and the queue, and files on disk (D-78). See [architecture.md](architecture.md).
- The install is RUN-13; the owner's interface RUN-14; sharing the worker card RUN-15; backups RUN-16.
- Claude builds and tests it in its cloud workspace and never installs on the workstation (D-74). The workstation's planning installs it.

*Verify:* the package installs into a clean venv and its tests run (F-01); the first live run on the workstation (F-27).

**RUN-02 · What a run does, in order** *fixed* · B2, D-44, D-53, D-59
1. The library's requests come first, as the poll brings them (OUT-16).
2. Then the queued teachers.

**Who is queued:**
- A teacher is queued when they haven't been searched in the last month. That covers:
  - teachers with an open slot (PIP-14, D-53);
  - teachers whose slots are full, but only to look for better copies and higher-ranked photographs (PIP-17, D-59), behind the setting `research_full_teachers` (on).
- A request queues its teacher at once, whenever they were last searched.

**What a queued teacher gets:** the sources are searched, and only new candidates are tried (PIP-11). Set-aside photographs aren't tried, except as PIP-17 allows. Teachers are processed one at a time.

*Verify:* run scenarios (F-25, F-26).

**RUN-03 · Resumable without paying twice** *fixed* · B2
- Each teacher or request is a job in the database queue. A job survives a crash, a stop or a reboot and resumes.
- Every model step's result is cached: the cloud calls, the local model calls and the slow local steps (Real-ESRGAN, BiRefNet, the edit fallback). The key is made of:
  - the SHA-256s of every image the step was sent, in order;
  - the step, the route and the model;
  - the step's prompt version;
  - the `try_again` note, if any;
  - the **attempt:** 0 for the first try of the step on an original, counted up by each remake (PIP-10) and each `try_again`, so a fresh copy is never served from the cache.

  It does **not** include `RECIPE_VERSION` or other settings. So changing the recipe after the trial (TRI-06) doesn't throw away the trial's results (argon-14).
- A job stopped part-way resumes without repeating any cached step.

*Verify:* a kill-and-resume test counts stubbed calls (F-04, F-25).

**RUN-04 · Spend caps and ledger** *fixed* · B2, D-54, D-79; method *proposed* · C
- **Only cloud calls cost money,** through one optional OpenRouter key (D-19, D-79). Local model steps cost none; their time is budgeted (RUN-15). Without the key, every cloud route is refused and nothing is spent.
- The caps below are the first line, and normally stop spending. The key's limit at OpenRouter, set by the owner (O-4), is the hard ceiling the provider enforces.
- **Caps** (D-54):
  - **$100 for the first full run** (D-59). The first full run is the first pass over the list, from the first delivery (F-47) until the queue first empties. Its $100 is a total across the nights it takes, and the night cap doesn't apply during it. If it reaches $100, the rest of the pass carries on from the next night under the regular caps.
  - **After the first pass: $10 a night and $30 a calendar month**, whichever comes first. The first pass's spend doesn't count toward a month.
  - **$2 per teacher per run** (proposed).

  The library's requests count toward the budget of the night they run in: the first pass's while it's active, otherwise the night and the month.
- **The side-by-side test** has its own budget, `side_by_side`, of $10, and **the trial** its own $30 (TRI-07: `trial` $27 and `trial_examples` $3), named sub-budgets that the client enforces.
- Before each cloud call, the client checks that the spend so far, plus the call's estimated maximum, fits under every cap that applies. If it doesn't, the work stops cleanly, finished portraits are published, and the report says so.
- **Each call is logged in the ledger.**
  - Every cloud request asks OpenRouter to report usage (`"usage": {"include": true}`). Where no cost comes back, the settings' estimate is used, marked as estimated.
  - Each line records its **budget:** `side_by_side`, `trial`, `trial_examples`, `first_pass` or `regular`. The month cap counts only `regular`.
  - Local calls are logged too, with their time on the worker card and no cost.
- **The first pass's state** (`not_started`, `active` or `done`) is stored in the database:
  - the first nightly run after the schedule is switched on (F-47) sets it `active`;
  - it becomes `done` when the queue first empties, or when the first pass's spend reaches $100.

*Verify:* stubbed costs cross each cap and sub-budget; no call is made past it, and the report says so; without the key, no cloud call is made (F-17); the first pass's state and a run stopped at a cap (F-25); the trial's and the side-by-side's sub-budgets (F-28).

**RUN-05 · Commands** *proposed* · C, D-77
`portraits <command> [--json]`. Every command answers in JSON with `--json` (RUN-14). There are eight:

- `sync`: the teacher list (IN-12).
- `survey [--teacher ID]`: SRC-14.
- `run [--teachers ID[,ID…]] [--limit N] [--max-usd N] [--until HH:MM] [--dry-run] [--nightly]`: work the queue; `--nightly` is the night's run (RUN-08). A dry run shows the plan and the estimated spend and time.
- `trial [--side-by-side] [--examples] [--count N]`: TRI-01..TRI-09; `--examples` reproduces the owner's examples (TRI-08); `--side-by-side` is AC-07's test.
- `deliver`: make the packages and answers not yet made (OUT-15).
- `poll`: fetch and apply the library's outbox (OUT-16).
- `status`: what's running, recent runs, spend, time and the owner's waiting items (RUN-14).
- `doctor [--network]`: the install's health (RUN-12). It spends nothing.

- **Exit codes:** 0 done, 1 error, 2 usage error, 75 busy (another run holds the lock, or no turn on the worker card: try later).
- Long commands (`run`, `survey`, `trial`) run as their systemd units, started by the app or the timer (RUN-13). Short ones run directly as the `portraits` account. The owner may also run them in a terminal, through Claude Code on the workstation, while setting up.

*Verify:* the command frame, `--json` and the exit codes (F-01); each command with its own card: `sync` (F-31), `survey` (F-38), `run` (F-25), `trial` (F-28), `deliver` (F-58), `poll` (F-45), `status` and `doctor` (F-22); every `--json` answer validates against its schema (F-59).

**RUN-06 · Offline tests** *proposed* · C
- Every network and model call goes through clients that can be swapped for recorded responses and stubs: the outbound client (SRC-01) and the model client (PIP-24), and the local chain's adapters (PIP-25).
- The whole suite runs with `pytest`, with no keys, no network, no GPU and no model files, on temporary SQLite files and a temporary archive folder, with a fake clock where time matters.

*Verify:* `pytest` runs with outbound calls refused (F-01).

**RUN-07 · Logs** *proposed* · C, D-75
- Logs go to the systemd journal (`journalctl -u portraits-run`) when run as a unit, and to standard error otherwise. Each run is summarised in its report (OUT-06).
- They hold no secrets (IN-11).

*Verify:* F-26's secret scan covers the logs.

**RUN-08 · Schedule** *fixed* · D-53, D-59, D-61; mechanism *proposed* · C, D-75
- **Nightly,** `portraits-nightly.timer` starts the run unit (`portraits run --nightly`, RUN-13), never two at once. The nightly run:
  1. syncs the teacher list (IN-12);
  2. polls the library's outbox (OUT-16), so requests are queued first;
  3. queues the teachers due a search (RUN-02);
  4. works through the queue, within the caps (RUN-04) and the time budget (RUN-15);
  5. makes the packages and answers (OUT-15);
  6. copies the database to the archive (RUN-16).
- **Each teacher is searched again monthly:** those with an open slot (D-53), and those whose slots are full, for better copies (D-59) and higher-ranked photographs (D-61).
- **The timer is switched on at the first delivery** (F-47), by the owner's tap. Until then nothing runs on its own. The owner switches it on or off, and changes its time, from the app (RUN-14).

*Verify:* fake-clock scenarios (F-25):
- searched 10 days ago, not queued; searched 35 days ago, queued;
- a full teacher queued only when `research_full_teachers` is on;
- a request queued at once;
- a second nightly run started while one is running refuses to start (exit 75);
- the nightly steps run in order (F-25, with the poll added by F-45 and the packages by F-58);
- *live*, the timer switched on and the first nightly's report (F-47). Until then no timer runs; the timer itself is the workstation's.

**RUN-09 · How the owner hears about it** *fixed* · D-53, D-77
- **The nexus-ai app's Portraits section** shows each run, spend and time, and the owner's waiting items (RUN-14, OUT-06).
- **The library's daily admin email** mentions new portraits waiting. That's the library's side; it's asked for in `handoffs/library-api.md`.
- A failed unit shows in the app, through the workstation's own status (the workstation's planning).
- The tool sends no email or messages of its own.

*Verify:* the status shows the fixture run's last run and waiting items (F-59); the package list holds no mail-sending package (F-01).

**RUN-10 · Security** *fixed* · D-55, D-75, D-77; details *proposed* · C
- **No login and no web port.** The tool listens on no socket and has no web framework. It makes only outgoing connections, to SRC-01's list.
- **Its own account** (RUN-13), with no login, no sudo and no docker; no read access to library-pipeline's library or the owner's private files.
- **Secrets** are in `/etc/portraits/env`, placed by the owner (IN-11), and never leave it except as the headers they're meant for.
- **The library's portraits key** is made in Rev1's Keys screen (O-11). The tool uses it only for the outbox poll.
- **Only the nexus-ai app starts the tool's units**, through the workstation's control helper; Hermes reads status only (RUN-14).
- **Content is public-domain material,** so the tool's records and reports aren't private content. The owner's examples are never packaged (IN-09).

*Verify:*
- a scan of the repo, test logs, reports, packages and sample answers finds no secret (F-53, F-26);
- no module imports a web server or framework, or binds a listening socket (F-59);
- *live*, no request leaves for a host off the list (F-27).

**RUN-11 · Jobs started over the web** *withdrawn* 2026-12-09, D-74, D-75: there is no deployed copy and no harness. The nexus-ai app starts the tool's units through the workstation's control helper (RUN-14).

**RUN-12 · The health check means working** *proposed* · C, D-75
- `portraits doctor` answers "ok" only when the tool can really work. It checks:
  - the settings are valid (IN-10);
  - the secrets file is readable, with the secrets it needs present (names only, never values; `OPENROUTER_API_KEY` only when a route needs it);
  - the database opens and its migrations are up to date (numbered plain SQL files, applied in order when a command opens the database);
  - the archive folders and the work folder exist and are writable by the account;
  - OpenCV with `cv2.FaceDetectorYN`, `onnxruntime`, and the model files present with their expected SHA-256s (YuNet, Real-ESRGAN, BiRefNet);
  - the local model server answers and serves the expected model ids, and ComfyUI answers when the edit fallback is on;
  - with `--network`, the sources, GitHub and the library's outbox answer (a read only, no item applied, the cursor unchanged; a 401 named as such).
- Otherwise it answers "failed", naming each check that failed. It shows the version and the commit either way, and never prints a secret.
- **Database changes are additive:** add tables and columns, never drop, rename or rewrite in place, so an older version keeps working against a newer database.
- The app shows `doctor`'s answer in the Portraits section (RUN-14).

*Verify:* with the database, a folder, a model file or the model server missing (faked), `doctor` names it; no secret appears in any answer (F-22); *live*, on the install (F-27).

**RUN-13 · The local install** *fixed* · D-75; details *proposed* · C
- **One install** on the workstation, made by the workstation's planning with one install script (hand-off `../handoffs/workstation.md`), approved by the owner.
- **Account `portraits`:** a system account with no login shell, no sudo, and not in the `docker` group.
- **Paths** (settings, with these defaults):
  - code: `/fast/projects/libraryai-portraits` (a checkout of this repo);
  - venv: `/fast/services/portraits/venv`, made from the system Python 3 (3.13 or newer);
  - database: `/fast/db/portraits/portraits.db` (SQLite, WAL);
  - work files: `/scratch/portraits-work` (fast, not snapshotted: previews and temporary files);
  - the archive store: `/archive/portraits/` (OUT-12).
- **Secrets:** `/etc/portraits/env` (`root:portraits`, 640), placed by the owner (IN-11).
- **Machine settings:** `/etc/portraits/local.toml` overrides the committed settings where the install differs (paths, endpoints, model files, switches).
- **Network:** a per-account firewall rule (nftables) allows only SRC-01's hosts: the sources, `api.github.com`, the library's API host, `openrouter.ai` only while `models.cloud.enabled` is on, and loopback for the local model servers (O-18).
- **Units** (written by the workstation's planning, never by a card):
  - `portraits-run.service`: a run, started by the app's tap or the timer;
  - `portraits-survey.service` and `portraits-trial.service`: the survey and the trial (the side-by-side included);
  - `portraits-nightly.timer`: the nightly run (RUN-08), installed off until the first delivery (F-47);
  - `portraits-poll.service` and `portraits-poll.timer`: `portraits poll` hourly and after each run (OUT-16), a short job that only stores items and queues requests;
  - shipping: the workstation's ship job (proposed: the existing `library-ship` account, Q-30), not a unit of the tool's (OUT-15);
  - the long units carry the workstation's low-priority settings, as `library-daily.service` does: nice, idle I/O (`IOSchedulingClass=idle`), `PartOf=workstation-heavy.target` (details in [architecture.md](architecture.md));
  - a stop (SIGTERM) is clean: the run finishes its step, saves its records and exits, and resumes next time (RUN-03).
- **Model servers** are the workstation's, shared with other jobs; the tool only calls them (PIP-24, PIP-25): the shared `vision-model.service` (proposed: `llama-server`, ROCm build, on the worker card, also library-pipeline's) and ComfyUI. Their model files are downloaded with the owner's approval (O-17).
- **The owner approves the install** (O-16).

*Verify:* `doctor` checks the paths, permissions and model files (F-22); the install check on the workstation (F-27).

**RUN-14 · The nexus-ai interface** *fixed* · D-77; details *proposed* · C
- **The owner's interface is a Portraits section in the nexus-ai app,** copying the library section's design (`AI-Workstation/plan/library-pipeline-in-hermes.md`). The workstation's planning builds the section; this tool provides its commands and its status.
- **Every command answers in JSON** with `--json`: one object on standard output, and on an error `{"ok": false, "error": …}` with a non-zero exit. The shapes are in [architecture.md](architecture.md).
- **`portraits status --json`** (`control.py`) gives:
  - whether a run is going, and what it's doing (the teacher and step);
  - the last run and its report's top lines (OUT-06);
  - cloud spend against each cap, and worker-card time against the budget;
  - the schedule: on or off, and the next run;
  - packages and answers made;
  - **the owner's waiting items:** teachers to identify (IN-13), held originals (SRC-02), bad rows in the authors list (IN-02), failed records (OUT-04), refused requests and conflicts (IN-06..IN-08), errors, anything stuck, and the trial's or the side-by-side test's board once made (TRI-05, AC-07).
- **The owner's taps** start and stop a run, the survey and the trial, switch the schedule, make packages, ship them, poll the library, and switch the cloud fallback; and, since D-86 and D-88, add, edit, remove and import teachers (IN-14, IN-15), set preferred versions (RUN-17) and queue teachers for tonight or run them now (RUN-19). **Browsing** the teachers, their portraits and files is read only (RUN-18). The fixed list of what the app may call, and which calls are read-only, is `src/portraits/cli/schemas/app-calls.json` (F-59). The app reaches the units through the workstation's control helper, a root-owned helper on a socket only the app's account can open, accepting a fixed short list of requests.
- **Hermes reads status only.** It never starts, ships or spends; those are the owner's taps.
- Portraits shown in the app are shown on the dark page colour (`check_page_rgb`), since the white versions are invisible on white (for the section's builders).
- There is no admin website, no login and no web port. Approving portraits happens in the library's queue (D-38).

*Verify:* each command's `--json` answer validates against its schema; the status from a fixture database shows each kind of waiting item (F-59, F-22).

**RUN-15 · Sharing the worker card** *fixed* · D-75; details *proposed* · C
- **The worker card** (card 3, in the USB4 dock) runs the local model steps: the check model (PIP-24), the edit fallback (PIP-25), and Real-ESRGAN and BiRefNet when set to the GPU.
- **It takes turns:** the workstation's order puts sermon, music and library jobs first. While their markers are present in `/run/workstation/busy.d/`, the tool starts no model step and waits; the exact rule comes from the workstation's planning.
- **While it uses the card,** the tool holds the marker `/run/workstation/busy.d/portraits`, and removes it when its model work ends or it stops. A marker left by a process that no longer exists is removed at the next start.
- **It pauses during calls:** while `/run/workstation/call-on` exists, it finishes the current step and starts no new one until the call ends.
- **It stops on UPS battery:** the workstation stops `workstation-heavy.target`, and the tool stops cleanly and resumes later (RUN-03, RUN-13).
- **Time budget:** at most `worker_card.max_minutes_per_night` (240) of model time a night, logged per step in the ledger (RUN-04). When it's reached, the run stops cleanly, as at a cap, and the report says so.

*Verify:* with fake marker files and a fake clock, the run waits while a higher job's marker or the call marker is present, holds its own marker only while working, removes it on stop, clears a stale one, and stops at the time budget (F-17, F-25).

**RUN-16 · Backups** *fixed* · D-75; details *proposed* · C
- **`/archive/portraits/` is on the archive drive:** snapshotted daily, and in the backup pool's `REPLICATE` list (the workstation's storage plan).
- **The off-site copy** follows the library's: the Google Drive copy for now, Hetzner later (owner: "backed up in the cloud"). The workstation's planning sets it up.
- **The database** lives on `/fast`, so each night, after the run, the tool copies it into `/archive/portraits/System/` with SQLite's online backup, as a dated file; the last 14 are kept.
- The work folder (`/scratch/portraits-work`) isn't backed up: it holds nothing that can't be remade.
- **Restoring** is putting a database copy back; the files are already on the archive drive. Only enhanced copies from a generative route can't be remade exactly.

*Verify:* a test makes the nightly copy, opens it and finds the same records, and keeps only the last 14 (F-25).

**RUN-17 · Preferred versions** *proposed* · D-88, C
- **For each teacher, the owner picks one portrait for each use:** `original` (the photograph as downloaded), `halftone` (both colours and sizes of that portrait) and `cutout` (STY-10). Set and cleared by `portraits prefer <portrait_id> --use original|halftone|cutout` and `--clear`; a tap in the app.
- **Only a portrait that is `waiting` or `approved`** may be preferred. The preference is the owner's: it is separate from the library's `main` (IN-07), never sent to the library, and not in the record or the package.
- **When the portrait changes:** a preference on a portrait that became `replaced` follows `replaced_by` to its replacement; one on a portrait that became `turned_down` or `failed` no longer counts, and the teacher shows among the owner's waiting items ("choose another preferred portrait"). Worked out when read, so no other step has to change it.
- **`System/preferred.json`** is rewritten after each change and each night: for each teacher with a preference, each use's portrait id and the archive paths of its files, so the box's other tools (handouts, slides, videos) can use the preferred files without asking.

*Verify:* prefer, clear and re-prefer; a replaced portrait's preference follows its replacement; a turned-down one is listed and no longer counts; `preferred.json` matches (F-65).

**RUN-18 · Browsing the teachers and their portraits** *proposed* · D-88, C
- **`portraits teachers --json`** lists the teachers: name, years, ids and where they came from, which lists they are on (IN-14), whether they can be searched and by which rules (IN-04), their portraits counted by status, the main portrait, the preferred portraits (RUN-17), when they were last searched, and whether they are queued. Filters: `--with-portraits`, `--search TEXT` (name or alias), `--list authors|added`.
- **`portraits teachers --id <teacher_id> --json`** gives one teacher in full: the fields above, the added entry (if any), the suggestions waiting (IN-13), and each portrait with its status, `main`, the uses it is preferred for, its approximate date and best-known flag, how its photograph was matched (the rule, `matched_by`, the source and its page link, the licence and credit; SRC-03, SRC-08), whether the enhanced copy was used and its route, its versions, and its history in short.
- **Every file** is listed with its role, size, pixel size, archive path (relative to `/archive/portraits/` and in full) and download name (OUT-11).
- Both are read only: no network, no write, run while a run holds the database (WAL), like `status`.
- **Downloads** are served by the app from `/archive/portraits/`, which its account already reads (RUN-14); the tool serves nothing.

*Verify:* both answers on a fixture database validate against their schemas and show each field above; every listed path exists; they make no request and write nothing (F-66).

**RUN-19 · Queueing teachers: now, tonight or at a set time** *proposed* · D-88, C
- **Run now:** `portraits run --teachers ID[,ID…]` (RUN-05), as today.
- **Tonight:** `portraits queue add ID[,ID…]` queues the teachers first for the next run or nightly, whatever their last search (as `--teachers` does); `portraits queue list` and `portraits queue remove ID[,ID…]` show and take them back. A teacher already queued isn't queued twice. A teacher who can't be searched (IN-04) is refused, naming what to add.
- **At a set time:** a one-off run at a chosen time is the workstation's helper starting `portraits-run.service` then, with the same options; the tool needs nothing more (`handoffs/workstation.md` §6).
- Queueing writes the queue only: no network and no model call.

*Verify:* queued teachers are worked first by the next run and the nightly, once each; remove takes them back; an unsearchable teacher is refused (F-67).

---

## 8. The trial

**TRI-01 · The trial comes first** *fixed* · B2
The trial runs before the first full run, which then uses its defaults. Nothing waits for the owner, who can veto (TRI-06).

**TRI-02 · The trial set** *fixed* · B2, D-56; curation *proposed* · C
- The owner's three originals: test inputs only, never published (D-13).
- **About 20 originals picked from the coverage survey** (SRC-14):
  - dot-screened book prints;
  - a tiny original;
  - a group photo;
  - an engraving;
  - a damaged print.
- **Teachers with several photographs,** including copies of one photograph and two sittings of one teacher. These set PIP-20's thresholds on real pairs.
- The set is a fixture file listing each item and its expected outcome (for example "group photo: refused at pre-check"), so the trial doubles as a test.

**TRI-03 · Contenders** *fixed* · D-49, D-56; contenders *proposed* · C, D-79
- **The enhance routes still in use after the side-by-side test** (AC-07): the local chain and the edit fallback, and the cloud image model only if AC-07 kept it. Each runs with the same code.
- Each result is also shown without the blend, at no extra cost.
- There are no outline contenders (D-49).
- The trial also gives the engraving verdict (`allowed_media`) and re-measures PIP-20's thresholds on the trial set's pairs.

**TRI-04 · Choosing the winner** *fixed* · B2, D-56; tie rule *proposed* · C
- The draft check (PIP-09) scores every result, and the best route wins.
- If two are within 5% of the best total score, the cheaper wins: a local route counts as free, and between local routes the one with less worker-card time wins.

**TRI-05 · The board** *fixed* · B2, D-56; format *proposed* · C, D-77
- **Data, not a page:** `board.json` and its images (PNG), beside `result.json` in the trial's folder (`/archive/portraits/trial/<trial_run_id>/`). The nexus-ai app's Portraits section shows them (RUN-14), readable on a phone, for the owner's veto. There is no HTML page and no server. The board holds every result:
  - each original in a row, with every contender's draft side by side, each beside its no-blend version, and the examples for comparison (D-68);
  - on the library's dark page colour (D-68);
  - with scores, cost and worker-card time per contender, and the winner marked.
- Trial drafts are never shown to the library or packaged.

*Verify:* `board.json` names every contender and every image it names exists, as a PNG on the dark page colour (F-28); *live*, the board exists (F-52).

**TRI-06 · Defaults come from the trial** *fixed* · B2; mechanism *proposed* · C, D-74
- The trial writes its result, `result.json`, beside the board: the winning route, the engraving verdict and the PIP-20 thresholds it re-measured.
- A separate card (F-50) writes that result into `src/portraits/config.py` with a new `RECIPE_VERSION`. It reaches `main` in Phase 6's milestone pull request, which the owner merges: refusing it, or asking for a change, is the veto (D-74).
- **The trial runs on the workstation** (Phase 6), on the same install as the real runs. Trial drafts are never packaged.
  - The first full run reuses the trial's cached model steps for originals that belong to real teachers (RUN-03); only the recipe's code steps run again.
  - The examples (F-29) reuse the trial's cache too.

**TRI-07 · Trial budget** *fixed* · B2, D-54; split *proposed* · C, D-79
- $30 for the trial's cloud calls, separate from the run caps, each part enforced by the client: $27 for the trial (built in F-28, run in F-52) and $3 for the examples (F-29).
- **The side-by-side test** (AC-07, F-60) has its own budget, `side_by_side`: $10.
- Local steps cost nothing; their time is logged (RUN-15). With every route local, the trial spends nothing.

**TRI-08 · The examples are reproduced** *fixed* · B2; measures *proposed* · C
- The output for the owner's three originals passes the draft check's "compare with target" mode against the hand-made portraits.
- **Code measures,** at the owner's framing at 500 px:
  - figure overlap ≥ 0.85;
  - mean tone error ≤ 0.08;
  - dots across 110 ± 2;
  - no STY-06 problems.

  The prototype (recipe 0.5.0) scores 0.89–0.97 overlap, 0.049–0.073 tone error and 110.5 dots across.

*Verify:* F-29.

**TRI-09 · Trial results are kept apart** *proposed* · C (argon-14)
- **The trial and the side-by-side test write only to their own tables** (trial runs and trial items: kind, label, example or not, step, route, model, blend used, scores, cost, time), plus the shared cache and the ledger.
- **Their files live under `trial/<trial_run_id>/`** on the archive drive.
- **They never create portraits, candidates, packages or answers,** so they never use a portrait id, never reach the library, and the owner's examples never enter the rights log (D-13).

*Verify:* after a stubbed trial run, the portraits, candidates and packages are unchanged (F-28).

---

## 9. Project acceptance ("done when", from B2)

AC-01..AC-03 restate B2's checks for delivery by packages and the outbox poll (D-58, D-76). AC-07 is the local models' test (D-79).

| ID | Done when | Checked by |
|---|---|---|
| AC-01 | The teacher sync loads the active rows of `authors.csv`; a row with an unreadable or impossible date is reported with its row; a second sync changes nothing | F-02, F-31 |
| AC-02 | Every published portrait's record and package manifest validate against the package contract, with its files present and checked (all eight on the archive drive, or seven when no enhanced copy could be made; the five required ones always in the package); a record missing its licence is refused, naming the field | F-03, F-24, F-58, F-26 |
| AC-03 | The library stand-in takes every package (manifest present, checksums checked) and serves one decision and one request of each kind through the outbox. The next poll applies each once, and the next run then: handles the request first; skips a teacher whose slots are full; sets aside a turned-down photograph; publishes a swap. Live, the first packages reach the library's queue | F-05, F-45, F-26; F-47 |
| AC-04 | The owner's three examples are reproduced closely enough that the check passes them against the hand-made targets | F-29 (TRI-08) |
| AC-05 | The trial's board exists and the defaults are set from it, through Phase 6's milestone pull request, which the owner merges (the veto, D-74) | F-28, F-52, F-50 |
| AC-06 | Nothing reads the library's scans or reference shelf. Originals come only from the adopted sources (SRC-01), by the match rules of SRC-03 | F-06, F-09, F-10, F-34 |
| AC-07 | Each model step runs locally only after a side-by-side test against the cloud on about 30 portraits shows it compares well | F-28, F-60 |

**AC-07 · Local versus cloud, side by side** *fixed* · D-79 (the owner prefers local unless the cloud is "dramatically better"); method *proposed* · C
- **Before any portrait is delivered** (F-47), each model step runs both locally and in the cloud on the same set of about 30 portraits, drawn from the trial set (TRI-02):
  - the four checks (PIP-24): pre-check, same photograph, draft check, note kind (on sample notes);
  - the enhanced copy (the local chain against the cloud image model, PIP-25), each draft with BiRefNet's cut-out of its own copy (PIP-03; no route makes a generative cut-out).
- **Compared by code where it can:** for the checks, how often the two verdicts agree; for the enhanced copy, the draft check's scores, PIP-19's limits and the drift check, with each draft checked by a model of another family (PIP-09).
- **The local step is kept unless the cloud is clearly better:** the cloud's average draft-check score more than 10% higher, or the cloud passing at least 3 items that the local step fails. For a check, the local model must agree with the cloud on at least 27 of the 30. Disagreements are shown on a board like the trial's (TRI-05), for the owner's veto.
- **The result** sets each step's `models.steps.<step>.route` (`local` or `cloud`) in settings, by F-60's card, merged with Phase 6's milestone like the trial's (TRI-06). A step left on `cloud` needs `models.cloud.enabled` and `OPENROUTER_API_KEY`. Without the key, F-60 is parked and every step stays local.
- Spend comes from the `side_by_side` budget ($10, TRI-07); the results are kept apart like the trial's (TRI-09).

*Verify:* offline, the comparison runs on stubbed answers, with its verdict by this rule and its budget (F-28); *live*, on the workstation, and the routes set from its result (F-60).

---

## 10. PORT reconciliation table

Library-AI---Rev1's `brain/spec/portraits.md` says its `tool`-tagged lines are a 2026-10-17 snapshot, kept for history and not maintained there; where they differ, this repo is right. Its `core` lines govern the library.

**PORT-090 and PORT-091 will change in Rev1.** Both still describe the earlier design: the library pulls from the hosted tool's API with a scheduled sync and sends its decisions back (PORT-090), and the tool is the harness's proving project, a hosted app (PORT-091). Under D-74 and D-76, Rev1 is to change them to the push design: packages shipped by the workstation to the intake bucket under `portraits/`, which the library takes in, and an outbox endpoint the tool polls for decisions and requests. The request is in [../handoffs/library-api.md](../handoffs/library-api.md).

| PORT line | Summary | Requirement(s) here | Difference / question |
|---|---|---|---|
| PORT-001 … 006 | Style, likeness, one recipe, sources and match rules | STY-01..STY-05, SRC-01..SRC-03 | Here: the enhanced blend (D-18), Wellcome added (D-21), three portraits in three versions (D-25, D-26) |
| PORT-010 … 016 | The pipeline's steps, descreen, outline, check, files, failures, when it runs | PIP-01..PIP-23, RUN-02, RUN-08 | Here: the outline by code (D-49), local models (D-79), runs nightly on the workstation (D-75) |
| PORT-020 … 022 | Models per step | PIP-24, PIP-25, PIP-09 | Here: local models first, no outline model, RMBG-2.0 not used for its licence (D-79) |
| PORT-040 | The original's record | SRC-08, SRC-12 | Field names follow SRC-08 |
| PORT-070 | The trial and the owner's veto | TRI-01..TRI-09, AC-07 | Here: no harness digest; the veto is the owner's merge of Phase 6's milestone (D-74) |
| PORT-080, 081 | Costs and the first run's cap | RUN-04, TRI-07 | Here: $100 for the first pass, then $10 a night and $30 a month, for cloud calls only (D-54, D-79) |
| PORT-090 (hand-off; library side) | The library pulls from the tool's API and sends decisions | OUT-02, OUT-10, OUT-15, OUT-16 | Rev1 to change to packages and the outbox poll (D-76) |
| PORT-091 | The tool is the harness's proving project, a hosted app | RUN-01, RUN-13 | Rev1 to change: built by Claude, run on the workstation (D-74, D-75); gate G10 is for Rev1's chat to replace |
