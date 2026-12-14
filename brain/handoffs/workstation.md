# Hand-off to the AI-Workstation planning: installing Nexus Portraits

**From:** Nexus Portraits planning (ngunn86/libraryai-portraits), 2026-12-09. **For:** the AI-Workstation planning chat and the workstation's Claude Code, relayed by the owner (O-19).
**Why:** the owner decided the tool runs locally on the workstation, not on a web server (D-75), and is run from a Portraits section in nexus-ai (D-77). Its portraits reach the library as packages the workstation ships, like the books (D-76). It uses local models first (D-79).

**What this asks of the workstation:** an account, folders, a venv, a secrets file, firewall lines, units and a timer, a turn on the worker card, a shared vision model service, two model files (and later ComfyUI), shipping, backups, and the Portraits section in nexus-ai. All of it in the workstation's own terms and under its rules (`CLAUDE.md`, `brain/hermes-architecture.md`, `brain/security.md`). Nothing here asks to open anything to the internet.

**Marks:** **Confirmed** means it follows a pattern already built or decided on the workstation (the source is named). **To verify** means the workstation's planning checks or decides it; our side adapts. **Proposed** is our suggestion; the workstation's planning may choose differently and tell us.

**When:** the tool is being built now, in Claude's cloud workspace (Phases 1–5, then Phase 5b, "the owner's view"; `../plan/build-plan.md`). Please plan alongside it; the install comes after Phase 5b's milestone (D-89), with the one prompt at the end of this file. Nothing on the workstation is needed before then.

## Change log

- 2026-12-09: first version (D-74..D-79).
- 2026-12-09, same round: package folders are `<portrait_id>-v<N>`; no `keys-free` command, exit codes added; the shared model service is `vision-model.service`; shipping by the existing `library-ship` account (no `portraits-ship.service`; Q-30); the trial board is JSON and images, no HTML page; the model files are those already on the box, to verify; `/etc/portraits/local.toml` for local settings.
- 2026-12-09, 23:10: the owner confirmed Python 3.13+ (D-81), shipping by `library-ship` (D-80) and one shared `vision-model.service` (D-82); D-78 and D-79 are fixed.
- **2026-12-12, the owner's view (D-85..D-89):** the install waits for Phase 5b. §6 gains the teachers' pages, versions and downloads, preferred versions, adding and importing teachers (an upload the helper places in `/scratch/portraits-work/imports/`), and queueing (tonight, or a one-off run at a set time, started by the helper). Each portrait now has ten files, nine when no enhanced copy could be made (the cut-out photo, `cutout-1000.png` and `cutout-500.png`); `System/preferred.json` lists the owner's preferred files for the box's other tools. The cut-out stays on the workstation: it is never packaged or shipped (owner, 2026-12-13).
- 2026-12-12, Phase 5 (F-59): §6's request list now points at the tool's `app-calls.json` (three stops, poll as a unit, `ship`, read-only `run --dry-run`, the options of run, survey and trial; the schedule switch is on/off only), and the status fields at `status.schema.json`; the timer state and the shipped record are read by the app, not the tool. **To settle with you:** where `library-ship` records what it shipped — §7 says `/var/log/library-ship/portraits.log`, the tool's notes say `Shipping/` under the archive.
- 2026-12-12, Neon's round 2 (R2-17): the host list in §3 drops `query.wikidata.org` (never used, SRC-06b) and adds bare `loc.gov` (LoC's redirects), matching the tool's `SOURCE_HOSTS`.
- 2026-12-10, after Neon's audit: `thumb.wikimedia.org` joins the tool's host list (§3); model files must have their SHA-256 in the local settings, and the CPU threads setting is `restore.cpu_threads` (§5); YuNet and the example portraits are packaged with the tool.

## 1. What the tool is, in one paragraph

A Python package (`portraits`, from the repo `ngunn86/libraryai-portraits`) with one command, `portraits <command> [--json]`. It reads the teacher list from library-pipeline's `authors.csv` through GitHub, finds public-domain photographs of each teacher from Wikidata, Wikimedia Commons, the Library of Congress and Wellcome, turns each into portraits in the owner's halftone style (code, plus local models for checks, upscaling and the cut-out), and keeps them on the archive drive. Each finished portrait becomes a package folder for the workstation to ship to the library's intake bucket. It then polls the library for the admins' decisions. It is public-domain material throughout: no private content, no email, no Drive, nothing of the owner's.

