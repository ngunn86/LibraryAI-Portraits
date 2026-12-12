# Round 2 Audit: Phases 1–4 on `main`

**Audited:** `main` at `558a341` (`Merge planning/milestones-merged`), covering Phases 1–4, all 14 Round 1 fix batches (`B1a`–`B4c`), and `F-62`.
**Inputs read:** `CLAUDE.md`, `brain/spec/requirements.md`, `brain/spec/sources.md`, `brain/plan/features.md` (Phase 1–4 cards), `brain/decisions.md`, `brain/rulings.md`, `brain/handoffs/workstation.md`, `brain/reviews/phases-1-4-gemini.md`, and `brain/reviews/phases-1-4-gemini-triage.md`.

## Summary

- **Round 1 fix verification (`1.1`–`4.9` + `F-62`):** **29 of 33 findings plus `F-62` are cleanly closed** (including the two items partially declined or deferred by triage). **Four items remain incomplete or introduced a regression** (`1.9`, `2.3`, `2.4`, `3.1`) and are tracked in Part 2 alongside new Round 2 findings.
- **Round 2 findings:** **6 `must-fix`**, **9 `should-fix`**, and **3 `nit`** (18 total). Items already accepted in `brain/reviews/phases-1-4-gemini-triage.md` under *"Left for later"* are not repeated.
- **Highest-priority risks before Phase 5:**
  1. `licences.py` still false-accepts copyrighted, permission-required, and foreign-only public-domain statements (`R2-1`), and its per-element LoC check now false-refuses real multi-entry Library of Congress `rights_advisory` records (`R2-2`).
  2. `imaging/io.py` blocks `JPEG2000` (`jp2`) and `GIF` files that `sources/loc.py` and `sources/commons.py` explicitly pick as candidates (`R2-3`).
  3. Untrusted model/ComfyUI output images bypass `decode_image` hardening and can poison `step_cache` with corrupt bytes (`R2-4`).
  4. `db/store.py:backup_db` writes `/archive/portraits/System/portraits.db` with mode `0600` (a regression from `1.9`/`B1b`), blocking group-based backups (`R2-5`).
  5. `restore/route.py` catches `CapReached`, masking spend-cap stops (`RUN-04`) as ordinary `"no fresh copy"` failures (`R2-6`, requires a ruling if changing locked `test_f19_cloud.py`).

---

## Part 1: Verification of Round 1 Fixes

