# Triage: Gemini Neon's round 2 audit of Phases 1–4 (2026-12-12)

Neon's second audit ([phases-1-4-round2.md](phases-1-4-round2.md), on `main` at `558a341`) checked the first round's fixes and looked for new problems. It found **29 of 33 first-round findings closed**, and four still open, which it folded into **18 new findings: 6 must-fix, 9 should-fix and 3 nits.**

**All 18 are accepted.** The conductor checked the licence ones before accepting: the two LoC advisory arrays are refused today, and "Public domain in Canada; copyrighted in the US", "Under copyright in the US. Public domain in Europe.", "Public domain. Permission required for commercial use." and "Public domain in France" all come out tier 1. Pillow in the build venv reads JPEG 2000. No finding needs the owner: the two that touch behaviour (R2-6, R2-15) are settled by the requirements as written, and the choices below are marked *claude*.

The fixes are built as **7 batches (C1–C7)**, like the first round's: locked regression tests first, a builder, a fresh review and a second look at any fix commits, then the full suite before each merge. They gather on **`fixes-round-2`**, branched from `main`, which becomes one pull request into `main`.

| # | Sev | Finding | Batch | The fix (Claude's choices marked *claude*) |
|---|---|---|---|---|
| R2-1 | must | Licence free text still false-accepts copyright, permission and non-US public-domain statements (SRC-02) | C1 | Refuse `copyrighted`, `under copyright`, `©`, `permission`, `prohibit…`, `editorial`, `educational`, `trademark`, `patent` anywhere in a statement; free-text "public domain" passes only in known clean forms (plain, the PD mark, "in the United States", "worldwide", the safe tokens), anything else or another country refused (*claude*: refusing too much is the safe side) |
| R2-2 | must | Multi-entry LoC `rights_advisory` arrays (the phrase, then LoC's pointer or no-renewal note) refused (SRC-02, SRC-03) | C1 | For LoC, when one entry starts with "No known restrictions on publication", put it first and judge the entries joined; companions pass only as the allowed pointer or note; boilerplate alone stays refused |
| R2-3 | must | `decode_image` refuses JPEG 2000 and GIF, which the LoC and Commons adapters pick (PIP-22, SRC-05) | C3 | Add `GIF` and `JPEG2000` to `imaging/io.py`'s formats (raster codecs in Pillow), with decode tests; a test that every format an adapter can pick decodes (*claude*: keep the adapters' lists, so the large JP2 masters stay usable) |
| R2-4 | must | Model and ComfyUI images bypass `decode_image` and can poison the step cache (PIP-22, PIP-13, RUN-03) | C5 (client), C6 (route) | The cloud answer goes through `decode_image` (alpha composited, clean 8-bit PNG); a bad image is no answer, so try 2 runs and nothing is cached; `route.py` decodes ComfyUI's bytes before caching them |
| R2-5 | must | `backup_db` writes `0600` (B1b regression); new archive folders follow the umask (RUN-16, OUT-12, D-80) | C4 | `chmod 0640` before the rename; new folders under the archive made `0750`; tests |
| R2-6 | must | `route.py` turns `CapReached` into an ordinary "no fresh copy" (RUN-04) | C6 | *claude* (Neon's preferred option): `CapReached` propagates like `TimeBudgetReached`, so Phase 5 stops the run cleanly; F-19's cloud test changes by ruling |
| R2-7 | should | Empty cut-out crashes `tone_to_coverage` before the limits check (PIP-06, PIP-19) | C3 | Fall back to the whole picture's tones, so `check_cutout_limits` reports the empty cut-out |
| R2-8 | should | Degenerate geometry and extreme aspect ratios crash crop, face, same-photo, ops and YuNet (PIP-04, PIP-20, PIP-23) | C3 | `ValueError` for zero eye–mouth distance and an empty crop; sizes clamped to at least 1 px; YuNet takes the first three channels |
| R2-9 | should | `model_image` drops alpha without compositing (PIP-22) | C3 (io), C6 (draft check) | Composite onto white before encoding; the draft check passes the picture with its alpha |
| R2-10 | should | A CC candidate whose credit can't be built stays tier 2 (counted by the survey); the rights log keeps a stale credit (SRC-08, SRC-11, SRC-14) | C2 (adapters), C4 (log) | Build the credit before fetching previews or `info.json`; on `ValueError` the verdict becomes refused with its reason; `credit` joins the log's judgement fields, and a refusal for missing fields clears the licence fields and the credit |
| R2-11 | should | Pre-send errors booked as cloud spend; ComfyUI caches keyed on the workflow's file name (RUN-04, RUN-03, PIP-25) | C5 (client), C6 (route) | `NoRecordingError` re-raised at once; local errors before sending (`TypeError`, `ValueError` from encoding, `InvalidURL`, `UnsupportedProtocol`) neither booked nor retried; cache keys carry the workflow's SHA-256 (12 characters) |
| R2-12 | should | Check-then-write in `rights_log.record_original` and `sync_teachers` without `BEGIN IMMEDIATE` (SRC-12, IN-12) | C4 | A shared helper in `db/store.py` that opens `BEGIN IMMEDIATE` unless the caller already holds a transaction; both use it |
| R2-13 | should | Startup URL checks disagree with the client; `_Pacer` leaks its slot on interrupt; Wellcome `_info_size` crashes on a 200 HTML page (SRC-01, IN-10, SRC-09) | C7 (config, pacer), C5 (models client), C2 (Wellcome) | One URL check in `net/client.py`, used by `config.py` and `models/client.py`; `library.api_base` refuses loopback; the pacer releases on any exception; `_info_size` returns no size on a non-JSON or CAPTCHA page |
| R2-14 | should | CLI load error unscrubbed; redirect drops only `Authorization`; cache store misses header secrets; fixed cache temp name (IN-11, RUN-10, SRC-09) | C7 | Scrub; drop every header in `_DROPPED_HEADERS`; scrub header secrets too; `mkstemp` and `os.replace` |
| R2-15 | should | `compare_with_target` ignores the score; a library `try_again` note can't reach the local edit route when the cloud is off (PIP-09, TRI-08, IN-06, PIP-10) | C6 | Pass means `pass` and a score of 4 or more, stated in `compare.md`; *claude*: a remake carrying a library note (`opts.note`) may use `edit_fallback` again, with the note and the attempt's seed, even if the last copy came from it; automatic remakes (no note) keep moving on |
| R2-16 | nit | Stale suggestion survives a refused Q-id; a half-known date isn't completed (IN-13, SRC-06a) | C4 | Clear the suggestion when refused; fill whichever year is missing |
| R2-17 | nit | The workstation hand-off lists `query.wikidata.org` and misses `loc.gov` (SRC-01) | conductor | Fixed in the hand-off with this triage |
| R2-18 | nit | `find_refusal` scans the candidates table (SRC-12) | C4 | Look up by `candidate_id` |

## Batches

| Batch | Findings | Owns | Order |
|---|---|---|---|
| C1 | R2-1, R2-2 | `sources/licences.py` | first of the sources |
| C2 | R2-10 (adapters), R2-13 (Wellcome) | `sources/commons.py`, `sources/loc.py`, `sources/wellcome.py` | after C1 |
| C3 | R2-3, R2-7, R2-8, R2-9 (io) | `imaging/io.py`, `tone.py`, `crop.py`, `face.py`, `same_photo.py`, `ops.py`, `yunet.py` | any time |
| C4 | R2-5, R2-10 (log), R2-12, R2-16, R2-18 | `db/store.py`, `files.py`, `sources/rights_log.py`, `teachers/sync.py`, `teachers/enrich.py` | any time |
| C5 | R2-4 (client), R2-11 (client), R2-13 (models URL) | `models/client.py` | after C7 (uses its URL check) |
| C6 | R2-4 (route), R2-6, R2-9 (draft check), R2-11 (cache key), R2-15 | `restore/route.py`, `restore/edit_fallback.py`, `models/draft_check.py`, `models/prompts/compare.md` | after C5 |
| C7 | R2-13 (config, pacer), R2-14 | `config.py`, `net/client.py`, `cli/__main__.py` | any time |

## How it went

All 7 batches are merged into `fixes-round-2` (2026-12-12), each with locked regression tests that failed first for their finding's reason, a builder, a fresh review, a second look at any fix commits, and the full suite before the merge.

| Batch | Review | Merge | Full suite |
|---|---|---|---|
| C3 imaging | signed off | ceadd9a | 1,709 passed |
| C4 database, rights log, teachers | signed off | b23b1b2 | 1,741 |
| C1 licences | one should-fix (CC statements still took any trailing text: "CC BY 4.0 Ⓒ 1950", "CC BY 3.0 (news use only)"), fixed: CC only in full known forms, text normalised (NFKC), other alphabets refused; second look signed off | a8538b2 | 1,891 |
| C7 network, settings, CLI | one must-fix (a refused endpoint's message lost its address), fixed, second look signed off | 86ce911 | 1,933 |
| C2 source adapters | signed off | 1d188b7 | 1,948 |
| C6 routes and checks | signed off | 28266c0 | 1,965 |
| C5 models client | one must-fix (a non-ASCII header error was booked as spend and retried), fixed, second look signed off | 5cc111d | **2,003 passed** |

Six locked tests changed by ruling, each because the accepted fix replaced the behaviour it pinned (see [../rulings.md](../rulings.md), round 2).

**What it taught:**
- **Licence text needs an allowlist on every path,** not just the one a finding names: round 1 closed LoC's tail, round 2 the public-domain free text, and C1's own review found the CC path still open. All three now accept only known forms.
- **"Error before sending" has to be exact.** Twice (B4a, C5) a broad exception class made the client book spend for a request never sent, or book nothing for one that was. The rule now: only `JSONDecodeError` and `UnicodeDecodeError` after a response count as sent.
- **Test authors find the contradictions early:** six locked tests that pinned old behaviour were named before any builder started, so each ruling was made once.

**Left for later** (nits; none blocks the merge):
- "CC BY 4.0 ™" passes (™ normalises to "TM", which fits the port-code slot); a list of real port codes would close it.
- `write_transaction` commits outside its `try`, so a failed commit would leave the lock held (unlikely in WAL mode).
- A Commons or Wellcome candidate refused for its credit keeps `licence_url` as evidence (the log clears the licence fields).
- One builder unit test (F-19's workflow-key edge) now covers the unreadable-file branch rather than a rename.
- Phase 5 duties, written into F-25's card: stop cleanly on `CapReached`; treat an unusable photograph's errors per photo; set `runs.started`.
