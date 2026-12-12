# The nexus-ai interface: what the Portraits section calls and shows

For the workstation's planning, which builds the Portraits section of the nexus-ai app (D-77, RUN-14). The tool has no web pages and no server: the app reaches it only through the workstation's control helper, and the tool answers each call with one JSON object.

The machine-readable versions of everything here sit beside the tool's code, in `src/portraits/cli/schemas/`:

- **`app-calls.json`**: the fixed list of what the app may call. The control helper accepts these and nothing else.
- **`answer.schema.json`**: the envelope every `--json` answer comes in.
- **`<command>.schema.json`**: each command's result (`sync`, `survey`, `run`, `trial`, `deliver`, `poll`, `status`, `doctor`).
- **`status.schema.json`**: the status answer (`portraits status --json`, built by `control.status()`).

If this page and those files ever disagree, the files win.

## How every call answers

Every command prints one JSON object on standard output (its logs go to standard error):

- `{"ok": true, "command": "<name>", "result": {...}}`, the result as its `<command>.schema.json` describes it; or
- `{"ok": false, "command": "<name>", "error": {"code": "...", "message": "..."}}`. A failed `doctor` also carries its `result`, so the section can show which checks failed.

The exit codes (listed in `app-calls.json` too):

| Code | Meaning |
|---|---|
| 0 | done |
| 1 | error: the answer's `error` says what failed |
| 2 | usage error: a flag or value the command doesn't take |
| 75 | busy: another run holds the lock, or the worker card has no turn free; try later |

## What the app may call

Each entry in `app-calls.json` is either an **owner tap** (`owner_tap`: it starts something, spends, writes or ships, so it runs only when the owner taps it) or **read only** (`read_only`: safe any time). **Hermes may use only the status** (`hermes: true`): it never starts, delivers, ships or spends; those are the owner's taps.

### Read only

| Tap or view | What runs | Hermes |
|---|---|---|
| Status | `portraits status --json` | yes |
| Doctor | `portraits doctor --json`, optionally `--network` (also asks the sources and the library, a read only) | no |
| Run plan | `portraits run --dry-run --json`: what the next run would do, with its estimated cloud spend and worker-card time; changes nothing | no |

### Owner taps

| Tap | What the helper does |
|---|---|
| Run | starts `portraits-run.service`, which runs `portraits run --json`, with the owner's choices among `--teachers ID[,ID...]`, `--limit N`, `--max-usd N` and `--until HH:MM` (UTC) |
| Stop | stops `portraits-run.service`; the run finishes its current step, saves its records and exits |
| Trial | starts `portraits-trial.service` (`portraits trial --json`, with `--side-by-side`, `--examples` or `--count N`); it may spend on the cloud, under its own budget |
| Stop trial | stops `portraits-trial.service` |
| Survey | starts `portraits-survey.service` (`portraits survey --json`, or `--teacher ID` for one teacher); network only, no worker card |
| Stop survey | stops `portraits-survey.service` |
| Poll now | starts `portraits-poll.service` (`portraits poll --json`): asks the library for its decisions and requests and applies them |
| Sync | runs `portraits sync --json` directly: reads the teacher list (`authors.csv`) through GitHub |
| Deliver | runs `portraits deliver --json` directly: makes the packages and answers waiting in `Outgoing/` |
| Schedule on / off | switches `portraits-nightly.timer` on or off |
| Ship | the workstation's shipping step, run by the existing `library-ship` account (proposed, Q-30, D-80): it copies `Outgoing/` to the library's intake bucket. The tool never ships anything itself |

The units, the timer, the control helper and the shipping step are the workstation's to write (RUN-13); the tool only fixes the commands they run and their exit codes. A run's options reach its unit the way the library's do (the helper's choice).

Two things RUN-14 mentions are **not** tool calls: the nightly timer's time (the timer's own setting), and switching the cloud fallback (`models.cloud.enabled` in the local settings file, a settings change the owner approves).

## What the section shows

From `portraits status --json` (the field names are `status.schema.json`'s):

- **Running or not** (`running`): the run, since when, the teacher in progress and its step, and whether the tool holds its worker-card marker (`busy.d/portraits`). A run is going only while it holds the run lock; `running` is null otherwise, even if a killed process left a run without an end. While the lock is held with no run on record (a Deliver tap, the nightly's first steps), `run_id` and `since` are null.
- **The last run** (`last_run`): when it started and ended, why it stopped (`stopped_by`, null when it finished its queue), and its counts: teachers done, portraits made, photographs set aside, teachers skipped, packages, errors and its cloud spend. The full report is in the archive's `System/reports/` folder.
- **Cloud** (`cloud.enabled`): whether the cloud fallback is on.
- **Spend against the caps** (`spend`): tonight's, this month's and the first pass's dollars, each with its cap, and the first pass's state. Trials spend under their own budgets, which none of the three counts.
- **Worker-card time tonight** (`worker_card`) against its nightly budget, in minutes.
- **Packages** (`packages`): packages and answers made, and how many packages aren't shipped yet.
- **Versions** (`versions`): the recipe and the code.
- **Waiting for you** (`waiting`, joins the app's one "Waiting for you"):
  - teachers to identify, with the tool's suggested ids and dates for `authors.csv` (IN-13);
  - held originals, whose licence needs the owner (SRC-02);
  - bad rows in the authors list, from the last run (IN-02);
  - stuck jobs: failed, or running but not heard from for over an hour;
  - the library's items that couldn't apply (conflicts, invalid items) and requests the tool refused (IN-06..IN-08);
  - portraits whose record failed (OUT-04);
  - changes not yet made into packages, including any the contract's validator refused (OUT-15);
  - the latest trial or side-by-side board (`board`), with the paths of its `board.json` and `result.json` under `/archive/portraits/trial/<trial_run_id>/` (TRI-05, AC-07). The app draws the board from them; there is no HTML page.

**Doctor** shows `portraits doctor --json` in plain words: "All set", or each failed check by name (a missing key, a model file, a folder, the model server).

**Portraits show on the dark page colour.** The white versions are invisible on white, so every portrait, preview and board image is shown on the dark page colour `check_page_rgb` from the tool's settings (default RGB 28, 30, 38), in dark mode as everywhere on the box, and laid out for the phone.

## What the status can't show yet

- **Whether the nightly timer is on, and its next run.** The timer is the workstation's unit, which the tool can't see; the section reads it from systemd.
- **What has shipped.** The ship job records what it shipped in the archive's `Shipping/` folder, but the form of that record isn't settled yet (Q-30, hand-off section 7). Until it is, `packages.not_shipped` counts every package made. The schema already allows it to be null, meaning "not known": the section should show null as unknown, not as zero.

## What the status never does

It reads the database, the settings, the run lock, the marker and the trial folders, and nothing else: no network request, no model call, no write, so it can run while a run holds the database. No key appears in its answer: wherever a stored text (a job's error, say) quotes a key's whole value, the status shows `[secret]` in its place.