| # | Round 1 finding | Status on `main` (`558a341`) | Evidence / notes |
|---|---|---|---|
| 1.1 | Archive files `0600` | **Closed** | `src/portraits/files.py:24, 217` sets `FILE_MODE = 0o640` before `os.replace`. (See `R2-5` for newly created directory umask note.) |
| 1.2 | `System/reports/` refused | **Closed** | `src/portraits/files.py:125-127, 144-145` adds `report_path()` and `_parse` case. |
| 1.3 | Queue fencing & `BEGIN IMMEDIATE` in transaction | **Closed (per triage)** | `src/portraits/db/queue.py:14-23` rejects open transactions before `BEGIN IMMEDIATE`. `worker=` stays optional per triage ruling. |
| 1.4 | Secrets mode, `paths.env_file`, non-UTF-8 | **Closed** | `src/portraits/config.py:377, 384-386, 472-473, 744-746`. |
| 1.5 | Endpoint URLs & family pairs | **Closed (with residual → `R2-13`)** | Family pairs closed (`config.py:708-723`). URL validation uses `urlsplit` and still disagrees with `net/client.py` (`R2-13`). |
| 1.6 | `check_same_thread`, `migrate` race, WAL retry | **Closed** | `src/portraits/db/store.py:26, 34, 38, 49-66, 78-87, 116`. |
| 1.7 | Offline guard (loopback, collection env, subprocess) | **Closed** | `tests/conftest.py:26, 104-158`. |
| 1.8 | `F-53` reran whole suite | **Closed** | `tests/acceptance/test_f53_no_secrets.py:41-50, 109`. |
| 1.9 | CLI scrub, contract `.resolve()`, `backup_db` temp name | **Regression → `R2-5`, `R2-14`** | Contract path closed (`delivery/contract.py:199`). `backup_db` (`db/store.py:131-141`) switched to `mkstemp` without `chmod 0o640` (`R2-5`); CLI `load_error` path misses `_scrub` (`R2-14`). |
| 2.1 | Allowlist bypasses (`trust_env`, `httpx.URL`, ports, loopback redirects) | **Closed** | `src/portraits/net/client.py:184-211, 452-456, 529`. |
| 2.2 | `thumb.wikimedia.org`, `redirects=1`, `NonFree`/`Restrictions` | **Closed** | `config.py:105`, `net/client.py:42`, `sources/registered/commons.py:14`, `sources/commons.py:153, 170, 208-211, 274-281`. |
| 2.3 | Licence false-accepts & LoC advisories | **Partially closed + regression → `R2-1`, `R2-2`** | `PD-*` tokens and single-string LoC tails are much tighter, but free-text copyrighted / permission / non-US PD phrases still pass (`R2-1`), and multi-element LoC `rights_advisory` arrays with boilerplate/no-renewal as element 2 are now false-refused (`R2-2`). |
| 2.4 | CC BY / BY-SA credits without links | **Partially closed → `R2-10`** | `sources/credits.py:53-59` refuses missing links, but all three source adapters catch `ValueError` and leave `verdict="tier2"` (counted in `survey.py`), and `rights_log.py` keeps stale `credit` on later refusal. |
| 2.5 | LoC headings & IIIF, Wellcome `max`/`accessConditions`/410, LCNAF | **Closed** | `sources/loc.py:156, 269-279`, `sources/wellcome.py:75, 218-227, 244, 290-297`, `sources/loc_names.py:44-45, 74, 85`. |
| 2.6 | Sync/enrich state (4 cases) | **Closed** | `teachers/sync.py:134-137, 257, 278`, `teachers/enrich.py:94-98, 224-237`, `pipeline/survey.py:55-56`. (Minor residual in `R2-16`.) |
| 2.7 | Shared photos overwriting first teacher's match provenance | **Closed** | `sources/rights_log.py:206-210`. |
| 2.8 | `fetch_person` fetching works unnecessarily | **Closed** | `sources/wikidata.py:65-71` (`include_works=False` default). |
| 2.9 | `get_json` CAPTCHA; survey `utc_iso` | **Closed** | `net/client.py:386-393`, `pipeline/survey.py:143`. (Wellcome `_info_size` still bypasses `get_json`; see `R2-13`.) |
| 3.1 | EXIF, Pillow formats/bomb limit, `model_image` alpha, `grey` | **Regression + residual → `R2-3`, `R2-9`** | EXIF, bomb limit, and `grey` are closed (`imaging/io.py:65-90, 102, 148-152`). Dropping `GIF`/`JPEG2000` from `FORMATS` broke `loc.py`/`commons.py` candidates (`R2-3`), and `model_image` drops alpha without compositing (`R2-9`). |
| 3.2 | YuNet packaging & active settings | **Closed** | `imaging/yunet.py:35-42`, `pyproject.toml:37`, `src/portraits/models/face_detection_yunet_2023mar.onnx`. |
| 3.3 | ONNX checksums, CPU threads, BiRefNet output | **Closed** | `restore/upscale.py:34-57, 84-88`, `restore/matte.py:23, 35-37`. |
| 3.4 | NaN drift, empty inset box, refused `enhanced` | **Closed** | `imaging/align.py:147-149`, `restore/chain.py:266, 283, 292`, `imaging/recipe.py:95`. |
| 3.5 | Duplicate helpers in `same_photo.py` | **Closed (per triage)** | `imaging/same_photo.py:68, 74` delegates to `imaging/io.py` and `imaging/ops.py`; upscale benchmark deferred to `F-27`. |
| 4.1 | Green-background prompt | **Closed** | `models/prompts/enhance.md` (`v2`, natural background), `restore/route.py:32`, `restore/cloud_edit.py:8`. |
| 4.2 | ComfyUI time check & CPU vs GPU time ledger | **Closed** | `restore/route.py:37, 148-151, 217-227, 276-277, 290-291, 358-360, 426, 437`, `models/ledger.py:235`. |
| 4.3 | Timeouts, retries, cost totals, bad costs, night window | **Closed** | `net/client.py:34, 214-216`, `models/client.py:200-210, 234-255, 558-647`, `models/ledger.py:126-143, 168-175, 236-245`. (Pre-send `_maybe_processed` bug in `R2-11`.) |
| 4.4 | Cloud draft-check family switch & packaged targets | **Closed** | `models/draft_check.py:39-40, 156-164, 195-199`, `models/client.py:102, 436`, `pyproject.toml:37`, `src/portraits/models/targets/*.png`. |
| 4.5 | Anthropic strict schema bounds | **Closed** | `models/client.py:53-66, 213-231, 335`. |
| 4.6 | Remake `previous_route`, NaN drift, cache key scope | **Closed** | `restore/route.py:53, 371, 502, 540-552, 558-583`. (See `R2-11` for workflow hash and `R2-15` for `try_again` notes.) |
| 4.7 | Pre-check box, caption names, score vs pass, compare family | **Closed** | `models/precheck.py:127-140, 179-180, 194-195`, `models/draft_check.py:37, 205-208, 267-294`. (See `R2-15` for `compare_with_target` score threshold.) |
| 4.8 | Same-photo cache key model/route | **Closed** | `models/same_photo_check.py:75-91`. |
| 4.9 | ComfyUI interrupt/delete, unique upload name, partial history | **Closed** | `restore/edit_fallback.py:53-69, 93, 98, 109, 114`. |
| F-62 | `run_id` on same-photo/note-kind, trial budget on compare, F-04 flake | **Closed** | `models/same_photo_check.py:105, 123-124`, `models/note_kind.py:54, 69-70`, `models/draft_check.py:272-274`, `db/store.py:49-66, 78-87`. |

---

## Part 2: Round 2 Findings

### Must-fix

#### R2-1 · `licences.py` still false-accepts copyrighted, permission-required, and non-US-only public-domain statements
- **Severity:** `must-fix`
- **Area & requirements:** Rights and licences (`SRC-02`) — reopens Round 1 `2.3`
- **Files & lines:** `src/portraits/sources/licences.py:74-75, 169-231`
- **Problem:** `_refusal()` checks only `\bin copyright\b` (missing `"copyrighted"`, `"under copyright"`, `"©"`, `"permission"`, `"prohibited"`, `"editorial"`, `"educational"`), and `_negated()` splits statements on `;` and `. ` so copyright/permission notices in a neighbouring clause never trip negation. In addition, line 229 accepts any free-text match of `\bpublic domain\b` regardless of jurisdiction, admitting works that are public domain only outside the United States (where New Thought Nexus publishes).
- **Concrete failing cases** (all currently return `tier1` or `tier2` instead of `refused`):
  - `"Public domain in Canada; copyrighted in the US"` → clause 1 has no negation, clause 2 says `"copyrighted"` (not `"in copyright"`) → **`tier1` (`public_domain`)**.
  - `"Under copyright in the US. Public domain in Europe."` → `"under copyright"` misses `\bin copyright\b` → **`tier1` (`public_domain`)**.
  - `"Public domain. Permission required for commercial use."` → **`tier1` (`public_domain`)**.
  - `"CC BY 4.0; © 1950 Estate of Author"` and `"CC BY 3.0 (editorial use only)"` → **`tier2` (`cc_by`)**.
  - `"Public domain in France"` → **`tier1` (`public_domain`)**.