**Commands** (each answers in JSON with `--json`, for the app): `sync`, `survey`, `run`, `trial` (with `--examples` for the hand-made targets), `deliver`, `poll`, `status`, `doctor` (with `--network` to also reach each allowed host). **Exit codes:** 0 ok, 1 error, 2 usage, 75 busy (another run holds the tool, or the worker card is taken: try later). Long ones (`run`, `survey`, `trial`) run as units; short ones (`sync`, `deliver`, `poll`, `status`, `doctor`) run directly as the `portraits` account. The exact JSON answers are written down by the tool's card F-59 (`brain/plan/features.md`), so the app can be built against them early.

## 2. The account and paths

| What | Where | Mark |
|---|---|---|
| Account | `portraits`: a system account, no login shell, no `sudo`, no `docker`, no Podman; its own group `portraits` | **Confirmed** (the access table's pattern, as `library`) |
| Code | `/fast/projects/libraryai-portraits`, a checkout of a named commit of `main`. Owned by the owner's group with the sticky bit on `/fast/projects`, **readable but not writable by `portraits`** (and not by `harness`) | **Confirmed** (the fix made for library-pipeline's code, `status.md` 2026-12-06) |
| Venv | `/fast/services/portraits/venv`, from the workstation's system Python 3 (3.13 or newer), not writable by `portraits` | **Confirmed** (as `/fast/services/library-pipeline/venv`) |
| Database | `/fast/db/portraits/portraits.db` (SQLite, WAL), owned by `portraits` | **Proposed**; `fast/db` is encrypted, snapshotted and in restic |
| Work files | `/scratch/portraits-work`, owned by `portraits` (downloads, drafts, caches; nothing irreplaceable). Its `imports/` folder takes the CSV files the owner uploads in the app (§6): the helper writes each there, owned by `portraits`, mode 640, and deletes it after a day | **Confirmed** (as `/scratch/library-work`); a dataset or a folder, your choice |
| Portraits and records | `/archive/portraits/`, a new dataset `archive/portraits` (recordsize 1M, encryption from `archive`), owned by `portraits`. Inside: `portraits/<teacher_id>/<portrait_id>/` (the files and `record.json`), `Outgoing/` (packages), `trial/` (trial drafts, never shipped), `System/` (the nightly database copy) | **Proposed**; the owner makes the dataset, as for `archive/library` |
| Secrets | `/etc/portraits/env` (root:portraits, 640), placed by the owner in his own terminal. The installer creates it empty if missing and never overwrites or prints it | **Confirmed** (as `/etc/library-pipeline/env`) |
| Model files | The upscaler's and cut-out's files (§5) where the box already keeps them, or `/fast/models/portraits/`; the shared vision model in its usual place under `/fast/models`. The tool finds each by a path and a SHA-256 in its settings, never a hard-coded name | **Proposed**; `fast/models` has no snapshots (re-downloadable) |
| Logs | journald, through the units. Counts and names only: never a key | **Confirmed** |

**The secrets file holds** (names fixed by the tool's settings, `brain/spec/architecture.md`):
- `GITHUB_TOKEN`: read-only, library-pipeline's contents only (O-9);
- `USER_AGENT_CONTACT`: the app's contact email, required by Wikimedia (O-10; not a secret, kept here so no one edits code);
- `LIBRARY_PORTRAITS_KEY`: the library's portraits key, made in Rev1's Keys screen, for the decisions poll only (O-11);
- `OPENROUTER_API_KEY`: **optional**, only if the owner switches the cloud fallback on (O-4);
- `LIBRARY_API_URL` may also be set here (not a secret): it overrides the setting `library.api_base`.

**Local settings** that differ from the repo's defaults (model addresses and files, the night's time budget, switches) go in `/etc/portraits/local.toml` (root:portraits, 640), written by the installer or the owner, never by the tool.

The tool holds **no** R2 key: shipping is yours (§7).

## 3. Network (O-18: the owner approves)

