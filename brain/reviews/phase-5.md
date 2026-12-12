# Review packet: phase 5, pipeline, delivery and the app (2026-12-12)

For Gemini Neon. A review proposes; save your notes beside this file as `phase-5-gemini.md`.

## What to review

The branch `phase/5-pipeline`, against `main`: https://github.com/ngunn86/LibraryAI-Portraits/compare/main...phase/5-pipeline (cards F-11, F-24, F-23, F-25, F-58, F-05, F-28, F-48, F-45, F-59, F-22 and the gate F-26). It turns the parts of Phases 1–4 into a working tool: one teacher end to end, the nightly run and its queue, later runs, delivery packages, the library's decisions and requests, the trial and side-by-side (offline), the nexus-ai interface (`status`, the JSON schemas, `app-calls.json`) and `doctor`. A library stand-in (`tools/library_standin.py`) plays the library for the tests.

## The cards

See [phase-5-notes.md](phase-5-notes.md). The rulings made during the phase are in [../rulings.md](../rulings.md) under Phase 5.

## How it was built and checked

As in Phase 1 ([phase-1.md](phase-1.md)): locked acceptance tests first, a fresh builder, a fresh reviewer, a second look at fix commits, the full suite in a clean venv before every merge. Every model answer comes from a stub or a loopback stand-in server, every source answer from a hand-made recording, and the library is the stand-in; no real network was used.

## What the app will read

[phase-5-json-samples.md](phase-5-json-samples.md): the output of each `--json` command (`sync`, `survey`, `run`, `trial`, `deliver`, `poll`, `status`, `doctor`) on fixture data against the stand-in, with the exit codes (0 ok, 1 error, 2 usage, 75 busy). The schemas are in `src/portraits/cli/schemas/`, the call list in `app-calls.json`, the plain-words guide in `docs/nexus-ai-interface.md`.

## Look hard at

1. **Stopping** (`pipeline/run.py`, `pipeline/teacher.py`, `restore/route.py` `need_card`; RUN-04, RUN-15): can a cap, the time budget, a call on the line or SIGTERM fail to stop the night, or stop it but mark a teacher done that wasn't?
2. **Delivery** (`delivery/package.py`; the package contract, OUT-15): can a package reach `Outgoing/` that fails the contract, be rewritten after it's sealed, or be half-written when the ship runs?
3. **The library's decisions** (`delivery/outbox.py`, `pipeline/requests.py`; the outbox contract, IN-06): can a decision apply twice, a request be answered before it's settled, or the portraits key leak into a log, a file or an answer?
4. **The failure policy** (`pipeline/teacher.py`, `choose.py`, `offers.py`; PIP-11, PIP-14..PIP-17): can a photograph be set aside for a reason that isn't the photograph's (a stop, a network error), or come back after a turn-down that should end it?
5. **Nothing goes live by itself** (D-76): can anything here approve, publish to the library or ship? Can a trial publish or touch `Outgoing/`?
6. **`status` and `doctor`** (`control.py`, `doctor.py`): do they ever write, take the run lock, reach the network without `--network`, or show a secret?
7. **Weight:** anything heavier than the owner asked for.

## Known and already queued

- See "Left for later" in [phase-5-notes.md](phase-5-notes.md).
- Not verified until the workstation (Phase 6): the real sources' answers (the recordings are hand-made), the real models, ComfyUI, `library-ship`, the nexus-ai Portraits section.