- **Suggested fix:**
  1. Expand `_refusal()` to refuse `\bcopyrighted\b`, `\bunder copyright\b`, `©` (checked against `lowered` before `_normalise` strips punctuation), `\bpermission\b`, `\bprohibit\w*\b`, `\beditorial\b`, `\beducational\b`, `\btrademark\b`, and `\bpatent\b` across the full statement.
  2. Apply the same allowlist principle B2b's second review adopted for LoC advisories to free-text `"public domain"` statements: accept only known clean forms (e.g. `"public domain"`, `"public domain mark"`, `"public domain mark 1.0"`, `"public domain in the united states"`, `"public domain in the u s"`, `"u s public domain"`, `"public domain worldwide"`, or clean `_SAFE_PD_TOKENS` with optional trailing version/year) and refuse any unrecognised trailing text or non-US country qualifier.

#### R2-2 · Multi-entry Library of Congress `rights_advisory` arrays with standard boilerplate or no-renewal note as a separate list element are false-refused
- **Severity:** `must-fix`
- **Area & requirements:** Rights and licences / real LoC API (`SRC-02`, `SRC-03`) — regression from `B2b`
- **Files & lines:** `src/portraits/sources/licences.py:259-265`, `src/portraits/sources/loc.py:184-189`
- **Problem:** Real `loc.gov/item/<id>/?fo=json` responses commonly store `item["rights_advisory"]` as a multi-string array where element 0 is `"No known restrictions on publication."` and element 1 is LoC's standard pointer (`"For information, see 'Copyright and Other Restrictions...' (https://www.loc.gov/rr/print/195_copr.html)"`), a collection pointer (`"For information, see \"Bain News Service\" (...)"`), or `"No renewal in Copyright Office."`. (Note: this is distinct from the single-string `"For more information..."` nit in `phases-1-4-gemini-triage.md`.) Because `classify_licence()` evaluates each list element independently with `_classify_one()` and takes `max(rank)`, element 1 has no `_NKR` prefix, strips to `""` (or unmatched text), returns `_REFUSED_RANK` (`"a rights statement the classifier can't map"`), and forces `max()` to refuse the entire Tier 1 photograph.
- **Concrete failing case:**
  ```python
  classify_licence(
      RightsEvidence(
          source="loc",
          statements=(
              "No known restrictions on publication.",
              "For information, see 'Copyright and Other Restrictions...' (https://www.loc.gov/rr/print/195_copr.html)",
          ),
      )
  )
  ```
  Returns `LicenceVerdict(status="refused", ...)` instead of `status="tier1"`. The same refusal happens when element 1 is `"No renewal in Copyright Office."`.
- **Suggested fix:** For `evidence.source == "loc"`, when at least one non-empty entry starts with `_NKR`, put the `_NKR` entry first and classify the joined string `" ".join(ordered)` through `_classify_one()`. That allows `_LOC_BOILERPLATE`, `_LOC_POINTER`, and `_LOC_NO_RENEWAL` as companion elements only when `_NKR` is present, while any companion element carrying a real restriction or unknown text still fails `_refusal()` or `_LOC_ALLOWED_REST`, and standalone boilerplate without `_NKR` stays refused.

#### R2-3 · `imaging/io.py` rejects `JPEG2000` (`jp2`) and `GIF` files that `sources/loc.py` and `sources/commons.py` accept as candidates
- **Severity:** `must-fix`
- **Area & requirements:** Image pipeline / sources contract (`PIP-22`, `OUT-05`, `SRC-05`) — cross-module regression from `B3a` (`3.1`)
- **Files & lines:** `src/portraits/imaging/io.py:19, 78`, `src/portraits/sources/loc.py:23-29`, `src/portraits/sources/commons.py:22-28`
- **Problem:** `B3a` restricted `imaging/io.py:FORMATS` to `("JPEG", "PNG", "TIFF", "WEBP")` so non-raster Pillow plugins (such as EPS) can never run. However, `sources/loc.py:27-28` still accepts `"image/gif": "gif"` and `"image/jp2": "jp2"` (LoC Prints & Photographs frequently serves full-resolution archival masters as `image/jp2`, which wins `_largest()` over smaller JPEGs), and `sources/commons.py:26` still accepts `"image/gif": "gif"`. Once downloaded, any `.jp2` or `.gif` candidate crashes `decode_image()` and `viewing_copy()` with `PIL.UnidentifiedImageError`.
- **Concrete failing case:** A LoC record lists a 4000×5000 `image/jp2` master alongside a 1024×1280 JPEG thumbnail. `loc.py` returns the `.jp2` as `file_url` (`verdict="tier1"`). Calling `decode_image(jp2_bytes)` or `viewing_copy(jp2_bytes)` immediately raises `PIL.UnidentifiedImageError` because `"JPEG2000"` is not in `io.FORMATS`.
- **Suggested fix:** Either add `"GIF"` and `"JPEG2000"` to `FORMATS` in `src/portraits/imaging/io.py:19` (both are pure raster codecs built into `pillow==13.0.0` with no external executable invocation) and add decode tests for both, or—if JP2/GIF are deliberately unsupported—remove `"image/jp2"` and `"image/gif"` from `loc.py:FORMATS` and `commons.py:FORMATS` so `_largest()` selects a decodable TIFF/JPEG instead. Keep a single shared source of truth between `io.py` and the source adapters.

#### R2-4 · `models/client.py:_answer_image` bypasses `decode_image` hardening and caches corrupt PNGs; `route.py:edit_fallback` caches unvalidated ComfyUI bytes
- **Severity:** `must-fix`
- **Area & requirements:** Image pipeline, security & step cache (`PIP-22`, `PIP-13`, `RUN-03`)
- **Files & lines:** `src/portraits/models/client.py:258-280, 408-418`; `src/portraits/restore/edit_fallback.py:126-129`; `src/portraits/restore/route.py:422-439`
- **Problem:**
  1. `models/client.py:271-272` returns raw bytes from OpenRouter as soon as `data.startswith(_PNG_SIGNATURE)` without checking that the PNG is valid. A truncated or corrupted PNG is written straight into `step_cache` at line 410 and skips try 2, permanently poisoning the cache for that original and attempt.
  2. For non-PNG data URLs (e.g. JPEG/WebP from OpenRouter), `models/client.py:274` calls raw `Image.open(io.BytesIO(data))` with no `formats=FORMATS` restriction, no `max_decode_megapixels` guard, and no `ImageOps.exif_transpose()`—so re-saving to PNG strips EXIF orientation (leaving rotated copies sideways) and bypasses the decompression-bomb and plugin hardening built in `B3a`.
  3. Similarly, `restore/route.py:438` caches raw bytes returned by `edit_locally()` (`edit_fallback.py:126-129`) *before* `check_copy()` (line 439) attempts `_decode(data, self.settings)`. A truncated `/view` transfer or 200-OK HTML/JSON error body from ComfyUI is cached permanently under `edit_fallback/...`.