| Rule | Mark |
|---|---|
| Add `portraits` to `SERVICE_USERS` in `scripts/system/nftables.conf`, so the home network, Tailscale, link-local and mail ports stay blocked | **Confirmed** pattern |
| Out: `meta skuid "portraits" tcp dport 443 accept` (HTTPS only). The hosts change addresses (Wikimedia, loc.gov, GitHub), so, as for `library` and `library-sync`, the limit on hosts is the tool's own allowlist in code (SRC-01): `www.wikidata.org`, `commons.wikimedia.org`, `upload.wikimedia.org`, `thumb.wikimedia.org`, `www.loc.gov`, `loc.gov`, `tile.loc.gov`, `id.loc.gov`, `api.wellcomecollection.org`, `iiif.wellcomecollection.org`, `api.github.com`, the library's API host, and `openrouter.ai` only when the cloud fallback is on | **Confirmed** pattern (`library`'s line); the exact host list is the tool's (to verify against `brain/spec/sources.md` at install) |
| Loopback: add `portraits` to the `service_loopback` jump, with `meta skuid "portraits" tcp dport { <vision model port>, <ComfyUI port> } accept`; name lookups as the other non-Hermes accounts | **Proposed**; ports **to verify** (§5) |
| The shared vision model's port reachable only by `library`, `portraits` and `root` (`oif "lo" tcp dport <port> meta skuid != { "library", "portraits", "root" } drop`), as the memory models' ports are | **Proposed** |
| On the metered backup internet: nothing (the backup chain's allow-list already refuses service accounts) | **Confirmed** |

The library never reaches the workstation: the poll and the shipping are outgoing only.

## 4. Units, the timer, and taking turns (RUN-13, RUN-15)

| Unit | What it does | Mark |
|---|---|---|
| `portraits-run.service` | `portraits run --json` as `portraits`: the queue (requests first, then new teachers, then later runs), then packages for the finished portraits once delivery is on. Clean stop on SIGTERM: finishes the current step, saves its records, exits (`KillMode=mixed`, a stop timeout) | **Proposed** names; settled with our cards F-25 and F-58 |
| `portraits-survey.service` | `portraits survey --json`: the coverage survey (network only, no GPU) | **Proposed** |
| `portraits-trial.service` | `portraits trial --json` (or `--examples`): the recipe trial and the side-by-side test (Phase 6) | **Proposed** |
| `portraits-nightly.timer` | Starts `portraits-run.service` each night, after the library's night (time **to verify**; we suggest 03:00, with your jittered minute). **Installed switched off;** the owner switches it on at the first delivery (F-47). Once the app's routine exists, the routine starts the unit and the timer is removed, as for `library-daily.timer` | **Confirmed** pattern (`plan/library-pipeline-in-hermes.md`) |
| `portraits-poll.service` + `portraits-poll.timer` | `portraits poll --json`: asks the library for decisions and requests and applies them. Light (network and SQLite only, no GPU), a few seconds. After each run and hourly (**proposed**); skips when the library isn't set up yet (O-11 missing) | **Proposed** |
| (shipping) | No unit of ours: the existing `library-ship` account ships portraits too (§7), started after each run and after a Deliver tap | **Proposed** (Q-30) |

These units are written by your planning, never by one of our cards; our cards only fix the commands they run and their exit codes.

**Settings on the long units** (as the library's):
- `Nice=10`, `IOSchedulingClass=idle`, in the low-priority group (processor half B), with a `MemoryMax`; `PartOf=workstation-heavy.target`, so on UPS battery they stop with the rest (`workstation-on-battery`); the survey also `PartOf=workstation-bulk.target`, so it pauses on the metered backup internet. **Confirmed** pattern.
- Hardening: `ProtectSystem=strict`, `ReadWritePaths=/archive/portraits /scratch/portraits-work /fast/db/portraits -/run/workstation/busy.d`, `ProtectHome=yes`, `PrivateTmp=yes`, `NoNewPrivileges=yes`, `EnvironmentFile=` not needed (the tool reads `/etc/portraits/env` itself). No `/dev/kfd` access unless GPU `onnxruntime` is switched on later. **Proposed**.
- Starting options from the app (teachers, how many, "end by 7 a.m.") reach the unit the way the library's do; your helper's choice. **To verify**.

**Taking turns on the worker card** (D-75, RUN-15):
- **Order:** sermon, then music, then the library, then portraits. Portraits are never urgent: a late night costs nothing. **Confirmed** (owner, 2026-12-05, for sermon, music and library; portraits after them, D-75).
- The tool holds `/run/workstation/busy.d/portraits` (with its process id) **only while it is using the worker card** (the vision model loaded for it, or the edit fallback running), not for the whole run, so the weekly restart window isn't held off by a sleeping run. **Proposed**.
- Before each portrait it checks `/run/workstation/call-on` and the other markers (`sermon`, `music`, `enlarge`, `library`), ignoring a marker whose process is gone. If any is there it finishes the current portrait, releases its marker and waits. **Confirmed** pattern (`busy.d/music`, `busy.d/enlarge`, the teachings indexer).
- How the `portraits` account gets to write its marker (a `tmpfiles.d` entry, a group on `busy.d`): as for `library`. **To verify**.
- A **time budget** per night for the worker card (`worker_card.max_minutes_per_night`, 240 by default, checked in F-27) keeps it from taking a whole night.

## 5. The local model servers (D-79)

**The checks** (pre-check, same photograph, draft check, note kind) go to an OpenAI-style endpoint on loopback, with a JSON schema forced on every request and "thinking" off.
- **The workstation's shared `vision-model.service`**, the one library-pipeline plans (its `Local models plan.md`, 4.2: llama-server, ROCm build, on the worker card by its permanent id `GPU-32913b49577f7ed3`, 127.0.0.1 only). One service, two users; no `portraits-model.service`. **Proposed**; **to settle with the library's Part 2** (Q-32).
- **Model:** Qwen3.8-27B with its vision file (`mmproj`); fallback Gemma 4 31B. The library's test may choose Qwen3.6-35B-A3B for its own questions; if the shared service serves that one, the tool uses it too: its model name and address are settings, and our side-by-side test (F-60) checks whatever is actually served. **To verify** which files are already on disk (the library's plan says Qwen3.8-27B is).
- **Shape we suggest:** `vision-model.service`, under a no-network account, with `StopWhenUnneeded=yes` and `PartOf=workstation-heavy.target`, that `library-daily.service` and `portraits-run.service` / `portraits-trial.service` both pull in with `Wants=` and `After=`. It starts when either run needs it and stops when neither does. **Proposed**; the port is yours (8330 looks free; **to verify**). The tool reads the address and model name from its `models` settings, so either answer works.
- **Same-family rule (PIP-09):** a draft whose enhanced copy came from the Qwen-Image-Edit fallback is checked by the alternate model, Gemma 4 31B (`models.steps.draft_check.alternate`), so the checker is never the editor's family. The service needs to be able to serve Gemma 4 31B on request (a second model file, or a swap); **to verify**.

**The enhance chain and the cut-out** run in the tool's own venv through `onnxruntime`, **on the processor by default** (threads capped by `restore.cpu_threads`, default 4, as the speaker cut-out review asked), so they need no GPU access. **Which files, to verify:** your notes show the box has Real-ESRGAN's `realesr-general-x4v3` (as a PyTorch file) and BiRefNet's portrait model, not Real-ESRGAN x4plus or BiRefNet HR matting as ONNX. Our plan:
- **Upscaler:** start from the file the box has (`realesr-general-x4v3`), exported to ONNX with the project's own export script if no official ONNX exists, both hashes recorded. x4plus only if the side-by-side test (F-60) shows it's needed. **To verify.**
- **Cut-out:** BiRefNet's portrait model, as ONNX from the authors' release (the box already tried `BiRefNet-matting-epoch_100.onnx`, `status.md`, 28 Nov). **To verify** which file loads.
- Each file is named in the tool's settings with its SHA-256 (`/etc/portraits/local.toml`); nothing is hard-coded, so swapping a file is a settings change. **The SHA-256 is required:** the tool refuses to load a model file without one. YuNet and the draft check's three example portraits ship inside the tool's package, so nothing needs placing for them.

**The edit fallback, for badly damaged photos: ComfyUI with Qwen-Image-Edit-2511.** It can come later; the tool works without it (the setting is off until it's installed).
- ComfyUI on the ROCm PyTorch already on the box (AMD's ComfyUI-on-ROCm page), under its own no-network account, loopback only (its port **to verify**), on the worker card, started on demand like the vision model. One install could also serve the music and picture plans that wait on ComfyUI (`plan/side-videos.md`). **Proposed**.
- **Check the model card's licence at download:** D-79 has Qwen-Image-Edit-2511 as Apache-2.0, but your own note (`status.md`, image models) found newer Qwen-Image releases non-commercial or API-only. If it isn't Apache-2.0, don't install it; tell us, and the fallback stays off. **To verify.**

**Not to be used, for their licences:** CodeFormer, RMBG-2.0, the 4x-UltraSharp upscalers, FLUX.1 Kontext [dev].

**Downloads** (O-17, the owner approves): official publishers only, a pinned revision, hashes recorded in `runbook/versions.md`, the 7-day rule (rule 12), by the `models` account into `/fast/models`.

**The cloud fallback** (OpenRouter) is off unless the owner places its key (O-4); then `openrouter.ai` joins the allowlist. It never carries anything private: the inputs are public-domain photographs.

## 6. The control line and the Portraits section in nexus-ai (D-77, RUN-14)

**It copies the library section's design** (`plan/library-pipeline-in-hermes.md`). **Confirmed** pattern.
- **The connection:** the app's account (`hermes-app`) asks a small root-owned helper over a socket only it can open (the `ws-control` pattern). Hermes can't reach it. The helper accepts a fixed list of requests and nothing else:
  - **The exact list is the tool's own `src/portraits/cli/schemas/app-calls.json`** (built in Phase 5, F-59), with each call's argv, unit, account, whether it's an owner tap, and the JSON schema of its answer; `docs/nexus-ai-interface.md` explains it in plain words. In short:
    - start a unit: `run` (`--teachers`, `--limit`, `--max-usd`, `--until`), `survey` (`--teacher`), `trial` (`--side-by-side`, `--examples`, `--count`) and `poll` (`portraits-poll.service`);
    - stop a unit: one stop each for the run, the trial and the survey;
    - run directly as `portraits` with `--json`: `sync`, `deliver`, `status`, `doctor` (`--network` optional) and the read-only `run --dry-run`;
    - `ship` (runs `library-ship`, D-80) and the schedule switch, on or off (no call changes its time);
    - **added for Phase 5b** (D-85..D-89; run directly as `portraits` with `--json`): `teachers` with its filters and `teachers --id` (read only); `teacher add|edit|remove`; `teacher import <file>` with `--dry-run` and `--template`; `prefer <portrait> --use original|halftone|cutout`, with `--clear`; `queue add|list|remove`. Entries marked `upload: true` take a CSV from the owner, which the helper places in `/scratch/portraits-work/imports/` and passes as a path;
    - **a one-off run at a set time** (`start_at` on the run call): the helper starts `portraits-run.service` then, with the owner's options (for example a transient timer, `systemd-run --on-calendar`), and can cancel it. **Proposed**; your choice of mechanism;
  - Exit codes: 0 ok, 1 error, 2 usage, 75 busy (another run holds the lock, or no turn on the worker card).
  Extending the library's helper with these, or a twin helper: your choice.
- **Reading:** the app's account gets read-only access to `/archive/portraits/` through a group or an ACL, to show previews and the trial board, and to **serve downloads** of any portrait file (the tool's `teachers --id` answer gives each file's path and download name). Public-domain and openly licensed material, so not private content.
- **Hermes reads, never acts:** Hermes may see the status (proposed: a code-made line in the daily brief, or a read-only status in a family), but never starts, delivers or spends. Those are the owner's taps (rule 5; "a tool that stops work belongs with them" applies to Stop too). No tool for Hermes is needed at first; nothing is added to the always-on text.

**What the section shows** (built by your planning, against F-59's JSON answers and our fixture answers):
- **Status:** from `portraits status --json` (its schema in `src/portraits/cli/schemas/status.schema.json`): running or not, the last run, cloud spend, the worker card, packages, versions, and the "waiting" lists. **What the tool can't see, the app reads itself:** whether the nightly timer is on and its next run (from systemd), and what has been shipped (`library-ship`'s record; until its format is settled, the tool's `not_shipped` count is every package). The cloud switch is a settings change made with Claude, not a button.
- **Buttons:** Sync, Survey, Run (teachers or a count, an end time), Trial, Deliver, Poll now, Stop, and the schedule switch.
- **Waiting for you** (joins the app's one "Waiting for you"): teachers to identify (the tool's suggested ids and dates, with a copy-ready line for `authors.csv`), held originals, anything stuck, a trial or side-by-side board to look at.
- **The trial board** (TRI-05) and the side-by-side boards (F-60): the tool writes JSON plus images under `/archive/portraits/trial/<trial_run_id>/` (`board.json`, `result.json`, the images); the app draws them. No HTML page. One row per original, each contender side by side with its no-blend version, scores, cost and the winner marked. **Portraits on a dark ground,** since the white versions vanish on white; dark mode as everywhere on the box; laid out for the phone. The owner's veto is a word in chat with Claude, not a button.
- **Doctor:** the `portraits doctor` result, in plain words ("All set", or what's missing: a key, a model, the firewall).
- **Teachers** (D-88, RUN-18): every teacher, searchable, with filters (has portraits, on the authors list, added by the owner); each with their portraits counted by status, whether they can be searched or what to add, and whether they're queued.
- **A teacher's page:** each portrait's versions side by side, **on the dark page colour**: the original (its viewing copy), the white and the black-and-white halftones, and the cut-out photo (D-85); a **download** button per file, using the tool's download name; **preferred** chips for each use, `original`, `halftone` and `cutout` (RUN-17), one tap to set or clear; how the photograph was matched (the rule, the source page link, the licence and credit); its status in the library and whether it's the library's main portrait.
- **Add a teacher** (IN-14): a short form (name; years; optional Wikidata and LoC ids; key works, which tell apart people who share a name; a note). The answer says whether the teacher can be searched, or what to add; then "Run now" or "Add to tonight".
- **Import teachers** (IN-15): download the template, upload a CSV, see the preview (new, already a teacher, refused by row), then confirm.
- **The queue** (RUN-19): Run now (chosen teachers), Add to tonight, Run at a set time; the teachers queued for tonight, each with a remove button.
- **Waiting for you** also gains: preferred portraits to choose again (one was turned down), and, for the owner's added teachers, suggested ids and dates as edits to the entry rather than lines for `authors.csv`.

**What it never does:** approve portraits (the library's own queue does), edit `authors.csv` (the owner's added teachers live in the tool, IN-14), touch the secrets file, or ship anything itself.

## 7. Shipping packages (D-76, OUT-15)

- The tool writes each finished portrait as a package: `/archive/portraits/Outgoing/<teacher_id>/<portrait_id>-v<N>/` (N = 1, 2, … counting re-issues of the same portrait) with its files (`white-1000.png`, `white-500.png`, `bw-1000.png`, `bw-500.png`, `original.<ext>`) and `manifest.json` **written last**. A package is never changed; a re-issue is the next version's folder (`-v2`, …), naming the one it `supersedes`. In the bucket: `portraits/<teacher_id>/<portrait_id>-v<N>/`. Contract: `brain/contracts/portraits-package.*` ("nexus portraits package 1").
- **Shipping is yours, as `library-ship` does the books** (library-pipeline's `Library-AI hand-off.md`, 1.2): `rclone copy --immutable --checksum`, the files first, then the manifests in a second pass, into the intake bucket (`library-intake`) under **`portraits/`**, same relative path. Never overwrites; fails loudly instead.
- **Proposed (Q-30):** the existing `library-ship` account gains this second source (read access to `Outgoing/` through a group), in its own shipping step; no separate portraits ship account or unit. One account, one network rule (R2 only), one place for the key.
- **The key** (O-15): a key that can write `portraits/` only, if R2 allows a lasting key limited to a prefix; otherwise `library-ship`'s own intake key, which already reaches only that bucket. **Open** (Q-30): whether R2 can limit a key to the prefix. The owner places it; Claude does the dashboard clicks.
- **Our status needs to know what shipped:** a one-line-per-package log the `portraits` group can read (say `/var/log/library-ship/portraits.log`: package, time, result). **Proposed**.
- The bucket's 60-day rule deletes shipped packages on the library's side; `Outgoing/` keeps its copy on the archive drive.

## 8. Backups (RUN-16)

| What | How | Mark |
|---|---|---|
| `archive/portraits` | sanoid, the archive template (hourly 24, daily 30, monthly 12) | **Confirmed** pattern (`archive/library`, `archive/projects`) |
| A second pool | add `portraits` to `REPLICATE` in `workstation-backup-nightly` (and the restore check), so it's copied raw to `backup` nightly | **Proposed** (one word in one list, as for `projects` and `library`) |
| Off-site | the library's way for now: a Drive copy (proposed: `library-backup`, run as `library-sync`, also copies `/archive/portraits` to a Drive folder `Portraits backup/`); Hetzner later, with the rest | **Proposed** (owner: "backed up in the cloud", D-75) |
| The database | the tool copies it consistently (SQLite's own backup) into `/archive/portraits/System/` at the end of each run, so it rides with the archive's snapshots and copies; `fast/db`'s restic copy of the live file is a second line | **Proposed** (our side builds it) |
| Not backed up | `/scratch/portraits-work`, the model files | **Confirmed** |

## 9. The install script's shape

`scripts/portraits/install-portraits.sh` in the AI-Workstation repo (your planning writes it; the workstation's Claude Code checks it; the owner runs its one line). **Proposed** shape, following the library's installer:

1. **`ws-quiet-check` first;** refuse during a call or a deep job (rule 10).
2. **Re-runnable:** every step checks what already exists (account, datasets, units, timers, nft lines, helper entries) and changes only what differs. Re-running with a newer commit is how fixes are installed.
3. Back up every config it changes (`*.bak-<time>`), and take a snapshot of `archive/portraits` before an update.
4. The account and group; the folders and their owners.
5. The datasets, **made by the owner** (he confirms; the script prints the two `zfs create` lines and waits, or checks they exist).
6. The code at the commit named in the prompt; the venv, with the 7-day rule; `portraits doctor` must at least import.
7. `/etc/portraits/env` created empty (root:portraits, 640) if missing. Never overwritten, never printed. `/etc/portraits/local.toml` with the box's model paths and hashes.
8. The units and timers (`portraits-nightly.timer` **installed off**; `portraits-poll.timer` on); the shared `vision-model.service`'s `Wants=`; later ComfyUI's.
9. The nft lines, validated with `nft -c -f` before loading (rule 8).
10. sanoid, `REPLICATE`, the restore check, the Drive copy; `library-ship`'s second source.
11. The helper's requests and the app's read group.
12. The models, by the `models` account, hash-checked.
13. Check: `portraits doctor --json` as `portraits` (it reports each piece: secrets present by name, folders writable, database migrated, model server answering with the expected model, model files matching the hashes in the settings, User-Agent contact set; `--network` also reaches each allowed host). Then a test of turn-taking with a made-up `busy.d` marker.
14. **Undo**, written into a new runbook: disable and remove the units, timers and helper entries; restore the backed-up nft and backup files; remove the account. **Data stays** unless the owner explicitly says to destroy `archive/portraits`.

## 10. Checks we'd like after the install (Phase 6 then starts)

- `portraits doctor --json` passes as `portraits`.
- The firewall: `portraits` reaches `www.wikidata.org` on 443, and not the home network, Tailscale, or a loopback port outside its list.
- The worker card: with a made-up `busy.d/sermon` marker present, a portraits run waits; with `call-on` present, it waits; on removing them, it carries on.
- The app: Status, Doctor and a Sync tap work from the phone; Hermes, asked to start a run, answers that it's the owner's button.
- Then the owner taps Run for a few teachers (F-27, no delivery).

## 11. Draft: the one install prompt (O-16)

*To be finalised by Portraits planning when Phase 5's milestone merges: the commit and any changes since this draft. The owner pastes it into the workstation's Claude Code.*

> **Planning (Nexus Portraits) → Workstation: please install Nexus Portraits from `ngunn86/libraryai-portraits` at `main` `<commit>`.**
>
> Read first: that repo's `brain/handoffs/workstation.md` (what the tool needs, in your terms), then this repo's `CLAUDE.md` and `brain/hermes-architecture.md`. Rule 12 applies: this is a new install that touches `scripts/` and the firewall.
>
> 1. If `planning/portraits` exists in this repo (`install-portraits.sh`, the units, the nft lines, the helper's requests, the Portraits section), review it against the hand-off and fix what's needed. If it doesn't, write it from the hand-off, on that branch.
> 2. Settle the points the hand-off marks *to verify* (the vision model service shared with the library, the ports, the busy marker's permissions, the R2 key for `portraits/`, which Real-ESRGAN and BiRefNet files the tool loads, Gemma 4 31B for the same-family rule, Qwen-Image-Edit-2511's licence) and write what you chose into the runbook. Tell me any that change what the tool must do.
> 3. Give the owner, in one short list: the two datasets to make, the firewall lines and model downloads to approve (O-17, O-18), and the one `sudo` line that runs the installer (`ws-quiet-check` first).
> 4. After it runs: `portraits doctor --json` as `portraits`, the checks in the hand-off's section 10, and the owner's secrets (`/etc/portraits/env`: he places them; never print the file).
> 5. Leave `portraits-nightly.timer` off. Don't start a run: the owner starts the first one from the app.
> 6. Report back in `status.md` (newest first): what was installed, at which commits, what was checked, anything not done, and undo steps in the new runbook. I'll read it to start Phase 6.
