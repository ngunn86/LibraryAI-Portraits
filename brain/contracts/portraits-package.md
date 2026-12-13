# Delivery packages and the decisions outbox, in plain words

**Status: draft 1 (2026-12-09), proposed.** Two contracts carry portraits to Library-AI Rev1 and its decisions back (D-76):

| Way | Contract string | Machine contract | Requirement |
|---|---|---|---|
| Portraits **to** the library | `nexus portraits package 1` (and `nexus portraits answer 1`) | [portraits-package.schema.json](portraits-package.schema.json), [sample](portraits-package.sample.json) | OUT-15 |
| Decisions and requests **back** | `nexus portraits outbox 1` | [portraits-outbox.schema.json](portraits-outbox.schema.json), [sample](portraits-outbox.sample.json) | OUT-16 |

[check_contracts.py](check_contracts.py) checks both offline. The package is modelled on library-pipeline's book package (its `contracts/package.schema.json`, draft 1, 2026-12-08), so the library takes portraits in the way it takes books.

## The picture

```
the tool                              the workstation                 Cloudflare R2                 Library-AI Rev1
/archive/portraits/Outgoing/  ──ship account──►  intake bucket, portraits/  ──reads──►  approval queue (PORT-060)
                                                                                                   │
the tool  ◄──────────── GET /api/v2/portraits/outbox?after=<cursor>  (portraits key) ──────────────┘
```

- **Only outgoing connections.** The workstation sends packages out and asks for decisions; the library never reaches the workstation.
- **The tool never uploads.** It writes packages on the archive drive; the workstation's ship account copies them (the same job that ships the books).
- **Nothing goes live by itself.** Every portrait waits in the library's queue for an admin.

## 1. The package

### The folder

```
/archive/portraits/Outgoing/
  charles-fillmore/
    charles-fillmore-1-v1/               <portrait_id>-v<N>: N = 1, 2, … counts re-issues of the same portrait
      original.tif                       the original, byte for byte as downloaded
      original-view.png                  its viewing copy, at most 1,600 px (OUT-05)
      white-1000.png  white-500.png      the white version (the master) and its small copy
      bw-1000.png     bw-500.png         the black-and-white version and its small copy
      cutout-1000.png cutout-500.png     the cut-out photo and its small copy (STY-10, D-85)
      enhanced.png                       the enhanced copy (missing only when it couldn't be made)
      mask.png                           the cut-out mask
      manifest.json                      written LAST: a folder without it isn't finished
  _answers/
    lib-out-000188.json                  the tool's answer to one outbox item
```

- **Required files:** the original and the four versions. The viewing copy, the cut-out photo (added 2026-12-12, D-85: optional roles `cutout-1000` and `cutout-500`, which the tool always includes), the enhanced copy and the mask come as OUT-11 lists them.
- **In the intake bucket** the same layout sits under `portraits/`: `portraits/<teacher_id>/<portrait_id>-v<N>/…` and `portraits/_answers/<item_id>.json`. The underscore can't start a teacher slug, so the two never collide.
- **Write order:** the files, then `manifest.json` (a temporary name, then renamed). The ship account copies files first and manifests last, and never overwrites.

### What the manifest holds