- **Concrete failing cases:**
  - OpenRouter returns `data:image/png;base64,...` containing `\x89PNG\r\n\x1a\n` followed by truncated bytes. `_answer_image()` returns it, `call_image()` stores it in `step_cache` without trying try 2, and every future run hits the corrupt cache entry and fails `check_copy()`.
  - OpenRouter returns a JPEG data URL with EXIF Orientation 6 (90° CW). `_answer_image()` re-encodes it as PNG without transposing, dropping EXIF so `align_enhanced()` refuses the copy.
  - ComfyUI `/view` answers HTTP 200 with truncated bytes; `route.py:438` caches the corrupt bytes before `_decode()`, breaking every subsequent resume on that original/seed.
- **Suggested fix:** Validate and normalize `_answer_image()` bytes through `decode_image(data, max_megapixels)` (composite any alpha to opaque RGB and re-encode a clean 8-bit PNG), returning `None` on `(OSError, ValueError, ImageTooLargeError)` so `call_image()` retries try 2 and never caches corrupt output. In `route.py:438` (or `edit_fallback.py:129`), verify `data` decodes with `_decode()` before calling `put_cached()`.

#### R2-5 · `db/store.py:backup_db` creates `/archive/portraits/System/portraits.db` with mode `0600` (regression from `B1b`)
- **Severity:** `must-fix`
- **Area & requirements:** Backups & workstation permissions (`RUN-16`, `RUN-13`, `OUT-12`, `D-80`) — regression from Round 1 `1.9` / `B1b`
- **Files & lines:** `src/portraits/db/store.py:130-142`; related: `src/portraits/files.py:209`
- **Problem:** `B1b` replaced `backup_db`'s fixed temp filename with `tempfile.mkstemp()`, which creates temporary files with mode `0600` (and collapses any POSIX default ACL group mask to `---`). Unlike `ArchiveStore.put()` (`files.py:217`), `backup_db()` never calls `os.chmod(tmp, 0o640)` before `os.replace(tmp, dest)`. On the workstation (`brain/handoffs/workstation.md:145-146`), `library-sync` reads `/archive/portraits` by group/ACL for off-site Drive backups and `hermes-app` reads `/archive/portraits` by group/ACL—neither can read a `0600` file owned by `portraits`. In addition, both `files.py:209` and `store.py:130` create new parent folders with `mkdir(parents=True, exist_ok=True)` using the process umask; if a hardened systemd unit sets `UMask=0077`, new subfolders (`Outgoing/<teacher>/<pkg>/`, `System/`, `trial/<id>/`) are created `0700`, blocking group traversal even when files inside are `0640`.
- **Concrete failing case:** A nightly run writes `/archive/portraits/System/portraits-2026-12-12.db` via `backup_db()`. The file lands `-rw------- portraits:portraits`, and `library-sync`'s off-site backup fails with `Permission denied`.
- **Suggested fix:** Call `os.chmod(tmp, 0o640)` immediately before `os.replace(tmp, dest)` in `src/portraits/db/store.py:141` (and add a regression test asserting `(dest.stat().st_mode & 0o777) == 0o640`, matching `files.py`). For archive subdirectories created by `ArchiveStore.put()` and `backup_db()`, explicitly ensure `0o750` on newly created directories (or document `UMask=0027` in `brain/handoffs/workstation.md`).

#### R2-6 · `restore/route.py` swallows `CapReached`, masking spend-cap stops (`RUN-04`) as ordinary `"no fresh copy"` failures
- **Severity:** `must-fix`
- **Area & requirements:** Spending budgets (`RUN-04`, `IN-06`, `PIP-10`, `PIP-12`)
- **Files & lines:** `src/portraits/restore/route.py:40, 468-471, 510-526` (locked test: `tests/acceptance/test_f19_cloud.py:23-24, 160-181`)
- **Problem:** `RUN-04` requires that when a spend cap is hit, *"the work stops cleanly, finished portraits are published, and the report says so."* `route.py` lets `TimeBudgetReached` (`RUN-15`) propagate so Phase 5 halts the run cleanly, but `_CLOUD_FAILURES` catches `CapReached` and turns it into `CopyOutcome(route="none", used=False, reason="no fresh copy: ... CapReached: ...")` on remakes (or silently falls back to `local_chain` on attempt 0) with no structured indicator. Phase 5 then cannot cleanly tell "both enhance routes failed" (set the photograph aside, `PIP-10`/`PIP-12`) from "a spend cap was reached" (stop the run without setting aside a usable photograph, or refuse a library request with `cap_reached` per `IN-06`).
- **Concrete failing case:** Mid-run, the $10 night cap is reached right before a cloud remake (`attempt=1`). `ask_cloud()` raises `CapReached("night", ...)`. `route.py:468` catches it and returns `CopyOutcome(route="none", used=False, reason="no fresh copy: cloud_edit: CapReached: ...")`. A Phase 5 caller treating `route="none"` as enhance exhaustion permanently sets the photograph aside and keeps running subsequent teachers instead of stopping cleanly for the night.
- **Suggested fix:** Because `tests/acceptance/test_f19_cloud.py:160-181` locks the current `route="none"` return on `CapReached`, resolve this before Phase 5 with one of two options:
  1. *(Preferred; matches `TimeBudgetReached` and `RUN-04`)* Record a ruling to remove `CapReached` from `_CLOUD_FAILURES` so it propagates directly to Phase 5 (which stops the run on `night`/`month`/`first_pass`, skips only the teacher on `teacher_run`, or marks a request `refused_reason="cap_reached"`), and update `test_f19_cloud.py:160-181`.
  2. *(Non-breaking alternative if keeping the locked test)* Add a structured `cap_reached: str | None = None` field to `CopyOutcome` populated from `e.cap` in `cloud_edit()`, and require Phase 5 to check `out.cap_reached` before setting aside any photograph or advancing to the next job.

