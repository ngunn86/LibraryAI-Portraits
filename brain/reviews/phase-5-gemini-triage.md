# Triage: Gemini Neon's audit of Phase 5 (2026-12-12)

Neon's audit ([phase-5-gemini.md](phase-5-gemini.md), on `phase/5-pipeline` at `d01b825`) found **20 findings: 9 must-fix, 8 should-fix, 3 nits.** The conductor checked the headline ones before accepting: the CLI really has no live context (`main()` defaults to `not_built_ctx`, so every command fails outside the tests), `status` really reads only `kind = 'run'`, and `turns.py` really leaves out `enlarge`, which the workstation hand-off lists.

**All 20 are accepted** except two parts, marked below. No finding needs the owner: the live context (5.1) was a gap in the plan (no card owned it), and the rest follow the requirements as written. Choices are marked *claude*.

The fixes are built as **6 batches (D1–D6)** on `phase/5-pipeline`, so pull request #6 carries them: locked regression tests first, a builder, a fresh review and a second look at any fix commits, then the full suite before each merge.

| # | Sev | Finding | Batch | The fix (Claude's choices marked *claude*) |
|---|---|---|---|---|
| 5.1 | must | No live context: every command exits `not_built` outside the tests | D1 | `open_ctx()` in `context.py` builds the real context (settings, secrets, paths, clock, the `portraits` logger, the network client, the model client, the store, the database) and closes it after the command; `main()` uses it by default. **`status` and `doctor` open the database read-only, run no migration and create no folder**; `doctor` reports a missing database or secrets file as failed checks instead of crashing. A test runs `main(["status","--json"])` and `main(["doctor","--json"])` without a custom factory |
| 5.2 | must | Enriched (`dates_from = resolved_by_tool`) and refused-id (`ids_from = refused`) teachers break the package contract and hold the deliver cursor | D2 | `_teacher()` maps the database's words to the contract's: `resolved_by_tool` dates → `wikidata_and_loc`, `refused` ids → `none` |
| 5.3 | must | `status` can't see nightly runs | D6 | Read `kind IN ('run','nightly')` |
| 5.4 | must | An EXIF-rotated original fails publishing after every check passed | D2 | `portrait.py` reads the original's format and upright size the way `decode_image` does (EXIF orientation, the format list, the size limit); the original's bytes stay untouched |
| 5.5 | must | A malformed model answer marks the teacher done for 30 days | D3 | `ModelAnswerInvalid` skips the teacher like `ModelUnavailable` (in the run's model wrapper and after the job), so it stays due |
| 5.6 | must | Grouping copies asks `same_photo` with no `run_id` (a cloud call is refused; local time escapes the budget) | D5 | `gather_photographs(..., run_id=)` passes the run and teacher to `unclear_resolver`; `teacher.py` and `requests.py` pass them |
| 5.7 | must | Turn-taking: never yields mid-run, keeps its marker during a call pause and non-card steps, misses `enlarge`; the trial ignores the lock, stops and the card's time budget | D3 (run, nightly, turns), D4 (trial) | Add `enlarge`; the nightly holds the worker card only for its run step (sync, poll, deliver, backup and the rights log run without it, and still run when there's no turn); `checkpoint()` gives the card back and waits (`wait_for_turn`) when a call is on or a higher job holds it; the trial and side-by-side take the run lock (busy → 75), stop cleanly on SIGTERM, honour the call and the card's time budget, and write a partial result |
| 5.8 | must | Sources accept WebP, GIF and JPEG 2000 originals that downloading or publishing then refuses | D5 (`_extension`), D2 (LoC, portrait) | Recognise GIF and WebP when downloading; *claude:* **LoC's JPEG 2000 masters aren't used as originals** (the package contract has no `jp2`, and LoC offers JPEG or TIFF beside them); a JP2-only item is skipped as no usable file. Decoding JP2 (R2-3) stays for previews |
| 5.9 | must | The trial looks for the examples in the source checkout, so it fails when installed | D4 | Package the three examples and targets and read them through `importlib.resources` |
| 5.10 | should | Nightly reports show no packages; requests refused during the run are missing; a cap during a request job breaks the job's status | D3 | The deliver step records its packages on the session; refused requests join the report; a settled request job finishes cleanly |
| 5.11 | should | `try_link`: a failed pre-check is skipped, set-aside photographs are refused against PIP-12, and a stop between publishing and settling can seal a package missing its replacement or corrections | D5 (teacher, requests), D2 (package) | Honour a stored failed pre-check; allow set-aside photographs through `try_link` (PIP-12); pass the replacement and corrections into the draft before publishing; *and* the package step holds a portrait whose request isn't settled yet |
| 5.12 | should | Four preview decoders bypass the hardened decoder; one bad survey file stops a whole trial | D5 (helper, candidates, offers, requests), D4 (trial, side-by-side) | One preview helper in `imaging/io.py` on `decode_image`; the trial and side-by-side treat an unreadable item as that item's failure |
| 5.13 | should | A Commons file without `ObjectName` fails the contract after all the work | D2 | Fall back to the file name (cleaned); `_source()` never writes an empty title |
| 5.14 | should | `status.waiting`: refused-id teachers with dates hidden, resolved failures kept as stuck forever, delivered items listed as not made | D6 | As Neon suggests |
| 5.15 | should | `doctor` doesn't check the alternate draft-check model, and fails on a stale cursor (410) | D6 | Check the alternate when the edit fallback is on; on 410 ask once without `after` (read-only) |
| 5.16 | should | `approve` doesn't check the package names the portrait and a version actually sent | D6 | Check the portrait prefix and that the version is the newest sent; otherwise a conflict |
| 5.17 | should | `another_original` skips the set-aside join, tries only the first copy and ignores the date spread | D5 | Join set-aside matches, choose with `choose.py`, try copies as `teacher.py` does |
| 5.18 | nit | A portrait's `cost_usd` leaves out cloud pre-check and draft-check spend | D5 | Sum them |
| 5.19 | nit | Duplicated preview decoders and secret scrubbers | D5 (decoders) | Decoders: one helper (5.12). **Secret scrubbers: left for later** (three small copies, each tested) |
| 5.20 | nit | `app-calls.json`'s `run` says it makes packages | D6 | Reword: packages come from `deliver` (the nightly does both) |

