# Milestone Audit: Phases 1–4 (Gemini)

**Scope:** Four open milestone pull requests on `ngunn86/LibraryAI-Portraits`:
- **Phase 1 (Foundations):** `main...phase/1-foundations` (PR #1; F-01, F-51, F-03, F-37, F-04, F-53)
- **Phase 2 (Teachers & Sources):** `phase/1-foundations...phase/2-teachers-sources` (PR #2; F-02, F-06, F-08, F-07, F-32, F-09, F-31, F-10, F-34, F-38, F-35, F-61, F-54)
- **Phase 3 (Imaging):** `phase/1-foundations...phase/3-imaging` (PR #3; F-39, F-14, F-12, F-42, F-13, F-15, F-30, F-56, F-41, F-16)
- **Phase 4 (Models):** `phase/3-imaging...phase/4-models` (PR #4; F-17, F-57, F-43, F-18, F-21, F-19, F-55)

## Overall Verdict

The codebase is remarkably clean, disciplined, and lightweight for what it does. The prototype recipe was moved faithfully with 1.000 parity, `delivery/contract.py` matches `brain/contracts/check_contracts.py` closely, "cloud off means off" is enforced at three independent layers, and the overall architecture avoids unnecessary frameworks or over-engineering.

Before merging and moving to Phase 5 (pipeline orchestration) and Phase 6 (workstation live install), there are **14 must-fix** issues across the four phases—mostly around workstation file permissions, non-editable venv paths, outbound allowlist/proxy holes, licence edge cases, real-API assumptions (including Wikimedia's 2026 `thumb.wikimedia.org` host change and Anthropic's strict JSON-schema limits), the leftover green-screen paragraph in `enhance_keyed.md`, and budget/time-cap gaps on retries and ComfyUI. Items already queued in the review packets (such as F-62's `run_id` on `same_photo_check`/`classify_note` and `budget` on `compare_with_target`, or held nits in the phase notes) are not repeated unless there is a deeper root cause or wider risk.

| Phase | Must-fix | Should-fix | Nit | Headline blockers |
|---|---:|---:|---:|---|
| 1 · Foundations | 2 | 6 | 1 | `0600` archive file permissions break `library-ship`/`hermes-app`; `System/reports/` rejected |
| 2 · Teachers & Sources | 5 | 3 | 1 | Proxy/URL/redirect allowlist bypasses; `thumb.wikimedia.org` missing; licence & credit gaps; real LoC/Wellcome API mismatches |
| 3 · Imaging | 2 | 2 | 1 | EXIF rotation ignored + Pillow hardening; YuNet path breaks on venv install |
| 4 · Models | 5 | 4 | 0 | `enhance_keyed.md` still asks for `#00FF00` green screen; ComfyUI skips GPU time budget; timeout/retry spend & night-cap bugs; cloud same-family crash + `_TARGETS` venv path; Anthropic strict schema 400s |

---

## Phase 1: Foundations (`main...phase/1-foundations`)

### "Look hard at" summary
- **Secrets (`config.py`; IN-11, RUN-13):** `Env` keeps values out of `repr`, `str`, and `ConfigError`. Two gaps remain: the secrets file permission check allows `0660`/`0750` (1.4), and unhandled CLI exceptions are not scrubbed (1.9).
- **Offline guard (`tests/conftest.py`; RUN-06):** Blocks sockets and name lookups inside the pytest process, but misses collection-time env clearing, unguarded loopback DNS, and subprocesses (1.7).
- **Queue (`db/queue.py`; RUN-02, RUN-07):** `claim` and `reclaim_stale` use `BEGIN IMMEDIATE` properly, so a job cannot be double-claimed. However, worker fencing is optional (1.3), and `check_same_thread=False` is enabled globally instead of only for tests (1.6). Currently no product code shares one connection across threads at once, so it is safe *today*, but turning Python's guard off globally removes the safety net before Phase 5 adds heartbeats/watchers.
- **Store (`files.py`; OUT-12, OUT-15):** Path traversal, write-once, and manifest sealing are solid (using `O_NOFOLLOW`/real-path checks and `os.lexists`). Two workstation blockers: `0600` file permissions (1.1) and missing `System/reports/` support (1.2).
- **Contracts in code (`delivery/contract.py`; OUT-15, OUT-16):** The four JSON schemas under `src/portraits/contracts/` are byte-for-byte identical to `brain/contracts/`, and validation agrees with `brain/contracts/check_contracts.py`. Only a minor relative-path bug in `validate_package_folder` (1.9).
- **Weight:** Clean and appropriately sized, except `test_f53_no_secrets.py` doubles the whole suite's runtime on every `pytest` run (1.8).

### Findings

#### 1.1 `ArchiveStore.put` writes every file with mode `0600`, blocking `library-ship` and `hermes-app`
- **Severity:** `must-fix`
- **Files:** `src/portraits/files.py:201-207`
- **Requirements:** `OUT-12`, `OUT-15`, `RUN-13`, `RUN-14`, `D-80`
- **Problem:** `put()` creates each file with `tempfile.mkstemp(...)` and renames it into place without changing its permissions. `mkstemp` always creates files with mode `0600` (`rw-------`), ignoring umask. On Linux, `0600` also collapses any POSIX default ACL group mask to `---`. On the workstation, `portraits` runs as its own user while `library-ship` reads `Outgoing/` by group and `hermes-app` reads `trial/` boards and previews by group/ACL (`brain/handoffs/workstation.md`). Neither service will be able to read any file `ArchiveStore` writes.
- **Fix:** Call `os.chmod(tmp_name, 0o640)` (or `0o644` for public-domain archive outputs; `0o640` matches group-based workstation access cleanly) before `os.replace(tmp_name, full)`, and add a test asserting group-readability (`mode & 0o040`) and non-world-writability (`mode & 0o002 == 0`).

#### 1.2 `ArchiveStore` refuses `System/reports/<file>`, which `OUT-06` requires for run reports
- **Severity:** `must-fix`
- **Files:** `src/portraits/files.py:128-143`, `src/portraits/files.py:146-148`
- **Requirements:** `OUT-06`, `OUT-12`
- **Problem:** `OUT-06` specifies that each run's JSON and plain-text reports are written to `/archive/portraits/System/reports/`. In `files.py`, `_file()` forbids `/` and `_parse()` only matches `["System", f]` (depth 2), so any `System/reports/<name>` path raises `LayoutError`.
- **Fix:** Add a `report_path(file: str) -> str` helper returning `f"System/reports/{_file(file)}"` and add `case ["System", "reports", f]: ok = report_path(f)` in `_parse()`. `_replaceable()` already returns `True` for `parts[0] == "System"`.

#### 1.3 Queue fencing is opt-in (`worker=None` default), letting a reclaimed worker overwrite another worker's job
- **Severity:** `should-fix`
- **Files:** `src/portraits/db/queue.py:69-109`
- **Requirements:** `RUN-02`, `RUN-03`, `RUN-07`
- **Problem:** `heartbeat`, `set_step`, `finish`, and `fail` all default `worker: str | None = None`. When a caller omits `worker`, `_update` only checks `WHERE job_id = ? AND status = 'running'`. If worker A stalls, `reclaim_stale` requeues the job, and worker B claims it, a late call from worker A without `worker=` still succeeds and can overwrite worker B's step or mark the job `done`/`failed`. Also, if a caller enters `claim` or `reclaim_stale` with an open transaction on `conn`, `BEGIN IMMEDIATE` fails and `except BaseException: conn.rollback()` silently rolls back the caller's transaction.
- **Fix:** Make `worker` required (or add a monotonically increasing integer `lease` column incremented on every `claim`, stored on `Job`, and checked in `_update`) so stale workers can never silently bypass fencing. In `claim`/`reclaim_stale`, raise `RuntimeError` if `conn.in_transaction` is already true before issuing `BEGIN IMMEDIATE`.

#### 1.4 `read_env` accepts group-writable/executable secrets files, ignores `paths.env_file`, and mishandles non-UTF-8 files
- **Severity:** `should-fix`
- **Files:** `src/portraits/config.py:132`, `src/portraits/config.py:371-379`, `src/portraits/config.py:692`
- **Requirements:** `IN-10`, `IN-11`, `RUN-13`
- **Problem:**
  1. Line 371 checks `stat.S_IMODE(mode) & 0o007`, which only rejects world bits. A secrets file with mode `0660` (writable by the `portraits` group, violating `RUN-13`'s read-only service access) or `0750` or setgid passes even though the error message says `"it must be 640 or tighter"`.
  2. `paths.env_file` is in `_COMMITTED` (line 132) and editable via `local.toml` (`_LOCAL_PREFIXES = ("paths.",)`), but `load_settings()` line 692 calls `read_env()` with `path=None`, which checks only `PORTRAITS_ENV_FILE` or `DEFAULT_ENV_FILE` and ignores `data["paths"]["env_file"]`.
  3. `read_env` (line 377) catches `OSError` but not `UnicodeDecodeError`, so a corrupt secrets file leaks an unhandled traceback instead of raising `ConfigError`.
- **Fix:** Change line 371 to `if stat.S_IMODE(mode) & ~0o640:` (rejecting group-write, execute, world, and special bits). In `load_settings()`, pass `Path(os.environ.get("PORTRAITS_ENV_FILE") or data["paths"]["env_file"])` to `read_env()`. Catch `(OSError, UnicodeDecodeError)` in `read_env()` and `_apply_local()`.

#### 1.5 Startup config validation misses host checks on `models.cloud.endpoint` / `library.api_base` and misses two same-family pairs
- **Severity:** `should-fix`
- **Files:** `src/portraits/config.py:249-251`, `src/portraits/config.py:549`, `src/portraits/config.py:554`, `src/portraits/config.py:661-685`
- **Requirements:** `IN-10`, `SRC-01`, `PIP-09`
- **Problem:**
  1. `models.cloud.endpoint` is editable in `local.toml` (`_LOCAL_EXACT`), yet line 554 only checks `.startswith("https://")`. A typo like `"https://example.com/v1"` or `"https://"` passes `load_settings()` and fails later in `ModelClient`. Similarly, `library.api_base` (line 549) accepts `"https://"` or URLs with embedded credentials (`https://user:pass@host`).
  2. `_check_family_rule` (lines 661–685) checks `draft_check.alternate` against `edit_fallback.model` and `cloud.image_model`, and `steps.*.cloud_model` against `cloud.image_model`, but never checks `draft_check.cloud_model` against `edit_fallback.model` (causing the Phase 4 cloud same-family bug in 4.4) and never checks `models.local.model` against `models.cloud.image_model` when `draft_check` runs locally.
- **Fix:** Parse both URLs with `urlsplit`, requiring `scheme == "https"`, a non-empty `hostname`, no `username`/`password`, and `hostname == "openrouter.ai"` for `models.cloud.endpoint`. In `_check_family_rule`, also pair `models.steps.draft_check.cloud_model` against `restore.edit_fallback.model` (when `edit_fallback.enabled` and `cloud_on`) and `models.local.model` against `models.cloud.image_model` (if `draft_check` is local and `alternate` would not rescue it, or require `alternate` to differ from both).

#### 1.6 `open_db` disables thread safety globally, and `migrate` runs `CREATE TABLE IF NOT EXISTS` outside `BEGIN IMMEDIATE` (root cause of the F-04 migration flake)
- **Severity:** `should-fix`
- **Files:** `src/portraits/db/store.py:35-40`, `src/portraits/db/store.py:51-55`
- **Requirements:** `RUN-02`, `RUN-07`, `RUN-12`
- **Problem:**
  1. `open_db()` passes `check_same_thread=False` unconditionally just so Phase 4's `run_with_limit` test helper can call `ctx.db` from a timeout thread. In production, this disables Python's `sqlite3.ProgrammingError` guard if Phase 5 ever shares `ctx.db` with a heartbeat or signal-watcher thread.
  2. Phase 4 notes attributed the flaky two-connection migration test (`database is locked`) to `busy_timeout`, and queued a longer timeout in F-62. The actual root cause is in `store.py`: `migrate()` runs `CREATE TABLE IF NOT EXISTS schema_migrations` in a deferred transaction (lines 51–55) *before* `BEGIN IMMEDIATE`. In SQLite, two connections upgrading a deferred transaction to a write lock at the same time return `SQLITE_BUSY` **immediately without waiting for `busy_timeout`**. Likewise, concurrent `open_db()` calls both run `PRAGMA journal_mode = WAL` (line 39) on a brand-new file simultaneously.
- **Fix:** Give `open_db` a keyword parameter `check_same_thread: bool = True` and pass `False` only in `open_test_db()` (or have `run_with_limit` open its DB on the worker thread). In `migrate()`, wrap `CREATE TABLE IF NOT EXISTS schema_migrations` inside `BEGIN IMMEDIATE` / `COMMIT`, and in `open_db()` set `PRAGMA busy_timeout` explicitly before `PRAGMA journal_mode = WAL` (or skip `journal_mode = WAL` when already `wal`).

#### 1.7 Offline guard gaps in `tests/conftest.py` (unguarded loopback DNS, collection-time env, subprocesses)
- **Severity:** `should-fix`
- **Files:** `tests/conftest.py:15-21`, `tests/conftest.py:94-116`, `tests/conftest.py:118-152`
- **Requirements:** `RUN-06`
- **Problem:**
  1. `_getaddrinfo`, `_lookup`, and `_getnameinfo` (lines 94–116) allow loopback lookups unconditionally—missing `if _allow_loopback`—so non-`loopback` tests can resolve `localhost`.
  2. `_SECRETS` and `_PROXIES` are cleared only in the per-test `_offline` fixture (lines 144–145), not in `pytest_configure`, leaving real secrets and proxies visible during module import/collection; `FTP_PROXY`/`ftp_proxy` is also omitted.
  3. Subprocesses spawned by tests (`test_setup.py`, `test_f53_no_secrets.py`) do not inherit Python's `socket` monkeypatches.
- **Fix:** Check `_allow_loopback` in `_getaddrinfo`/`_lookup`/`_getnameinfo` (keeping `host is None` allowed only when `_allow_loopback` is true, or for passive binds). Clear `_SECRETS` and `_PROXIES` (including `FTP_PROXY`/`ftp_proxy`) in `pytest_configure` as well. For subprocess safety, note in `conftest.py` (and `test_setup.py`) that test subprocesses must strip proxy/secret env vars or set a `sitecustomize.py` guard in `PYTHONPATH`.

#### 1.8 Weight: `test_f53_no_secrets.py` spawns a full recursive second `pytest` run of the entire suite
- **Severity:** `should-fix`
- **Files:** `tests/acceptance/test_f53_no_secrets.py:86-108`
- **Requirements:** `RUN-06`
- **Problem:** On every `pytest` run, `test_f53_a_scan_of_the_suite_s_output_finds_none_of_the_fake_secrets` invokes a subprocess `python -m pytest -rA -vv --log-level=DEBUG` across the *entire* repository. By Phase 4, this runs 1,174 tests twice (2,348+ total), doubling runtime and memory pressure on every CI/local run and getting slower with every new phase—even though it only checks Phase 1's 5 fake secrets.
- **Fix:** Scope the subprocess invocation to Phase 1's test files (e.g., `tests/test_setup.py tests/acceptance/test_f51_*.py tests/acceptance/test_f53_*.py` plus any future secret-handling test files, or pass `tests/acceptance/test_f51_*` and `tests/acceptance/test_f53_*`), or run the full-suite output scan as an explicit CI/gate step rather than inside every default `pytest` run.

#### 1.9 Small Phase 1 hardening nits (unscrubbed CLI errors, relative paths in `validate_package_folder`, fixed temp name in `backup_db`)
- **Severity:** `nit`
- **Files:** `src/portraits/cli/__main__.py:230-235`, `src/portraits/delivery/contract.py:198`, `src/portraits/delivery/contract.py:214-219`, `src/portraits/db/store.py:95-97`
- **Requirements:** `IN-11`, `OUT-15`, `RUN-16`
- **Problem:**
  1. `cli/__main__.py:230-235` logs and emits `str(e)` verbatim for unhandled exceptions without scrubbing loaded secrets.
  2. `validate_package_folder("charles-fillmore-1-v1")` uses `Path(path)` without `.resolve()`/`.absolute()`, so `folder.parent.name` is `""` and falsely fails the teacher-folder check.
  3. `backup_db` uses a fixed temp filename `.{dest.name}.tmp` (collisions if two backups overlap) and doesn't create `dest.parent`.
- **Fix:** Scrub any secret values present in `env` before logging/emitting CLI errors; use `folder = Path(path).resolve()` in `validate_package_folder`; use `tempfile.mkstemp(dir=dest.parent, ...)` after `dest.parent.mkdir(parents=True, exist_ok=True)` in `backup_db`.

---

## Phase 2: Teachers and Sources (`phase/1-foundations...phase/2-teachers-sources`)

### "Look hard at" summary
- **Allowlist (`net/client.py`; SRC-01):** External redirects re-check the allowlist and drop `Authorization` across hosts, and pacing/`Retry-After` are clean. However, there are **real allowlist bypasses** via `trust_env=True` proxies, `urlsplit` vs `httpx.URL` parser differences, non-443 ports, and external→loopback redirects (2.1).
- **Licences & credits (`sources/licences.py`, `credits.py`; SRC-02, SRC-11, D-48):** Much improved over the initial rounds, but still has both false-accepts (`PD-not-US`, post-negated PD, multi-entry LoC advisories) and false-refusals on real LoC boilerplate (2.3), plus CC BY/BY-SA credits silently omitting missing links (2.4).
- **Match rules (`commons.py`, `loc.py`, `wellcome.py`; SRC-03..SRC-05):** Contributors are properly excluded on both LoC and Wellcome, and R1/R2/R3 rules are faithful. Real-API bugs will break LoC `lcnaf_id` matching and some LoC/Wellcome/Commons records (2.2, 2.5).
- **Owner's list (`teachers/sync.py`, `enrich.py`; IN-12, IN-13, D-45, D-60):** `authors.csv` is never written to, teacher IDs stay stable on renames, and enrichment no longer overwrites list IDs. Four stateful sync/enrichment bugs remain (2.6).
- **Rights log (`sources/rights_log.py`; SRC-08, SRC-12):** Held items stay held (fixed in F-61) and refusals are remembered. Shared/group photographs overwrite `matched_by`/`matched_to`/`match_evidence` for the first teacher (2.7).
- **Hand-made fixtures / real API guesses:** Five concrete mismatches with live Wikimedia, LoC, Wellcome, and LoC Name Authority APIs (2.2, 2.3, 2.5).
- **Weight:** `wikidata.fetch_person` makes 1–2 wasted API calls per teacher on every sync/survey (2.8).

### Findings

#### 2.1 Allowlist can be bypassed via environment proxies, URL parser mismatch, non-443 ports, and external-to-loopback redirects
- **Severity:** `must-fix`
- **Files:** `src/portraits/net/client.py:147-186`, `src/portraits/net/client.py:390-394`, `src/portraits/net/client.py:453-466`
- **Requirements:** `SRC-01`, `RUN-10`
- **Problem:**
  1. **Proxy bypass (`client.py:455, 463`):** `_http()` sets `trust_env=not key`, meaning `trust_env=True` for *every* non-loopback request. If `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY`, or `~/.netrc` is present in the environment, `httpx` routes requests (and `Authorization` bearer headers) to arbitrary non-allowlisted proxy hosts.
  2. **External-to-loopback SSRF via redirect (`client.py:390-394`):** `_get_following()` checks the redirect `target` against `_Allowlist`, which includes `127.0.0.1:8080` and `127.0.0.1:8188`. A `302` redirect from any allowlisted external HTTPS host to `http://127.0.0.1:8188/...` (ComfyUI) or `http://127.0.0.1:8080/...` (llama-server) is **permitted**.
  3. **URL parser differential & non-443 ports (`client.py:147-186`):** `_Allowlist.check` parses with `urllib.parse.urlsplit` while `httpx` parses with `httpx.URL` (RFC 3986/WHATWG). Inputs containing backslashes (`https://evil.com\@www.wikidata.org/`) or userinfo (`https://user:pass@www.wikidata.org/`) can parse differently between the two, and external HTTPS URLs with non-443 ports (e.g., `https://www.loc.gov:8443/`) are allowed.
- **Fix:**
  - Set `trust_env=False` unconditionally on `httpx.Client` (no proxy is used on the workstation; if one is ever needed, configure it explicitly).
  - In `_get_following()`, refuse any redirect where `_is_loopback(target_host) and not _is_loopback(host)`.
  - Parse and validate URLs using `httpx.URL(url)`, reject any URL with `username`, `password`, backslashes, whitespace, or control characters, require `port in (None, 443)` for external HTTPS hosts, and pass the validated `httpx.URL` object directly to `httpx.Client.request`.

#### 2.2 Real 2026 Wikimedia API change: `thumb.wikimedia.org` missing from allowlist, plus `commons.py` omits `redirects=1` and ignores `Restrictions`/`NonFree`
- **Severity:** `must-fix`
- **Files:** `src/portraits/config.py:100-113`, `src/portraits/net/client.py:34-37`, `src/portraits/sources/registered/commons.py`, `src/portraits/sources/commons.py:143-176`, `src/portraits/sources/commons.py:197-205`
- **Requirements:** `SRC-01`, `SRC-02`, `PIP-21`
- **Problem:**
  1. **Missing `thumb.wikimedia.org`:** In September 2026, Wikimedia moved thumbnail URLs returned in `imageinfo.thumburl` from `upload.wikimedia.org` to `thumb.wikimedia.org`. Because `SOURCE_HOSTS`, `SOURCE_GROUPS`, and `registered/commons.py` only list `upload.wikimedia.org`, every real Commons preview fetch will fail with `HostNotAllowedError`.
  2. **Missing `redirects=1` (`commons.py:143-176`):** Neither `_file_page` nor `_preview` passes `"redirects": "1"` to MediaWiki's `action=query`. When a Wikidata `P18` value points to a renamed/redirected Commons `File:` title, MediaWiki returns a page with no `imageinfo`, and `_page()` silently drops the candidate.
  3. **Ignored Commons restriction metadata (`commons.py:197-205`):** `_candidate` reads only `extmetadata["LicenseShortName"]`. Real Commons files frequently carry `extmetadata["NonFree"]["value"] == "true"` or `extmetadata["Restrictions"]["value"]` (e.g., `"personality"`, `"trademarked"`, `"insignia"`) alongside a PD or CC short name.
- **Fix:** Add `"thumb.wikimedia.org"` to `SOURCE_HOSTS`, `SOURCE_GROUPS` (`"wikimedia"`), `registered/commons.py`, `brain/spec/sources.md`, and `brain/handoffs/workstation.md`. Add `"redirects": "1"` to `_file_page` and `_preview`. Refuse (or pass as a restriction statement to `RightsEvidence`) any Commons file where `extmetadata.NonFree` is `"true"` or `extmetadata.Restrictions` is non-empty.

#### 2.3 Licence classifier false-accepts non-PD/restricted statements and false-refuses real LoC advisories
- **Severity:** `must-fix`
- **Files:** `src/portraits/sources/licences.py:63-165`, `src/portraits/sources/loc.py:184-189`
- **Requirements:** `SRC-02`, `SRC-11`
- **Problem:**
  1. **False-accepts on `PD-*` and post-negated PD (`licences.py:72-82, 124`):** `_negated_public_domain` only checks `\bpublic[\s-]+domain\b` and only looks *before* the match (`clause[:found.start()]`). Meanwhile line 124 matches `^pd\b`. As a result, `"PD-not-US"`, `"PD-unknown"`, `"PD-disputed"`, `"Public domain status unknown"`, `"Public domain in Canada, not in the US"`, and `"Outside the public domain"` all classify as **Tier 1 public domain**.
  2. **False-refusal AND false-accept on real LoC `rights_advisory` (`licences.py:97-100`):** Real LoC records regularly say `"No known restrictions on publication. For information, see 'Copyright and Other Restrictions...' (https://...)"`. Line 98 (`if "restrict" in lowered[len(_NKR):]`) matches `"Restrictions"` in the help link title and **refuses valid Tier 1 LoC photos**. Conversely, because lines 97–100 return *before* lines 102–118, `"No known restrictions on publication; all rights reserved"` or `"... privacy and publicity rights apply"` bypasses all refusal checks and comes out Tier 1.
  3. **OR vs AND semantics across LoC `rights_advisory` entries (`licences.py:153-154`, `loc.py:186`):** `classify_licence` takes `min()` across `evidence.statements` (OR semantics, right for Commons dual-licences). On LoC, `item["rights_advisory"]` is a list of **conjunctive** advisories: if entry 1 is `"No known restrictions on publication."` and entry 2 is `"May be restricted: Information on reproduction rights available in LC P&P Restrictions Notebook."`, `min()` picks entry 1 and silently discards the restriction in entry 2.
- **Fix:**
  - Replace the broad `^pd\b` check with an explicit allowlist of known safe PD templates/tokens (e.g. `pd`, `pd-us`, `pd-old`, `pd-old-70`, `pd-old-100`, `pd-1923`, `pd-us-expired`, `pd-usgov`, `pd-art`, `pd-self`, `pdm`) and explicitly refuse any statement containing `not-us`, `unknown`, `disputed`, `outside`, `privacy`, `publicity`, `personality`, or post-clause negation/hedging (`not`, `unknown`, `unverified`, `except`, `only in`, `outside`).
  - For LoC `"No known restrictions on publication"`, strip only the known LoC boilerplate link suffix (or match `"No known restrictions on publication."` cleanly) and still run the copyright/privacy/publicity/NC/ND checks on the remainder.
  - In `loc.py:186` (or inside `classify_licence` when `evidence.source == "loc"`), treat multiple LoC `rights_advisory` entries as **conjunctive** (join them or refuse if *any* entry carries a restriction/copyright caveat).

#### 2.4 Incomplete CC BY / CC BY-SA credits are silently accepted without source or licence links
- **Severity:** `must-fix`
- **Files:** `src/portraits/sources/credits.py:53-59`
- **Requirements:** `SRC-11`, `D-48`
- **Problem:** `SRC-11` requires every CC BY and CC BY-SA credit line to include the source link (`item_url`) and licence link (`licence_url`). In `credits.py:53-59`, if either field is missing or blank, the `if item_url:` / `if licence_url:` checks silently omit it and still return a non-empty credit string, allowing an incomplete CC attribution to pass into the rights log and package manifest.
- **Fix:** Raise `ValueError("CC BY / CC BY-SA credit requires item_url and licence_url")` whenever `licence_kind in ("cc_by", "cc_by_sa")` and either `item_url` or `licence_url` is blank, and ensure callers treat a missing CC link as refused/held rather than allowed.

#### 2.5 Real external API mismatches in LoC, Wellcome, and LoC Name Authority adapters
- **Severity:** `must-fix`
- **Files:** `src/portraits/sources/loc.py:144-152`, `src/portraits/sources/loc.py:263-265`, `src/portraits/sources/wellcome.py:72`, `src/portraits/sources/wellcome.py:208-235`, `src/portraits/sources/loc_names.py:13`, `src/portraits/sources/loc_names.py:73`, `src/portraits/sources/loc_names.py:83-84`
- **Requirements:** `SRC-03`, `SRC-04`, `SRC-05`, `SRC-06b`, `IN-13`
- **Problem:** Several hand-made fixture assumptions contradict the live APIs:
  1. **LoC `subject_headings` (`loc.py:144-152`):** Real `loc.gov/item/<id>/?fo=json` returns `item["subject_headings"]` as a list of **plain strings** (e.g. `"Fillmore, Charles, 1854-1948"`), not dicts with `{"title", "link": "http://id.loc.gov/authorities/names/..."}`. Consequently, `lcnaf_id` (R1) matching in `loc.py` will never match any real LoC record (only the string fallback R3 at lines 155–163 will run).
  2. **LoC IIIF-only items dropped (`loc.py:263-265`):** `_files()` uses `if entry.get("info"): ... elif mime.startswith("image/") and entry.get("url"):`. On real `loc.gov` responses, a single file entry often carries *both* `"info"` (the IIIF `info.json` URL) and `"url"` (the JPEG/TIFF image URL). Because of `elif`, any entry with `"info"` is never appended to `files`, dropping items that only serve images through IIIF entries.
  3. **Wellcome IIIF size, `accessConditions`, and `410 Gone` (`wellcome.py:72, 208-235`):**
     - Line 231 builds `file_url = f"{base}/full/full/0/default.jpg"`. `full` as the size parameter is deprecated in IIIF Image API 2.1 and invalid in IIIF 3.0; `max` (`full/max/0/default.jpg`) works on both 2.1 and 3.0.
     - Wellcome's Catalogue v2 `DigitalLocation` carries `accessConditions` (status values include `"restricted"`, `"closed"`, `"permission-required"`, `"unavailable"`), which `wellcome.py` never inspects before allowing a file.
     - `fetch_by_id` (line 72) treats HTTP `404` as missing (`None`) but raises `HttpStatusError` on `410 Gone` (a documented Catalogue v2 response for deleted/withdrawn works).
  4. **LoC Name Authority trailing period (`loc_names.py:13, 73, 83-84`):** Real LCNAF headings from `id.loc.gov` frequently end with a MARC period (e.g., `"Fillmore, Charles, 1854-1948."`). Unlike `loc.py:159`, `_name()` and `heading_name()` do not `.removesuffix(".")`, so `_DATES.fullmatch(last)` fails and drops both birth and death years. Also `RECORD_ID` hardcodes `http://` only; accept both `http://` and `https://`.
- **Fix:**
  - Change `elif` to `if` at `loc.py:265` (and if an entry has `info` without `url`, synthesize `file_url` from `info.removesuffix("/info.json") + "/full/max/0/default.jpg"`). Verify real `loc.gov` authority-link fields during Phase 6 recording (e.g., checking `item["names"]`/related authority links if present, or documenting that LoC matches by authoritative name + life dates).
  - In `wellcome.py`: use `/full/max/0/default.jpg`, treat `410` like `404` in `fetch_by_id`, and refuse/hold any location whose `accessConditions` lists a non-open status (`restricted`, `closed`, `permission-required`, `unavailable`).
  - In `loc_names.py`: strip a trailing `.` before matching `_DATES` in both `_name()` and `heading_name()`, and accept both `http://` and `https://` for `@id`.

#### 2.6 Teacher sync & enrichment state bugs (`sync.py`, `enrich.py`)
- **Severity:** `should-fix`
- **Files:** `src/portraits/teachers/sync.py:112-137`, `src/portraits/teachers/sync.py:242-270`, `src/portraits/teachers/enrich.py:68-85`, `src/portraits/teachers/enrich.py:122-123`
- **Requirements:** `IN-12`, `IN-13`, `SRC-06a`, `SRC-06b`, `D-45`, `D-60`
- **Problem:**
  1. **Stale `suggestion` never cleared (`sync.py:113-120`):** When the owner adds the missing IDs/years to `authors.csv` and syncs, `needs_enrichment` becomes `False` so `enrich_teacher` never runs, and `sync_teachers` never clears `teachers.suggestion`. That teacher stays permanently in `suggested-authors.csv` as "waiting for you".
  2. **`dates_from` stays `'resolved_by_tool'` after the owner supplies both years (`sync.py:268-270`):** Unlike line 264 for IDs (`and not (row.wikidata_qid and row.lcnaf_id)`), line 268 lacks `and not (row.born is not None and row.died is not None)`. Even after the owner fills both years into `authors.csv`, `dates_from` stays `'resolved_by_tool'` forever, so `export_suggestions_csv` keeps exporting that teacher indefinitely.
  3. **Owner's valid `wikidata_qid` dropped by `enrich_teacher` if search misses it (`enrich.py:68-85, 122-123`):** If the owner gave a valid `wikidata_qid` in `authors.csv` (already verified by `check_id`), and `wbsearchentities` does not return that Q-id (e.g., alias/spelling difference or >50 results), `enrich_teacher` never calls `fetch_person(client, list_qid)`—instead it sets `reason = "list_id_differs"` and suggests replacing the owner's Q-id.
  4. **Refused `wikidata_qid` not persisted (`sync.py:130-137, 242-253`):** When `check_id` refuses a list `wikidata_qid` (`SRC-06a`), `sync_teachers` stores `wikidata_qid = None` in SQLite while keeping `born`/`died`/`lcnaf_id` and recording no `id_refused` flag. `sync_teachers` reports `eligibility = "none"` for that call, but later callers (`survey_teachers`, Phase 5 pipeline) reading the DB see valid years/`lcnaf_id` and will search the teacher by R3 instead of skipping them.
- **Fix:**
  - In `sync.py`: clear `suggestion = NULL` when `not needs_enrichment(values)` (or when the owner changes IDs/dates); add `and not (row.born is not None and row.died is not None)` at line 268; persist a boolean/text `id_refused` column (or `ids_from = 'refused'`) so `survey` and Phase 5 skip teachers whose list Q-id was refused until the owner fixes `authors.csv`.
  - In `enrich.py`: when `list_qid` is present and not in `people`, call `fetch_person(client, list_qid)` directly instead of treating search absence as `list_id_differs`.

#### 2.7 Rights log corrupts match provenance on shared/group photographs
- **Severity:** `should-fix`
- **Files:** `src/portraits/sources/rights_log.py:203-211`
- **Requirements:** `SRC-08`, `SRC-12`
- **Problem:** Because `candidates` is keyed by `candidate_id = f"{source}:{source_id}"`, `record_original` pops `teacher_id` on updates so the row stays with the first teacher who found the file (ruling F-32). However, it still overwrites `matched_by`, `matched_to`, and `match_evidence` with the *second* teacher's values. If a joint photo of Charles and Myrtle Fillmore is found first for Charles and later for Myrtle, Charles's rights-log row ends up recording Myrtle's Q-id and match evidence.
- **Fix:** When `existing is not None and entry.teacher_id != existing["teacher_id"]`, also preserve `matched_by`, `matched_to`, and `match_evidence` (pop them alongside `teacher_id`), updating only file/licence/verification facts.

#### 2.8 Weight / Politeness: `wikidata.fetch_person` always fetches all P50/P800 works even when unused
- **Severity:** `should-fix`
- **Files:** `src/portraits/sources/wikidata.py:65-73`, `src/portraits/sources/wikidata.py:213-231`, `src/portraits/sources/commons.py:49`, `src/portraits/teachers/sync.py:82`
- **Requirements:** `SRC-09`
- **Problem:** `fetch_person()` unconditionally calls `_with_works()`, which issues a Wikidata search query (`haswbstatement:P50=<qid>`) plus a `wbgetentities` call for work labels. Neither `check_id()` (called for every teacher with a Q-id on every `sync`) nor `commons_candidates()` (called on every `survey` and teacher search) ever reads `person.works`. Only `search_people()` disambiguation in `enrich.py` uses `works`, and even then only when multiple people match the same name. On ~182 teachers this wastes 200–350 extra Wikidata API requests per sync/survey pass.
- **Fix:** Add `include_works: bool = False` to `fetch_person()` (defaulting `False`, with `enrich.py` or `search_people()` calling `_with_works` only when `len(found) > 1` and `key_works` are needed).

#### 2.9 Small Phase 2 nits (`get_json` on 200-OK CAPTCHA HTML, non-UTC timestamp in `survey.py`)
- **Severity:** `nit`
- **Files:** `src/portraits/net/client.py:351-355`, `src/portraits/pipeline/survey.py:138`
- **Requirements:** `SRC-09`, `RUN-03`
- **Problem:** If a source still returns a `200 OK` HTML CAPTCHA page after `MAX_RETRIES`, `get_json()` falls through to `resp.json()` and raises an opaque `json.JSONDecodeError` instead of a clean HTTP/CAPTCHA error. In `survey.py:138`, `runs.started`/`ended` are written with `now.isoformat()` instead of `utc_iso(now)`, breaking uniform text-sortable UTC timestamps across `runs`.
- **Fix:** Check `is_captcha(resp)` (or non-JSON content type) in `get_json()` before calling `resp.json()` and raise `HttpStatusError` (or a dedicated subclass). Use `utc_iso(now)` in `survey.py:138`.

---

## Phase 3: Imaging (`phase/1-foundations...phase/3-imaging`)

### "Look hard at" summary
- **Moved, not rewritten (`src/portraits/imaging/`; STY-07):** Line-by-line comparison against `prototype/recipe.py` confirms `descreen.py`, `crop.py`, `tone.py`, `halftone.py`, `mask.py`, `outline.py`, `compose.py`, `checks.py`, `align.py`, `blend.py`, `versions.py`, and `recipe.py` preserve the exact prototype constants and math (parity overlap 1.000).
- **Decoding (`imaging/io.py`; PIP-22, OUT-05):** Header-before-load megapixel guard and 5 MB shrink loop are present, but EXIF orientation is ignored, Pillow's 89.5 MP bomb threshold conflicts with `max_decode_megapixels = 100.0`, non-raster Pillow plugins (e.g. EPS) are not restricted, and `model_image` / `grey` have RGBA/2D edge cases (3.1).
- **The local chain (`restore/chain.py`, `upscale.py`, `matte.py`; PIP-25, PIP-13, PIP-03, PIP-19):** Alignment, drift refusal, scratch clean-up (with the two extra safety conditions), and original-region matte fallback are well-structured. Issues: ONNX SHA-256 verification is skipped when `sha256` is `None` (3.3), `NaN` drift fails open and empty inset boxes crash (3.4), and YuNet path resolution breaks on a non-editable install (3.2).
- **Same photograph (`imaging/same_photo.py`; PIP-20, D-50):** Faithfully mirrors `prototype/same_photo.py` (64-bit dHash ≤ 2 bits, SIFT at 600 px + mirror + similarity RANSAC at 4 px, `same_min_inliers=40`, `diff_max_inliers=20`). Only internal code duplication with `io.py`/`ops.py` (3.5).
- **Weight:** Clean overall; two minor efficiency/duplication items noted in 3.5.

### Findings

#### 3.1 `decode_image` ignores EXIF orientation, leaves dangerous Pillow plugins enabled, conflicts with Pillow's bomb limit, and `model_image`/`grey` have edge-case bugs
- **Severity:** `must-fix`
- **Files:** `src/portraits/imaging/io.py:62-108`, `src/portraits/imaging/io.py:121-125`, `src/portraits/imaging/io.py:149-157`
- **Requirements:** `PIP-22`, `OUT-05`
- **Problem:**
  1. **EXIF orientation ignored (`io.py:69-108`):** `decode_image` never calls `ImageOps.exif_transpose(im)`. Portrait JPEGs/TIFFs from Commons or LoC carrying an EXIF orientation tag (e.g., 90°/270° camera rotation) decode sideways or upside-down—breaking YuNet face detection and generating rotated viewing copies and model inputs.
  2. **Pillow bomb limit disagrees with `max_decode_megapixels` (`io.py:69-79`):** Pillow's default `Image.MAX_IMAGE_PIXELS` is ~89.5 MP (warning at 89.5 MP, `DecompressionBombError` at 179 MP). That emits spurious `DecompressionBombWarning` on valid 90–100 MP LoC scans and ignores higher/lower `max_megapixels` limits cleanly.
  3. **Unrestricted Pillow formats (`io.py:69`):** `Image.open(io.BytesIO(data))` allows every enabled Pillow format plugin (including `EPS`, which can invoke Ghostscript on untrusted input) instead of restricting to raster formats (`formats=("JPEG", "PNG", "TIFF", "WEBP", "BMP", "GIF")`), and does not guard `width <= 0 or height <= 0`.
  4. **`model_image` keeps alpha (`io.py:149-157`) and `grey()` crashes on 2D/RGBA (`io.py:121-125`):** `model_image` encodes `RGBA` directly instead of dropping/compositing alpha to 8-bit sRGB RGB (33% larger PNGs, forcing extra downscale steps to stay under 5 MB; also crashes if `max_px <= 0`). `grey()` does `a @ _GREY_WEIGHTS` directly, crashing on 2D greyscale or 4-channel RGBA arrays (unlike `prototype/recipe.py:295`).
- **Fix:** Pass `formats=("JPEG", "PNG", "TIFF", "WEBP")` to `Image.open`, guard `width <= 0 or height <= 0`, temporarily allow Pillow up to `int(limit * 1e6)` (or check `width * height > limit * 1e6` before `im.load()` with `Image.MAX_IMAGE_PIXELS` aligned to `limit`), and apply `ImageOps.exif_transpose(im)` right after `im.load()` (before splitting alpha/ICC). In `model_image`, convert `Picture(rgb=picture.rgb)` (opaque 8-bit RGB) and validate `max_px >= 1`. In `grey()`, handle 2D (`return a`) and slice `a[..., :3]` for 4-channel arrays.

#### 3.2 YuNet default model path breaks on a normal (non-editable) workstation venv install
- **Severity:** `must-fix`
- **Files:** `src/portraits/imaging/yunet.py:19`, `src/portraits/imaging/yunet.py:35-38`, `src/portraits/imaging/face.py:16`, `src/portraits/imaging/face.py:51-54`, `pyproject.toml:36-37`
- **Requirements:** `PIP-04`, `RUN-13`
- **Problem:** `yunet.py` resolves relative `paths.yunet_file` (`"models/face_detection_yunet_2023mar.onnx"`) against `_REPO = Path(__file__).resolve().parents[3]`. That works in an editable checkout, but when installed into `/fast/services/portraits/venv` via `pip install .`, `parents[3]` resolves to `.../venv/lib/python3.13/`, where `models/` does not exist—and `pyproject.toml` does not package `models/`. Also `default_model_path()` reads the module-level `SETTINGS` singleton rather than the caller's `Settings` (ignoring `local.toml` overrides to `paths.yunet_file`).
- **Fix:** Package the small (~230 KB) YuNet ONNX file inside `src/portraits/models/data/` (adding `"**/*.onnx"` to `[tool.setuptools.package-data]`) and load it via `importlib.resources` when `paths.yunet_file` is relative (or fall back to `_REPO / p`), and have `default_model_path(settings: Settings | None = None)` read the active `Settings` instance.

#### 3.3 ONNX checksum verification is silently skipped when `sha256` is `None`, CPU threads aren't capped, and BiRefNet output selection is brittle
- **Severity:** `should-fix`
- **Files:** `src/portraits/restore/upscale.py:34-65`, `src/portraits/restore/matte.py:25`, `src/portraits/restore/matte.py:36`, `src/portraits/config.py:190`, `src/portraits/config.py:198`
- **Requirements:** `PIP-25`, `RUN-12`, `RUN-15`
- **Problem:**
  1. `check_model_file()` (line 39: `if sha256:`) skips SHA-256 verification whenever `sha256` is `None`—and both `restore.upscaler.sha256` and `restore.matte.sha256` default to `None` in `config.py`. If the install forgets to populate `sha256` in `local.toml`, a corrupt or wrong ONNX file loads silently.
  2. `open_session()` never configures `onnxruntime.SessionOptions` (`intra_op_num_threads` / `inter_op_num_threads`), so on CPU it spawns threads across all workstation cores (contrary to `brain/handoffs/workstation.md`'s guidance to cap CPU threads).
  3. `matte.py:25, 36` hardcodes `get_outputs()[0]` and `.reshape(n, n)`. Multi-output BiRefNet ONNX exports commonly emit intermediate side outputs first and the refined final matte **last** (`outputs[-1]`), and a wrong-size export raises an unhelpful NumPy reshape error.
- **Fix:** Require a non-empty `sha256` unless explicitly running with a stub/test flag (or have `doctor` fail when `sha256` is `None` and log a loud warning in `check_model_file`). Add a configurable CPU thread cap in `SessionOptions` (e.g., `min(4, os.cpu_count() or 1)`). In `matte.py`, select the final output (`get_outputs()[-1]`)—verified on the real BiRefNet ONNX in F-27—and squeeze `(1, 1, H, W)` explicitly rather than blind `.reshape(n, n)` (resizing from `(H, W)` to `(w, h)`).

#### 3.4 `NaN` drift fails open, degenerate face boxes crash `local_drift`, and `run_chain` leaves `alignment.refused` false on drift refusals
- **Severity:** `should-fix`
- **Files:** `src/portraits/imaging/align.py:141-149`, `src/portraits/restore/chain.py:255-266`, `src/portraits/imaging/recipe.py:93-97`
- **Requirements:** `PIP-13`, `PIP-25`
- **Problem:**
  1. Both `chain.py:263` and `recipe.py:94` check `if drift > most:`. In Python/NumPy, `NaN > 0.7` is `False` (and `np.clip` propagates `NaN`), so a corrupt/NaN optical-flow output silently **passes** the drift gate and gets blended into the portrait.
  2. In `align.py:144-149`, if a face box is out of frame or tiny enough that clamping/insetting produces `x1 <= x0` or `y1 <= y0`, `np.percentile(mag, 95)` raises `IndexError` on an empty slice instead of returning `inf` / refusing the copy.
  3. In `chain.py:256-265`, when alignment succeeds (`alignment.refused == False`) but drift fails, `ChainResult.used` is `False` yet `ChainResult.enhanced.alignment.refused` remains `False`, creating a subtle trap for any caller checking `enhanced.alignment.refused`.
- **Fix:** Guard `if x1 <= x0 or y1 <= y0: return float("inf")` in `align.py:146`; change both drift comparisons to `if not math.isfinite(drift) or drift > most:` (or `if not (drift <= most):`); and set `ChainResult.enhanced` to `None` (or mark its alignment refused) when `not used` (keeping `enhanced_png` separate as `route.py` does).

#### 3.5 Weight: duplicated hashing/SIFT helpers in `same_photo.py` and unnecessary downscale-then-4×-upscale in `chain.py`
- **Severity:** `nit`
- **Files:** `src/portraits/imaging/same_photo.py:57-95`, `src/portraits/restore/chain.py:240-250`
- **Requirements:** `PIP-20`, `PIP-25`
- **Problem:**
  1. `imaging/same_photo.py` duplicates `_grey8`, `_dhash`, and SIFT matching with comments `"kept private until F-39 lands"`, leaving `ops.sift_ransac_inliers` unused by product code.
  2. In `restore/chain.py:240-250`, when a crisp working region is e.g. 1,800 px, `chain.py` shrinks it to `upscale_input_max_px` (1,000 px) and then runs a 4× Real-ESRGAN ONNX model on CPU to expand it to 4,000×4,000 (~192 MB float32, 16+ CPU tiles), only to downscale it right back to 1,024 px for BiRefNet and 1,800 px for ECC alignment.
- **Fix:** Replace `same_photo.py`'s private `_grey8`/`_dhash`/SIFT helpers with calls to `imaging/io.py` and `imaging/ops.py`. For `chain.py`, verify during F-27 workstation benchmarking whether Real-ESRGAN should be skipped (or capped at a smaller output size) when the working region is already crisp and ≥ 1,600 px, or confirm tile latency on CPU is acceptable.

---

## Phase 4: Models (`phase/3-imaging...phase/4-models`)

### "Look hard at" summary
- **Spend (`models/client.py`, `ledger.py`; RUN-04, D-54):** Local calls never write to `spend`, and normal cloud calls check caps before sending and book `usage.cost` (or estimate). However, retries after timeouts do not re-check or book spend, 60 s HTTP timeout is too short for 31B vision / 2K image models, negative/`NaN` costs are unguarded, and the `"night"` cap is keyed to `run_id` instead of the night (4.3). Also ComfyUI `edit_fallback` never checks the worker-card time budget while CPU steps eat into it (4.2).
- **Cloud off means off (`models/client.py`, `restore/route.py`, `net/client.py`; D-79, SRC-01):** **Solid.** With `models.cloud.enabled = False`, `route.py` skips `cloud_edit` (even under `force_route="cloud_edit"`), `ModelClient` refuses any cloud step or `call_image` and never reads `OPENROUTER_API_KEY`, and `HttpClient._Allowlist` omits `openrouter.ai`. (Still fix `trust_env=True` in 2.1.)
- **Same-family rule (`models/draft_check.py`, `models/client.py`; PIP-09):** Works for the default local Qwen → local Gemma alternate path, and `ModelClient.call_json` enforces the family check at call time. **Breaks** if `draft_check` is routed to `cloud` and shares a family with `copy_model` (4.4).
- **Verdicts (`precheck.py`, `draft_check.py`, `same_photo_check.py`; PIP-02, PIP-09, D-50):** `"unsure"` is always treated as `same=True` (`D-50`—verified). Code overrides a model's `"pass"` for `one_person`, `face_fully_visible`, `heavy` damage, `min_face_px`, `allowed_media`, and failing draft criteria. Gaps remain on `face_box` geometry, caption-name matching, and contradictory `score < 4` with `pass: true` (4.7).
- **ComfyUI (`restore/edit_fallback.py`, `net/client.py` `post_file`; PIP-25):** All ComfyUI traffic goes through `ctx.http` (`post_file`, `post_json`, `get_json`, `get`) and `post_file` strictly enforces `models.comfyui.endpoint` on loopback. Missing `/interrupt` on timeout and fixed upload filename (4.9), plus the leftover `#00FF00` green-screen prompt (4.1).
- **Weight:** Clean, focused modules; no unnecessary abstractions.

### Findings

#### 4.1 `enhance_keyed.md` still asks Qwen-Image-Edit and Gemini for a pure-green `#00FF00` background, conflicting with BiRefNet cut-outs
- **Severity:** `must-fix`
- **Files:** `src/portraits/models/prompts/enhance_keyed.md:1-24`, `src/portraits/restore/route.py:31`, `src/portraits/restore/route.py:325`, `src/portraits/restore/route.py:393`, `src/portraits/restore/route.py:425`
- **Requirements:** `PIP-03`, `PIP-13`, `PIP-25`, `D-79`
- **Problem:** `enhance_keyed.md` was copied verbatim from the pre-D-79 prototype (`prototype/prompts/enhance_keyed.md`), when the cloud image model made a chroma-keyed green screen for `key_mask`. Line 24 still instructs both Qwen-Image-Edit-2511 and Gemini: *"Replace everything behind the person with one flat, solid, pure green (#00FF00)..."*. Under D-79 (`PIP-03` withdrew the green cut-out), `route.py:325` runs **BiRefNet** on the returned image instead of `key_mask`. Feeding a neon `#00FF00` chroma-key image to BiRefNet (trained on natural photos) and then converting to luminance via `to_grey()` (`0.587 * G`) turns any 1–2 px green fringe around hair or dark shoulders into a **bright grey/white halo** (`0.587` luminance) that survives into the halftone blend. (Note: `brain/spec/requirements.md` under `PIP-25` also still references `enhance_keyed.md` from `prototype/prompts/`—this is a spec/prompt carry-over from before D-79, not a challenge to D-79 itself.)
- **Fix:** Create `enhance.md` v2 (or bump `enhance_keyed.md` to v2) removing line 24's `#00FF00` replacement—instead instructing the model to keep the original background natural or softly cleaned without replacing it with a solid colour—and update `route.py` and `PIP-25` accordingly.

#### 4.2 Worker-card time budget (`check_time`) is never enforced for ComfyUI `edit_fallback` or `local_chain`, while CPU-only steps consume the GPU budget
- **Severity:** `must-fix`
- **Files:** `src/portraits/restore/route.py:147-159`, `src/portraits/restore/route.py:242-258`, `src/portraits/restore/route.py:367-403`, `src/portraits/models/ledger.py:198-207`
- **Requirements:** `RUN-15`, `PIP-25`
- **Problem:**
  1. `edit_fallback` runs Qwen-Image-Edit-2511 on the worker GPU via ComfyUI (`ctx.http`, up to 600 s per call), bypassing `ModelClient._budget_check`. `route.py` never calls `check_time(self.ctx.db, self.settings, run_id=self.original.run_id)` before launching ComfyUI (or GPU ONNX work in `chain`), so a nightly run that has already exhausted `worker_card.max_minutes_per_night` (240 min) will keep queuing 10-minute ComfyUI jobs.
  2. Conversely, `_Timer.add` (line 154) hardcodes `backend="local"` for *every* `make_copy` sub-step—including pure-CPU steps (`region`, `descreen`, `files`, `align`, `drift`, `limits`, and CPU-provider `upscale`/`matte`)—and `check_time()` (line 203) sums `WHERE backend != 'cloud'`. That bills CPU-only work against the GPU card's 240-minute budget, contradicting `RUN-15` ("Real-ESRGAN and BiRefNet *when set to the GPU*").
- **Fix:** Before calling `edit_locally` in `route.py:edit_fallback` (and before GPU ONNX calls when `restore.providers` uses a non-CPU provider), call `check_time(ctx.db, settings, run_id=o.run_id)` and raise `TimeBudgetReached` when over. Tag pure-CPU steps with `backend="cpu"` (and tag GPU steps as `"local"` / `"worker_card"`), and have `check_time` sum only worker-card backends (`WHERE run_id IS ? AND backend NOT IN ('cloud', 'cpu')`).

#### 4.3 Cloud spend, retry, and night-cap bugs in `ModelClient._send`, `ledger.py`, and `HttpClient` timeout
- **Severity:** `must-fix`
- **Files:** `src/portraits/models/client.py:180-187`, `src/portraits/models/client.py:279-287`, `src/portraits/models/client.py:325-338`, `src/portraits/models/client.py:452-515`, `src/portraits/models/ledger.py:143-146`, `src/portraits/models/ledger.py:198-207`, `src/portraits/net/client.py:31`
- **Requirements:** `RUN-04`, `RUN-15`, `D-54`
- **Problem:**
  1. **Retries after timeout can spend 3× without checking caps or booking cost/time (`client.py:456-515`, `net/client.py:31`):** `HttpClient` hardcodes `TIMEOUT_S = 60.0` for every request—too short for local 27B/31B vision models receiving five 1,600 px PNGs (`draft_check`) and right on the edge for OpenRouter 2K image generation. In `_send()`, `_budget_check` runs **once** before `for attempt in range(retries + 1)` (3 tries). If attempt 1 hits `ReadTimeout` after OpenRouter already billed `$0.30` (or after `llama-server` spent 60 s of GPU time), `except Exception:` books **$0 and 0 s** and immediately retries without re-checking the cap—potentially spending `$0.90` on a single call with only `$0.35` left under the cap. It also blindly retries non-retryable `HttpStatusError` 400/401/402/403/422 responses.
  2. **Returned `cost_usd`/`seconds` drops try 1 on schema/image retries (`client.py:279-287, 325-338`):** When `call_json` or `call_image` retries once for a malformed answer or missing image, both tries are booked in SQLite (good), but the returned `ModelAnswer`/`ImageAnswer` only carries try 2's `seconds` and `cost_usd`, causing `route.py:437-438` (`CopyOutcome.cost_usd` and `.seconds`) to under-report the real cost/time.
  3. **Unguarded `usage.cost` (`client.py:180-187`):** `_reported_cost` does not check `math.isfinite(cost) and cost >= 0`. A malformed negative or `NaN` value would poison `SUM(dollars)` for future cap checks.
  4. **`"night"` cap and `check_time` scoped to `run_id` rather than the night (`ledger.py:143-146, 198-207`):** `RUN-04` and `RUN-15` cap spend at `$10 a night` and GPU time at `240 minutes a night`. Because `_spent(..., "night")` and `check_time()` filter only by `run_id = ?`, a second run started the same night (e.g., manual `portraits run` after an earlier run finished or crashed) gets a brand-new `$10` and 240-minute allowance. Also `check_time` uses `used > limit` instead of `used >= limit`.
- **Fix:**
  - Allow per-request or model-call timeouts on `post_json` (e.g., 180–300 s for model endpoints vs 60 s for source fetches).
  - In `_send()`: do not retry HTTP 4xx (except 408/429); always record elapsed `worker_time` in a `finally` block for local calls; on a cloud timeout or ambiguous network error where the request left the client, either record the estimated cost (marked `estimated=True`) and re-run `_budget_check` before retrying, or do not automatically retry timed-out `call_image` POSTs.
  - Accumulate `total_seconds` and `total_cost` across tries (1, 2) in `call_json` and `call_image`.
  - Require `math.isfinite(cost) and cost >= 0` in `_reported_cost`, falling back to `estimate` otherwise.
  - Scope `"night"` spend and `check_time` to the current UTC (or workstation-local) 24-hour night window (`at >= start_of_night AND at < end_of_night`) in addition to `run_id` (or sum all regular runs since the day's schedule window), and use `used >= limit` in `check_time`.

#### 4.4 Same-family rule crashes when `draft_check` is routed to `cloud`, and `_TARGETS` breaks on a non-editable venv install
- **Severity:** `must-fix`
- **Files:** `src/portraits/models/draft_check.py:37`, `src/portraits/models/draft_check.py:153-157`, `src/portraits/models/draft_check.py:169-185`, `src/portraits/models/client.py:354-367`, `src/portraits/config.py:661-685`
- **Requirements:** `PIP-09`, `RUN-13`
- **Problem:**
  1. **Cloud same-family crash (`draft_check.py:179-185`, `client.py:354-367`):** If `models.steps.draft_check.route == "cloud"` and `cloud_model` happens to share a family with `copy_model` (which `config.py:_check_family_rule` doesn't catch when `copy_model` is `edit_fallback.model`, see 1.5), `_family_and_model()` returns `model = block["alternate"]` (`"gemma-4-31b"`, a **local** model ID). `ModelClient._plan()` still sees `route == "cloud"` and calls `_check_known("gemma-4-31b", cloud=True)`, crashing with `ModelRequestRefused: unknown model id gemma-4-31b (not in models.cloud.prices)`.
  2. **`_TARGETS` breaks outside an editable checkout (`draft_check.py:37`):** Just like YuNet (3.2), `_TARGETS = Path(__file__).resolve().parents[3] / "design" / "portraits" / "targets"` fails with `FileNotFoundError` whenever `nexus-portraits` is installed normally into a venv, because `design/portraits/targets/*.png` is outside `src/` and not in `package-data`.
- **Fix:**
  - Extend `config.py:_check_family_rule` (1.5) so a cloud `draft_check` model can never share a family with *either* `edit_fallback.model` or `cloud.image_model`, and allow `ModelRequest` to carry an explicit `route="local"` when switching to the local `alternate` (or define a `cloud_alternate` if a cloud fallback is wanted).
  - Package the three example PNGs under `src/portraits/models/targets/` (adding `"**/*.png"` to `package-data`, or make `paths.targets_dir` a setting with a packaged default loaded via `importlib.resources`).

#### 4.5 Real API mismatch: strict JSON schemas send `minimum`, `maximum`, `minItems`, `maxItems`, which Anthropic rejects with HTTP 400
- **Severity:** `must-fix`
- **Files:** `src/portraits/models/precheck.py:18`, `src/portraits/models/precheck.py:27`, `src/portraits/models/precheck.py:36-47`, `src/portraits/models/draft_check.py:42`, `src/portraits/models/draft_check.py:65`, `src/portraits/models/client.py:269-272`
- **Requirements:** `PIP-24`, `AC-07`
- **Problem:** `ModelClient.call_json` sends every schema with `"strict": True` to both local `llama-server` and OpenRouter. The configured cloud check models (`config.py:119-120`) are Anthropic Claude Haiku and Sonnet. Anthropic's strict JSON-schema grammar compiler does **not** support numeric bounds (`minimum`, `maximum`) or array length constraints (`minItems`, `maxItems` > 1) and returns HTTP `400` when they appear in strict schemas. `PRECHECK_SCHEMA`, `DRAFTCHECK_SCHEMA`, and `COMPARE_SCHEMA` all include `minimum`/`maximum` (and `PRECHECK_SCHEMA` includes `minItems: 4, maxItems: 4` and `minItems: 2, maxItems: 2`). This will break the side-by-side test (`AC-07`) and any cloud-routed `precheck` or `draft_check` call.
- **Fix:** Strip provider-unsupported constraint keywords (`minimum`, `maximum`, `minItems`, `maxItems`, `minLength`, `maxLength`) from a wire copy of `request.schema` inside `ModelClient.call_json` when building `response_format` for cloud calls (or for all calls, keeping the prompt wording explicit), while continuing to run `jsonschema.validate(parsed, request.schema)` locally against the **full** schema in `_invalid()`. That guarantees compatibility across Anthropic, OpenRouter, OpenAI, Gemini, and `llama-server` without weakening any check.

#### 4.6 Remakes after a heavy-damage `edit_fallback` draft rerun `edit_fallback` instead of advancing to `cloud_edit`, plus `NaN` drift fail-open and over-broad cache key
- **Severity:** `should-fix`
- **Files:** `src/portraits/restore/route.py:335`, `src/portraits/restore/route.py:454-478`, `src/portraits/restore/route.py:506-526`
- **Requirements:** `PIP-10`, `PIP-13`, `PIP-25`, `RUN-03`
- **Problem:**
  1. **Remake route progression (`route.py:454-465`):** `PIP-10` states that *"a remake never reruns the route that made the failed draft; it takes the next one in order: the edit fallback, then the cloud image model if it's switched on."* When `attempt == 0` had `damage="heavy"`, `edit_first` was `True`, so attempt 0 already ran `edit_fallback`. When `draft_check` fails that draft and Phase 5 requests a remake (`CopyOptions(attempt=1, damage="heavy")`), line 465 still loops `for make in (self.edit_fallback, self.cloud_edit):`, running `edit_fallback` **a second time** instead of advancing to `cloud_edit` (or reporting `"no fresh copy"` when cloud is off).
  2. **`NaN` drift fail-open (`route.py:335`):** Same `if drift > most:` bug as 3.4—`NaN` passes.
  3. **Over-broad `make_copy` cache key (`route.py:510-517`):** `_key()` joins all four route models (`upscaler | matte | edit_fallback.model | cloud.image_model`) into one key. Changing `models.cloud.image_model` (even while cloud is off!) invalidates every cached `local_chain` outcome in `step_cache`, violating `RUN-03` (key should reflect only the route/model actually used).
- **Fix:**
  - Add an optional `previous_route: str | None = None` (default `None`) to `CopyOptions` so a remake after `"edit_fallback"` (with no new `try_again` note) advances directly to `(self.cloud_edit,)`, and a remake after `"cloud_edit"` has no route left.
  - Change line 335 to `if not math.isfinite(drift) or drift > most:`.
  - Include only the models relevant to the selected route/order (or cache each route's outcome under its own route/model key) so changing an unused route's model does not invalidate cached local work.

#### 4.7 Verdict & pre-check edge cases (`face_box` geometry, caption names with titles/accents, `draft_check` score vs pass)
- **Severity:** `should-fix`
- **Files:** `src/portraits/models/precheck.py:125-135`, `src/portraits/models/precheck.py:164-182`, `src/portraits/models/draft_check.py:225-234`, `src/portraits/models/draft_check.py:253-272`
- **Requirements:** `PIP-02`, `PIP-09`, `TRI-08`
- **Problem:**
  1. **Invalid `face_box` geometry passes `precheck` (`precheck.py:164-175`):** `precheck()` never checks `box[2] > box[0]` and `box[3] > box[1]`. When `candidate.width is None` (`pending=True`), even an inverted or zero-area box (`[0.5, 0.5, 0.2, 0.5]`) passes; when `width` is known, a zero/negative-height box (`[0.2, 0.6, 0.8, 0.4]`) still passes `face_w >= min_face` and later breaks `landmarks_from_box`.
  2. **Fragile `caption_names` comparison (`precheck.py:125-135, 177-181`):** If the model returns `caption_names: ""` or `"   "` instead of `null`, `names is not None` triggers a false failure `"the caption names someone else: "`. Likewise, real historical captions containing titles (`"Rev. Charles Fillmore"`, `"Dr. Emmet Fox"`), dates (`"Charles Fillmore, 1920"`), or missing accents (`"Emile Coue"` vs `"Émile Coué"`, since `_normal_name` does not strip diacritics via NFKD) will falsely fail valid portraits.
  3. **Self-contradictory `draft_check` criterion scores (`draft_check.py:225-234`):** `draftcheck.md` defines *"pass means 4 or 5"*, but `draft_check.py` only inspects `parsed[name]["pass"] is True`. If the vision model returns `{"score": 2, "pass": true, "note": "blurry face"}`, the draft passes.
  4. **`compare_with_target` ignores `copy_model` (`draft_check.py:253-272`):** Alongside F-62's queued `budget` parameter, `compare_with_target` also accepts no `copy_model` or `run_id`, so comparing an edit-fallback draft against a hand-made target cannot enforce the `PIP-09` same-family switch.
- **Fix:**
  - In `precheck.py`: require `box[2] > box[0]` and `box[3] > box[1]` unconditionally (appending a failure reason otherwise); treat whitespace-only `caption_names` as `None`; NFKD-strip diacritics in `_normal_name` and strip common honourific prefixes (`rev`, `dr`, `mr`, `mrs`, `ms`, `prof`, `brother`, `sister`) and trailing years before comparing (or tell `precheck.md` to return the plain name without titles).
  - In `draft_check.py`: compute `passed = (parsed[name]["pass"] is True) and (score >= 4)` (or record a failure if `score < 4`), and add optional `copy_model`, `run_id`, and `budget` to `compare_with_target` in F-62.

#### 4.8 `same_photo_check` pair cache key omits `model` and `route`, serving stale local verdicts after switching models
- **Severity:** `should-fix`
- **Files:** `src/portraits/models/same_photo_check.py:75-78`, `src/portraits/models/same_photo_check.py:93-97`
- **Requirements:** `RUN-03`, `PIP-20`, `AC-07`
- **Problem:** `_pair_key` computes `cache_key(list(pair), STEP, None, PROMPT_VERSION, None, 0, route=_CACHE_ROUTE)`—passing `model=None` and a constant `route="pair"`. `RUN-03` explicitly requires the cache key to include **the step, the route, and the model**. If the owner upgrades the local model, runs the side-by-side test (`AC-07`), or switches `models.steps.same_photo.route` from `local` to `cloud`, `same_photo_check` silently returns the old local model's cached verdict instead of calling the new model.
- **Fix:** Resolve the active route and model for `same_photo` from `ctx.settings` (`route = block.get("route", "local")`, `model = block.get("cloud_model") if route == "cloud" else s.value("models.local.model")`) and pass both into `cache_key(..., model=model, ..., route=f"pair/{route}")`.

#### 4.9 ComfyUI `edit_locally` does not interrupt a timed-out job on the worker GPU and uses a fixed upload filename
- **Severity:** `should-fix`
- **Files:** `src/portraits/restore/edit_fallback.py:52-63`, `src/portraits/restore/edit_fallback.py:74-95`
- **Requirements:** `PIP-25`, `RUN-15`
- **Problem:**
  1. When `restore.edit_fallback.time_limit_s` expires (lines 90–94), `edit_locally` raises `EditFallbackUnavailable` without calling ComfyUI's `POST /interrupt` (and `POST /queue` delete for `prompt_id` if still queued). The stalled Qwen-Image-Edit job keeps running on the worker GPU while Nexus Portraits moves on to BiRefNet, `draft_check` (which needs the same GPU via `llama-server`), or releases its busy marker for another workstation service.
  2. Line 76 uploads every image to the fixed filename `"portraits-enhance.png"` with `"overwrite": "true"`, which is safe only while strictly one job ever touches ComfyUI.
  3. `_finished_image()` (lines 54–63) does not check `status.get("completed") is False`, so a partial `/history/<id>` entry before completion immediately aborts instead of continuing to poll.
- **Fix:** On timeout (and before raising), send a best-effort `POST {base}/interrupt` (and `POST {base}/queue` `{"delete": [prompt_id]}`) through `ctx.http`, catching errors so the original timeout exception still propagates. Include a short hash of `image` (or `seed`) in the uploaded filename (e.g., `f"portraits-enhance-{sha[:12]}.png"`). In the poll loop, ignore an entry whose `status.get("completed") is False` unless `status.get("status_str") == "error"`.

---

## Suggested Fix Sequence Before Phase 5

1. **Before merging PR #1 (`phase/1-foundations`):** Fix 1.1 (`0640` permissions), 1.2 (`System/reports/`), 1.3 (queue fencing), 1.4 (`read_env` permissions + `paths.env_file`), 1.5 (config URL/family checks), 1.6 (`migrate` `BEGIN IMMEDIATE` + `check_same_thread`), 1.7 (`conftest.py` guards), and 1.8 (scope `test_f53_no_secrets.py`).
2. **Before merging PR #2 (`phase/2-teachers-sources`):** Fix 2.1 (`trust_env=False`, `httpx.URL`, no external→loopback redirects), 2.2 (`thumb.wikimedia.org`, `redirects=1`, `Restrictions`/`NonFree`), 2.3 (licence classifier + LoC conjunctive advisories), 2.4 (CC credit links), 2.5 (LoC/Wellcome/LCNAF API fixes), 2.6 (`sync`/`enrich` state bugs), 2.7 (rights-log multi-teacher provenance), and 2.8 (`fetch_person(include_works=False)`).
3. **Before merging PR #3 (`phase/3-imaging`):** Fix 3.1 (EXIF transpose, Pillow format/bomb hardening, `model_image`/`grey`), 3.2 (package YuNet ONNX / settings path), 3.3 (ONNX SHA-256 + CPU threads + BiRefNet output), and 3.4 (`NaN` drift + inset guard).
4. **Before merging PR #4 (`phase/4-models`) / Fold into F-62:** Fix 4.1 (remove `#00FF00` from `enhance_keyed.md`), 4.2 (ComfyUI `check_time` + CPU vs GPU `worker_time`), 4.3 (timeout/retry spend & night-cap fixes), 4.4 (cloud same-family crash + package targets), 4.5 (strip Anthropic-unsupported schema bounds on the wire), 4.6 (remake route progression + `NaN` drift + cache key), 4.7 (`precheck`/`draft_check` verdict edge cases), 4.8 (`same_photo_check` cache key), and 4.9 (ComfyUI `/interrupt` on timeout).