---

### Should-fix

#### R2-7 · `tone_to_coverage()` crashes with `IndexError` on an empty cut-out mask before `check_cutout_limits()` can reject it
- **Severity:** `should-fix`
- **Area & requirements:** Image pipeline (`PIP-06`, `PIP-19`)
- **Files & lines:** `src/portraits/imaging/tone.py:33-36`, `src/portraits/imaging/recipe.py:131-141`
- **Problem:** `render_portrait()` calls `make_master(cropped, cropped_mask, face_frame, recipe)` (line 138) *before* calling `check_cutout_limits()` (line 139). Inside `tone_to_coverage()`, when `sel & inner` has fewer than 100 pixels, it falls back to `blurred[mask > 0.5]`. If BiRefNet outputs an all-zero (or `< 0.5`) mask, or custom `framing` places the figure outside the frame, `face_tones` is empty and `np.percentile(face_tones, [5, 98])` raises `IndexError` instead of letting `check_cutout_limits()` report `limits.ok == False`.
- **Concrete failing case:** Calling `render_portrait()` with `inp.mask = np.zeros_like(grey, np.float32)` crashes at `tone.py:36` with `IndexError: cannot do a non-empty take from an empty axes`.
- **Suggested fix:** In `src/portraits/imaging/tone.py:34-36`, add a final fallback: `if face_tones.size == 0: face_tones = blurred.ravel()` so `make_master()` completes cleanly and `check_cutout_limits()` reports the empty cut-out as `LimitResult(ok=False, failed=["fill", "largest_piece", "face_box", "bottom_edge"])`.

#### R2-8 · Degenerate geometry and extreme aspect ratios crash `crop.py`, `face.py`, `same_photo.py`, `ops.py`, and `yunet.py`
- **Severity:** `should-fix`
- **Area & requirements:** Image pipeline (`PIP-04`, `PIP-20`, `PIP-23`)
- **Files & lines:** `src/portraits/imaging/crop.py:35, 67-75`, `src/portraits/imaging/face.py:65-66`, `src/portraits/imaging/same_photo.py:78-80`, `src/portraits/imaging/ops.py:101-102`, `src/portraits/imaging/yunet.py:63`
- **Problem:** Five geometric edge cases raise unhandled `cv2.error`, `OverflowError`, or channel errors on unusual downloaded images or boxes:
  - `crop.py:35`: zero eye-to-mouth distance (`np.linalg.norm(mouth - eye) == 0`, e.g. a degenerate box) divides by zero, yielding `inf`/`NaN` in the transform.
  - `crop.py:67-71`: if a large image's crop square falls wholly outside `[0, w) × [0, h)`, `x1 <= x0` or `y1 <= y0`, producing a zero-sized `cut` that crashes `descreen()`'s FFT.
  - `face.py:65`, `same_photo.py:80`, and `ops.py:102`: unlike `io.py:_fit()` and `crop.py:77`, these resize calls do not clamp dimensions with `max(1, ...)`, so an extreme strip/panorama (e.g. `6000 × 4` px) rounds the short side to `0` and crashes `cv2.resize`.
  - `yunet.py:63`: `img[..., ::-1]` on a 4-channel RGBA input produces 4-channel ABGR instead of 3-channel BGR, crashing `cv2.FaceDetectorYN.detect`.
- **Concrete failing cases:**
  - `find_face(np.zeros((4, 6000, 3), np.uint8))` → `size = (640, 0)` → `cv2.error` at `face.py:66`.
  - `feature_points(np.zeros((4, 6000, 3), np.uint8))` → `cv2.error` at `same_photo.py:80`.
  - `crop_transform(FaceResult([10, 10, 10, 10], landmarks_from_box([10, 10, 10, 10]), None, True, True))` → `scale = inf` at `crop.py:35`.
  - `run_yunet(np.zeros((100, 100, 4), np.uint8))` → `cv2.error` at `yunet.py:63`.
- **Suggested fix:** Guard `dist <= 1e-6` with `ValueError` in `crop.py:35` and `x1 <= x0 or y1 <= y0` with `ValueError` in `crop.py:71`; compute explicit `(max(1, round(w * f)), max(1, round(h * f)))` sizes in `face.py:65`, `same_photo.py:80`, and `ops.py:102`; slice `img[..., :3]` before reversing channels in `yunet.py:63`.

#### R2-9 · `model_image()` drops PNG alpha without compositing, exposing raw RGB garbage in transparent areas
- **Severity:** `should-fix`
- **Area & requirements:** Image pipeline (`PIP-22`) — residual from Round 1 `3.1`
- **Files & lines:** `src/portraits/imaging/io.py:118-120, 181`; `src/portraits/models/draft_check.py:167-170`
- **Problem:** `decode_image()` separates `alpha` from `rgb` without compositing (`io.py:118-120`), and `model_image()` discards `picture.alpha` (`Picture(rgb=picture.rgb).to_pil()` at `io.py:181`; `draft_check.py:170` also strips `pic.alpha` explicitly). Transparent PNGs on Commons often hold black `(0, 0, 0)` or un-erased background pixels wherever `alpha == 0`, which become visible artifacts when sent to `precheck` and `draft_check`.
- **Concrete failing case:** A transparent PNG portrait on Wikimedia Commons whose erased background pixels still hold bright magenta `(255, 0, 255)` or old photo clutter under `alpha == 0`. `model_image()` strips alpha and sends the un-erased junk to the vision models.
- **Suggested fix:** When `picture.alpha is not None` in `io.py:model_image()`, alpha-composite `picture.rgb` onto an opaque neutral background (e.g. white `(255, 255, 255)`, or an optional `bg` argument) before encoding RGB PNG; in `draft_check.py:170`, pass `pic` rather than `Picture(rgb=pic.rgb)` to `model_image()`.