## Batches

| Batch | Findings | Owns | Order |
|---|---|---|---|
| D1 | 5.1 | `context.py`, `cli/__main__.py`, `db/store.py` (a read-only open) | any time |
| D2 | 5.2, 5.4, 5.8 (LoC, portrait), 5.11 (package hold), 5.13 | `delivery/package.py`, `pipeline/portrait.py`, `sources/commons.py`, `sources/loc.py` | any time |
| D3 | 5.5, 5.7 (run, nightly, turns), 5.10 | `pipeline/run.py`, `pipeline/nightly.py`, `pipeline/turns.py`, `pipeline/jobs/teacher.py` | any time |
| D4 | 5.7 (trial), 5.9, 5.12 (trial) | `pipeline/trial.py`, `pipeline/trial_set.py`, `pipeline/side_by_side.py`, the packaged examples, `pyproject.toml` package-data | after D3 (turns) and D5 (the preview helper) |
| D5 | 5.6, 5.8 (`_extension`), 5.11 (teacher, requests), 5.12 (helper), 5.17, 5.18 | `sources/candidates.py`, `pipeline/teacher.py`, `pipeline/requests.py`, `pipeline/offers.py`, `imaging/io.py` (the preview helper) | any time |
| D6 | 5.3, 5.14, 5.15, 5.16, 5.20 | `control.py`, `doctor.py`, `delivery/outbox.py`, `cli/schemas/app-calls.json` | any time |

## How it went

All six batches are merged into `phase/5-pipeline` (2026-12-12), so milestone PR #6 carries them. Each batch went through Rev1's steps: tests first by a fresh test author, a fresh builder, a fresh reviewer (and a second reviewer on any fix commits), then the full suite in a clean venv before the merge.

| Batch | Merge | Review | Full suite at the merge |
|---|---|---|---|
| D6 | `3afa8ef` | signed off (nits below) | 2,394 passed |
| D1 | `98a773f` | one should-fix (an unreadable secrets file was reported as a missing cloud key), fixed in `dd58b81`, second look signed off | passed |
| D3 | `77906e7` | one should-fix (the models wrapper skipped a teacher on the first malformed answer, before the retry), fixed in `7a3418f` with `--until` rechecked after a wait; second look signed off | passed |
| D2 | `197b7a0` | one should-fix (an MPO photograph, a JPEG with a preview inside, was refused) plus nits, fixed in `811e8d1` (MPO taken as JPEG, the size limit checked before EXIF, a `.jp2` IIIF entry fetched as its JPEG preview); second look signed off | passed |
| D5 | `a7fe296` | signed off (nits below) | 2,497 passed |
| D4 | `16a5aa8` | signed off (nits below) | **2,510 passed** |

**What the tests and reviews caught along the way:**
- Four batches stopped on a locked test that the finding made wrong (D2, D3, D4, D6). Each was ruled on, the test's own author changed it, and the builder carried on. The rulings are in [../rulings.md](../rulings.md), under "Phase 5 audit rulings".
- **F-13's memory test was measuring the wrong thing.** It read 1.78 GB in the full suite and 0.42 GB alone, because on Linux a child process's peak-memory figure (`ru_maxrss`) carries over the parent's peak across exec. It passed before only because the suite's peak stayed under the limit; D5's tests pushed it over. The fixture now reads the child's own peak (`VmHWM`), with the 1.5 GB limit unchanged (ruling; gotcha in [../gotchas/testing.md](../gotchas/testing.md)).

**Left for later (none blocks Phase 6):**
- Secret scrubbers: three small copies, each tested (5.19).
- `ModelUnavailable` has the same early-skip pattern D3 fixed for malformed answers: a teacher is skipped when the model server is down, and stays due, so it is retried the next night.
- A request left `working` after an unexpected crash is never put back in the queue, so its package stays held. `status` lists it as a stuck job, so the owner sees it.
- `status` with no database yet gives a general error rather than a named one.
- Review nits: a public `night_window` in the ledger (the trial imports the private one); a stop check before each trial item's download; a retried request's draft cost leaves out its stored pre-check; a failed `try_link` overwrites a set-aside reason; `status` loads done jobs into Python to filter them; `doctor` names the alternate model for the cloud family too.