- `contract`, `package` (the folder's name), `made`.
- `supersedes`: the previous version's folder of the **same portrait** that this one re-issues (for example a corrected credit; the files may be the same), or null for `v1`. A remake is never a re-issue: it gets a new portrait id.
- `request_id`: the outbox item this portrait answers (a `try_again`, `another_original` or `try_link`), or null when the tool made it on its own run.
- `teacher`: `teacher_id` (the slug from `authors.csv`, the shared identity, DATA-011), the name exactly as the list has it, born, died, `wikidata_qid`, `lcnaf_id`, and where those came from (`ids_from`, `dates_from`).
- `portrait`:
  - `portrait_id` (`<teacher_id>-<n>`, never reused) and `photograph_id` (shared by every copy of one photograph);
  - `replaces`: set when it's **offered in place of an approved portrait**. The approved one stays until the library approves this one; that approval is the swap (PIP-17, D-61);
  - `replaces_waiting`: set when it **takes over from a portrait still waiting** in the queue (a remake, or a better copy; OUT-07). The library withdraws that queue item at once. Never set together with `replaces`;
  - the approximate date and the best-known flag (PIP-16, PIP-18), with where each came from (`library` when the library's correction is carried forward);
  - `created`, `recipe_version`, `recipe_hash`, `attempt`, `enhanced_used`;
  - `made_with`: the enhance route (`local_chain`, `edit_fallback`, `cloud_edit` or `none`), the model per step, and the cloud cost (0 when all ran locally; PIP-24, PIP-25);
  - `check`: always `passed` (only passed drafts become packages), with the check's notes for the queue.
- `source`: the original's record (SRC-08): where it came from, its links, title, creator, date, licence (as written, as a machine word in `licence_kind`, its link and tier), the credit line, and how the match was made.
- `files`: each file's `name`, `role`, `sha256`, `bytes`, format and size, and its own `licence`, `licence_kind`, `licence_url` and `credit` (SRC-11, D-48).

**Status and the main portrait are not in the package.** The library owns them: every new package arrives as a waiting draft, and the library decides.

### The rules the check adds to the schema

- `package` is `<portrait_id>-v<N>`. Not a file's hash: a re-issue with a corrected record can keep the same files.
- Every portrait id named belongs to the same teacher. `v1` supersedes nothing; `v<N>` from 2 on supersedes `<portrait_id>-v<N-1>`.
- One file per role. The original's files carry the source's own licence and credit; every adaptation's credit ends "adapted from: <the original's credit>".
- `enhanced.png` is there exactly when the enhance route isn't `none`.

### What the library does with a package (proposed for Rev1)

1. Lists `portraits/*/*/manifest.json` it hasn't taken, oldest `made` first.
2. Checks the manifest against the schema, then every file against its size and SHA-256. A package that fails waits for the next pass if a file is missing, or is refused by name in the daily email if it's invalid.
3. Matches the teacher by `teacher_id` (DATA-011). An unmatched teacher or a missing licence is refused by name, as PORT-090 already says.
4. Copies the files into its own bucket and makes a queue item (PORT-060). With `replaces_waiting`, it withdraws the old queue item; with `replaces`, the queue item is a swap; with `request_id`, it closes that request.
5. A package naming a portrait it hasn't taken yet waits for the next pass.

The intake bucket deletes packages after 60 days, by its own rule, as for the books.

## 2. The answer

When a library request ends, or a decision can't apply, the tool writes `Outgoing/_answers/<item_id>.json` (`nexus portraits answer 1`, in the package schema's `$defs/answer`):

| `outcome` | When | Carries |
|---|---|---|
| `done` | A request produced a new portrait | `result_portrait_id`; the portrait comes as its own package, whose `request_id` names the same item |
| `refused` | A request produced nothing | `refused_reason`: `crop_note`, `outline_note`, `licence_refused`, `licence_held`, `precheck_failed`, `draft_failed`, `no_candidates`, `cap_reached` (IN-06), or `bad_link` (a `try_link` outside the accepted forms, SRC-04) |
| `conflict` | An item couldn't apply in the portrait's state as the tool has it (for example `approve` on a replaced portrait) | nothing changed; `message` says why |

Decisions that apply need no answer.

## 3. The outbox

`GET /api/v2/portraits/outbox?after=<cursor>&limit=<1..500>` (default 100), on the library's API host.

- **The key:** one portraits key, made by the site owner in Rev1's Keys screen and placed by the owner in `/etc/portraits/env` (O-11). Sent as `Authorization: Bearer <key>`. Stored only as a hash and shown once; can be switched off or replaced. It's allowed this one route and refused everywhere else; every other key is refused here (`out_of_scope`, 403).
- **The answer:** `{contract, items, next_cursor, more}`. Items are **oldest first**, **append-only** and never edited: a changed mind is a new item.
- **Each item:** `id` (made by the library, unique for ever), `cursor`, `at`, `kind`, `teacher_id`, `portrait_id`, `by` (a label, never an email), and by kind:

| `kind` | Needs | What the tool does |
|---|---|---|
| `approve` | `package` (the one the admin saw) | Marks it approved. If its package set `replaces`, the swap: the old one becomes replaced, and `main` passes to the new one if the old one was main |
| `turn_down` | `reason`: `not_this_teacher`, `do_not_use`, `quality` or `other` | Marks it turned down and sets the photograph aside. The first two stop the photograph for good; the other two allow one clearly better copy later (PIP-17). Turning down the main portrait clears `main` |
| `set_main` | — | An approved portrait becomes the teacher's main one |
| `correct` | `field` (`approx_date` or `best_known`) and `value` (a year or null; true or false) | Keeps the library's value; never overwritten by a later run (PIP-18) |
| `try_again` | `portrait_id`; `note` | A new draft from the same original, guided by the note (IN-06). On a waiting portrait it takes over (`replaces_waiting`); on an approved one it's offered with `replaces`. A crop or outline note is answered `refused` |
| `another_original` | `portrait_id` | The portrait becomes turned down (reason `other`) and the slot is filled from the next photograph |
| `try_link` | `link`; `portrait_id` may be null | Tries the pasted link as the owner's match (SRC-04) |

- **Applied once** (IN-08): the tool records each item's id when it applies it; an id seen again changes nothing.
- **The cursor:** the tool stores `next_cursor` once every item in the page is applied, and sends it as `after` next time; `more: true` means ask again at once. With no `after`, the library answers from the oldest item it keeps. It keeps items **at least 90 days**; an older cursor answers 410 `cursor_too_old`, and the tool asks again without `after`, skipping ids it already applied.
- **Errors** use Rev1's `Error` shape: `key_off` 401, `out_of_scope` 403, `invalid` 400, `cursor_too_old` 410, `rate_limited` 429 with `Retry-After`.
- **How often** (*proposed*): at the start of every run and at least hourly while the workstation is up (RUN-08); a few requests an hour.

## Rev1's words and the tool's

The tool's names are kept; Rev1 maps them on intake.

| The tool (package, outbox) | Rev1 (PORT-041, PORT-060, PORT-061, `api.openapi.json`) |
|---|---|
| `teacher.teacher_id` | the person, matched by the shared teacher id (DATA-011) to `person_id` |
| a new package (no status) / `approved` / `turned_down` / `replaced` | `status`: `draft` / `approved` / `turned_down` / `replaced` |
| `set_main` (the library owns it) | `is_main` |
| `source.source`: `commons`, `loc`, `wellcome` | `wikimedia_commons`, `library_of_congress` (Rev1 has no Wellcome yet) |
| `source.matched_by`: `wikidata_p18`, `commons_p180`, `lcnaf_id` / `name_dates` / `owner_link` | `authority_id` / `name_and_dates` / `owner` |
| `source.credit`, `files[].credit` | `credit_line` |
| `source.licence_kind`: `public_domain`, `cc0`, `no_known_restrictions`, `cc_by`, `cc_by_sa` | `licence`: `public_domain` (for both public domain and no known restrictions), `cc0`, `cc_by`, `cc_by_sa` |
| `source.licence_url` | `licence_link` |
| `files[]` by `role` | "the three versions' files" and the original |
| `portrait.recipe_version`, `recipe_hash`, `made_with.models`, `check`, `attempt`, `made_with.cost_usd` | `recipe_version`, `settings`, `models`, `check_result`, `attempt`, `cost` |
| outbox `another_original`, `try_link`, `turn_down` | Rev1's request kinds `find_another` and `replace`, and the people screen's Remove |
| outbox item `id` | Rev1's `request_id` / decision id |