#### R2-10 · Missing CC links/credit still return `verdict="tier2"` from source adapters (inflating `survey.py`), and `rights_log.py` leaves stale `credit` on later refusals
- **Severity:** `should-fix`
- **Area & requirements:** Rights and licences / coverage survey (`SRC-08`, `SRC-11`, `SRC-14`) — residual from Round 1 `2.4`
- **Files & lines:** `src/portraits/sources/commons.py:218-265`, `src/portraits/sources/loc.py:193-246`, `src/portraits/sources/wellcome.py:240-280`, `src/portraits/pipeline/survey.py:73-74`, `src/portraits/sources/rights_log.py:24, 168-171, 204`
- **Problem:**
  1. When `original_credit()` raises `ValueError` (for instance, a CC BY candidate with `licence_url=None`), `commons.py`, `loc.py`, and `wellcome.py` catch `ValueError`, set `credit=None`, yet leave `verdict="tier2"` (after already fetching thumbnails or `info.json`). `survey.py:73-74` counts any `verdict in ("tier1", "tier2")` as a valid candidate even though `rights_log.py` will refuse it under `SRC-08`.
  2. In `rights_log.py:24`, `_JUDGEMENT` omits `"credit"`. When a previously allowed row is later re-checked and refused (`credit=None`), line 204 keeps the old `credit` string in `candidates` and `rights-log.csv`. Likewise, when `_facts()` (lines 168-171) downgrades an entry to `"refused"` for missing `NEVER_BLANK` fields, it clears `licence_tier` but leaves `licence` and `licence_kind` set.
- **Concrete failing cases:**
  - Commons returns a file with `LicenseShortName: "CC BY 4.0"` and no `LicenseUrl`. `commons._candidate()` makes an extra thumbnail API call, catches `ValueError`, and returns `verdict="tier2", credit=None`; `portraits survey` counts it as a usable Tier 2 candidate.
  - A candidate logged on day 1 as `tier2` with a credit line is re-licenced `CC BY-NC` on day 31 (`verdict="refused", credit=None`). `record_original()` clears `licence` but keeps the stale `credit` column.
- **Suggested fix:** Build `original_credit()` *before* fetching thumbnails/`info.json` in `commons.py`, `loc.py`, and `wellcome.py`; on `ValueError` for an allowed verdict, downgrade the verdict to `"refused"` (clearing `licence`, `licence_kind`, `licence_tier` and recording the reason). Add `"credit"` to `_JUDGEMENT` in `rights_log.py:24`, and clear `licence`, `licence_kind`, `licence_url`, `licence_tier`, and `credit` in `_facts()` when refusing for missing `NEVER_BLANK` fields.

#### R2-11 · `_maybe_processed()` books fake cloud spend on pre-send exceptions, and `route.py` keys ComfyUI caches on filename instead of workflow contents
- **Severity:** `should-fix`
- **Area & requirements:** Spend accounting & step cache (`RUN-04`, `RUN-03`, `PIP-25`)
- **Files & lines:** `src/portraits/models/client.py:234-241, 567-576, 632`; `src/portraits/restore/route.py:413-421, 582`
- **Problem:**
  1. `_maybe_processed()` (`models/client.py:234-241`) treats every exception except `(ConnectError, ConnectTimeout, PoolTimeout, HttpStatusError)` as possibly billed by OpenRouter. However, `ctx.http.post_json()` can fail *before any bytes leave the process* with `NoRecordingError` (replay mode), `TypeError`/`ValueError` (during `json.dumps(body)`), or `httpx.InvalidURL`/`httpx.UnsupportedProtocol`. `_send()` catches them at line 571, books `estimate` dollars to `spend` (`_book`, line 632), and retries `call_json` up to `retries + 1` times—burning 3× `max_usd_per_call` of fake spend against the caps.
  2. `restore/route.py:420` and `582` include only `WORKFLOW.name` (`"qwen_image_edit_2511.json"`) in both `edit_fallback` and `make_copy` cache keys, not a hash of the workflow file's contents. Changing steps, CFG, sampler, LoRA, or checkpoint filename inside `qwen_image_edit_2511.json` leaves the key unchanged, serving stale ComfyUI outputs forever.
- **Concrete failing cases:**
  - A cloud `call_json` runs against an `HttpClient` in `replay` mode: `post_json()` raises `NoRecordingError` (`net/client.py:399`), `_send()` retries 3 times, sleeps 2 s + 4 s, and inserts 3 estimated spend rows into `spend` even though zero requests were sent.
  - Editing `src/portraits/restore/workflows/qwen_image_edit_2511.json` during `F-27`/`F-60` and re-running `make_copy()` returns the old cached ComfyUI image because `WORKFLOW.name` is unchanged.
- **Suggested fix:** Re-raise `NoRecordingError` immediately like `HostNotAllowedError` at `models/client.py:568` (setting `refused = True`), and exclude pre-send local errors (`TypeError`, `httpx.InvalidURL`, `httpx.UnsupportedProtocol`) from `_maybe_processed()` and retries. In `restore/route.py` / `edit_fallback.py`, key ComfyUI caches on `f"{WORKFLOW.name}@{sha256[:12]}"` computed from `WORKFLOW.read_bytes()`.

#### R2-12 · Check-then-write `with conn:` blocks in `rights_log.py` and `teachers/sync.py` lack `BEGIN IMMEDIATE` and can race across connections
- **Severity:** `should-fix`
- **Area & requirements:** Database concurrency (`SRC-12`, `IN-12`, `RUN-03`)
- **Files & lines:** `src/portraits/sources/rights_log.py:195-217`; `src/portraits/teachers/sync.py:88-157`
- **Problem:** Under Python `sqlite3`'s default `DEFERRED` transactions, `SELECT` does not acquire a write lock.
  - In `rights_log.py:195-217`, `_get(conn, cid)` runs outside any write lock; two concurrent connections recording the same `candidate_id` (e.g. a shared photograph seen for two teachers, or overlapping `survey`/run) can both see `existing is None`, causing the second `INSERT` to crash with `sqlite3.IntegrityError: UNIQUE constraint failed: candidates.candidate_id`—or both read the same existing row and lose one writer's update.
  - In `teachers/sync.py:88-96`, `SELECT * FROM teachers` runs completely outside `with conn:`, so two concurrent `portraits sync` invocations compute conflicting `teacher_id` slugs and fail with `UNIQUE constraint failed: teachers.teacher_id` or overwrite each other.
- **Concrete failing case:** Two connections opened with `open_db(path)` call `record_original()` concurrently for the first sighting of `commons:File:Shared.jpg`. Both read `_get(conn, cid) -> None`; the second connection raises `sqlite3.IntegrityError` on `INSERT INTO candidates`.
- **Suggested fix:** Wrap the read-and-write in `record_original()` and `sync_teachers()` in an explicit `BEGIN IMMEDIATE` transaction (matching `db/queue.py:_begin_immediate` and `db/store.py:78`, or using a shared helper in `db/store.py` that skips `BEGIN IMMEDIATE` only if the caller already opened a transaction).

#### R2-13 · Startup URL validation disagrees with `net/client.py`, `_Pacer.acquire` leaks its semaphore on interrupt, and `wellcome.py:_info_size` crashes on 200-OK HTML
- **Severity:** `should-fix`
- **Area & requirements:** Network allowlist, startup validation & politeness (`SRC-01`, `IN-10`, `SRC-09`)
- **Files & lines:** `src/portraits/config.py:525-564, 581`; `src/portraits/models/client.py:139-149, 298-303`; `src/portraits/net/client.py:232-240`; `src/portraits/sources/wellcome.py:117-121`
- **Problem:**
  1. `config.py:525-564` and `models/client.py:139-149, 298-303` still parse URLs with `urllib.parse.urlsplit` rather than `httpx.URL`, so they fail to reject backslashes, control characters, malformed ports (`http://127.0.0.1:99999/v1`), or non-443 HTTPS ports (`https://openrouter.ai:8443/api/v1`) at startup (`IN-10`). Worse, `config.py:581` does not forbid loopback hosts on `library.api_base`—if `LIBRARY_API_URL` is set to `https://127.0.0.1:8080`, it passes both `config.py` and `net/client.py` (when `models.local.endpoint` uses port 8080).
  2. In `net/client.py:232-240`, `_Pacer.acquire()` calls `self.slots.acquire()` before `with self.lock: clock.sleep(wait)`. If `clock.sleep()` raises (e.g. `KeyboardInterrupt` or a signal exception during LoC's 3 s pacing or `Retry-After` backoff), `_send()` has not entered its `try ... finally: pacer.release()` block yet, permanently leaking the `BoundedSemaphore(1)` slot and deadlocking further requests to that source.
  3. `wellcome.py:117-121` (`_info_size`) calls `client.get(info_url)` and `resp.json()` directly without catching `ValueError` or checking `_is_captcha()`. A 200-OK HTML CAPTCHA/error page from `iiif.wellcomecollection.org` raises `json.JSONDecodeError`, aborting the teacher's Wellcome search (and crashing `portraits survey`, since `cli/commands/survey.py:18` does not catch `ValueError`).
- **Concrete failing cases:**
  - `load_settings({"models.cloud.endpoint": "https://openrouter.ai:8443/api/v1"})` and `load_settings({"library.api_base": "https://127.0.0.1:8080"})` succeed instead of raising `ConfigError`.
  - Raising `KeyboardInterrupt` inside `clock.sleep()` during `_Pacer.acquire()` permanently wedges the `loc` pacer (`max_in_flight=1`).
  - `iiif.wellcomecollection.org` returns HTTP 200 `text/html` (`<html>CAPTCHA</html>`) to `_info_size()` → unhandled `json.JSONDecodeError`.
- **Suggested fix:** Validate URLs in `config.py` and `models/client.py` with `httpx.URL` using the same backslash, control-character, userinfo, and port rules as `net/client.py`, and forbid loopback hosts on `library.api_base`. In `_Pacer.acquire()`, wrap the `with self.lock:` block in `try: ... except BaseException: self.release(); raise`. In `wellcome.py:_info_size()`, wrap `resp.json()` in `try ... except ValueError: return None, None` (or skip parsing when `_is_captcha(resp)` is true).

#### R2-14 · Unscrubbed CLI load errors, redirect/cache secret-scrubbing gaps, and fixed `.tmp` cache filename race
- **Severity:** `should-fix`
- **Area & requirements:** Secrets & HTTP cache concurrency (`IN-11`, `RUN-10`, `SRC-09`) — residual from Round 1 `1.9`
- **Files & lines:** `src/portraits/cli/__main__.py:225-228`; `src/portraits/net/client.py:299-303, 457-458, 553-557`
- **Problem:**
  1. `cli/__main__.py:225-228` emits `broken` (`load_error` when a command module fails to import and argument parsing fails) without `_scrub(broken)`.
  2. `net/client.py:457-458` strips only `Authorization` on cross-host redirects, leaving `Cookie` or `Proxy-Authorization` attached if passed by a caller.
  3. `net/client.py:554` (`_store`, used for cached GETs) scrubs only `self._secrets`, omitting `self._header_secrets(headers)` (unlike `record` mode at line 377).
  4. `net/client.py:299-303` (`_write_json`) uses a fixed temp filename `path.with_name(path.name + ".tmp")`; concurrent fetches of the same URL race on `tmp.replace(path)` and fail with `FileNotFoundError` or leave truncated JSON.
- **Concrete failing cases:**
  - A broken command module fails at import with an exception quoting a secret from `/etc/portraits/env`, and `portraits <cmd> --bad-flag` prints the unscrubbed error via line 226.
  - Two processes or threads fetch the same Wikimedia URL simultaneously: both write `<sha>.json.tmp`, one replaces it, and the second crashes with `FileNotFoundError`.
- **Suggested fix:** Scrub `broken` with `_scrub(broken)` at `cli/__main__.py:227`; strip every header in `_DROPPED_HEADERS` on cross-host redirects at `net/client.py:458`; pass `self._secrets + self._header_secrets(headers)` to `_store()`; and use `tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")` + `os.replace()` in `_write_json()`.

#### R2-15 · `compare_with_target()` ignores score threshold (`score < 4`), and `_next_routes()` blocks `edit_fallback` on a new `try_again` note when cloud is off
- **Severity:** `should-fix`
- **Area & requirements:** Model checks & remake routing (`PIP-09`, `TRI-08`, `IN-06`, `PIP-10`)
- **Files & lines:** `src/portraits/models/draft_check.py:295-302`; `src/portraits/models/prompts/compare.md:9`; `src/portraits/restore/route.py:540-552`
- **Problem:**
  1. `B4c` fixed `draft_check()` (`draft_check.py:205-208`) so a criterion passes only when `pass is True and score >= 4`. `compare_with_target()` (`draft_check.py:296-298`) still trusts `p["pass"] is True` alone, allowing contradictory model outputs like `{"pass": true, "score": 2}` to pass `TRI-08`.
  2. `restore/route.py:545-552` (`_next_routes`) skips `edit_fallback` whenever `attempt >= 1` and `previous_route == "edit_fallback"`, even when `opts.note` carries a *new* library `try_again` instruction and `models.cloud.enabled` is `False` (the default, `D-79`). A heavy-damage portrait whose first draft came from `edit_fallback` can therefore never be remade locally in response to a library `try_again` note.
- **Concrete failing cases:**
  - Model returns `{"pass": true, "score": 2, "differences": ["wrong face"], "notes": "weak"}` to `compare_with_target()` → returns `CompareScores(passed=True, score=2, ...)`.
  - Heavy-damage original passes attempt 0 via `edit_fallback` with `models.cloud.enabled = False`. Library sends `try_again` with note `"clean the spot on the cheek"`. Calling `make_copy(..., CopyOptions(attempt=1, note="clean the spot on the cheek", previous_route="edit_fallback"))` skips `edit_fallback`, skips disabled `cloud_edit`, and returns `route="none", reason="no fresh copy: no route is left"` without ever trying ComfyUI with the new note and seed.
- **Suggested fix:** State `"pass means 4 or 5"` in `prompts/compare.md` and enforce `passed = (p["pass"] is True and score >= PASS_SCORE)` in `draft_check.py:297`. For `_next_routes()`, record a ruling clarifying whether a library `try_again` note (`opts.note` present) should allow `edit_fallback` (with its new prompt and attempt seed) when `models.cloud.enabled` is `False`, while keeping strict route advancement for automatic failed-draft remakes (`opts.note is None`).

---

### Nits

#### R2-16 · Stale `suggestion` survives a refused Wikidata Q-id, and partial dates aren't completed in `suggested-authors.csv`
- **Severity:** `nit`
- **Area & requirements:** Teacher sync & enrichment (`IN-13`, `SRC-06a`)
- **Files & lines:** `src/portraits/teachers/sync.py:134-145`; `src/portraits/teachers/enrich.py:254-258`
- **Problem:** When a teacher had an earlier `suggestion` and the owner later puts a refused Q-id in `authors.csv` (`ids_from = 'refused'`), `needs_enrichment(values)` remains `True` (since `wikidata_qid` is cleared) and `_enrich()` skips refused teachers, leaving the stale `suggestion` row in `suggested-authors.csv`. Separately, `_suggestion()` only populates dates when `born is None and died is None`, so a teacher with `b. 1854` only never gets their death year suggested from a single-source hit.
- **Concrete failing case:** Teacher row has `b. 1854`; Wikidata finds `(1854, 1948)` with no LoC match (`wikidata_only`). `suggested-authors.csv` outputs `dates = "b. 1854"` instead of `"1854-1948"`.
- **Suggested fix:** Clear `suggestion = NULL` in `sync.py:134` when `refused` is `True` as well (`if not needs_enrichment(values) or refused:`). In `enrich.py:255-257`, fill whichever of `born`/`died` is `None` from a compatible `person`/`loc` candidate.

#### R2-17 · `brain/handoffs/workstation.md` still lists `query.wikidata.org` and omits bare `loc.gov`
- **Severity:** `nit`
- **Area & requirements:** Allowlist documentation (`SRC-01`, `RUN-13`)
- **Files & lines:** `brain/handoffs/workstation.md:55` (compare `src/portraits/config.py:100-114` and `brain/spec/requirements.md:239-241`)
- **Problem:** Section 3 of the workstation hand-off still names `query.wikidata.org` (which `SRC-01`/`SRC-06b` forbid and `config.py` omits) and omits bare `loc.gov` (which `config.py:107` allows for LoC redirects).
- **Concrete failing case:** Copying the host list from `workstation.md:55` into workstation verification checks or documentation creates a mismatch with `config.py:SOURCE_HOSTS`.
- **Suggested fix:** Replace `query.wikidata.org` with `loc.gov` in `brain/handoffs/workstation.md:55`.

#### R2-18 · `rights_log.find_refusal()` scans `candidates` instead of using the primary key
- **Severity:** `nit`
- **Area & requirements:** Database performance (`SRC-12`)
- **Files & lines:** `src/portraits/sources/rights_log.py:222-228`; `src/portraits/db/schema/0001_init.sql:82`
- **Problem:** `find_refusal()` queries `WHERE source = ? AND source_id = ? AND verdict = 'refused'`. `candidates` only indexes `candidate_id` (PK) and `teacher_id`, so every refusal check performs a full table scan even though `candidate_id` is deterministically `candidate_id_for(source, source_id)`.
- **Concrete failing case:** Repeated monthly searches across 182+ teachers scan the growing `candidates` table on every `find_refusal()` call.
- **Suggested fix:** Query `WHERE candidate_id = ? AND verdict = 'refused'` with `candidate_id_for(source, source_id)` in `rights_log.py:224-227`.
