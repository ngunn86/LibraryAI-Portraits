# Phase 5 notes: pipeline, delivery and the app (2026-12-12)

Built in one session, as Phases 1–4 were ([phase-1-notes.md](phase-1-notes.md)): a test author wrote each card's locked tests first, often before its dependencies were merged (reading their locked tests on their branches); a fresh builder built to them, stacked on its dependencies' branches; a fresh reviewer read the card's commits; a second reviewer read any fix commits; the conductor ran the full suite in a clean venv before each merge.

## What was built

| Card | Built | Acceptance tests |
|---|---|---|
| F-11 | Candidates: gather, previews, group copies of one photograph, order (built on 2026-12-10, rechecked on `main` after Neon's two rounds) | 7 |
| F-24 | Publishing a portrait locally: the files, the record, the history (same) | 14 |
| F-23 | One teacher end to end: choose photographs by date spread, pre-check, download to scratch, draft, check, publish; the failure policy (3 portraits, 6 drafts, 12 pre-checks; what is set aside, skipped or retried) | 30 |
| F-25 | The queue, the nightly, turns on the worker card (markers, call-on), the run lock, stops at every cap and the time budget, resume, the run report, `portraits run` | 35 |
| F-48 | Later runs: better copies of a photograph, a turned-down photograph's one comeback, full teachers' monthly look, the library's corrections carried forward | 12 |
| F-58 | Delivery packages: files first, manifest last, checked against the contract, never rewritten; answers to the library's requests; `portraits deliver`; the nightly's deliver step | 11 |
| F-45 | The library's decisions and requests: the poll (cursor, paging, the key), decisions applied once, requests queued first and answered when settled; `portraits poll`; the poll step | 62 |
| F-05 | The library stand-in (`tools/library_standin.py`): takes packages from an intake folder, checks them like the library, serves the outbox | 10 |
| F-28 | The trial and the local-versus-cloud side-by-side, offline: the trial set, contenders, the winner rule, boards, budgets | 24 |
| F-59 | The nexus-ai interface: `status`, the JSON schemas of every `--json` answer, `app-calls.json`, `docs/nexus-ai-interface.md` | 44 |
| F-22 | `doctor` (every install check, nothing written, the network only with `--network`), `status`; the nightly writes `System/rights-log.csv` | 27 |
| F-26 | **Gate:** one story through the real commands against the stand-in — six teachers sync, a night publishes and packages, the stand-in takes them, decides and asks, the poll brings it back, the next night answers — with seam checks (no unknown request id in a package, answers only once settled, a cap stops the night cleanly, no secret anywhere) | 7 |

Full suite at the gate: **2,377 passed** (1 deselected: the live mark).

## What the reviews caught

Every card but F-23, F-22 and F-26 needed fixes after its builder said done; all were fixed and given a second look.
- **F-25:** a stop swallowed inside a teacher's job marked the job done, so the teacher counted as searched and the run went on; worker-card steps (ComfyUI, on-card upscale and matte) didn't honour a call on the line or a stop (ruled: a hook in `need_card`).
- **F-58:** `portraits deliver` took no lock, so it could clash with the nightly's deliver step on one package.
- **F-45:** a missing portraits key showed as an error in every run (ruled: "skipped"); a `try_link` naming a live portrait was treated as a remake.
- **F-48:** turned-down offers came back; offer pre-checks escaped the run's cap.
- **F-28:** a resumed trial could let a cached (so $0) cloud route beat the free local ones; a stopped side-by-side still gave verdicts.
- **F-59:** `status`'s look at the run lock briefly held a lock, which could make a starting nightly exit as busy (now it reads `/proc/locks`).
- **F-05:** the stand-in crashed on restart and accepted packages naming items it never sent.

## Rulings

Twenty-odd, mostly where two cards' locked tests met (each in [../rulings.md](../rulings.md), Phase 5): originals download to scratch; the nightly's spy and step list; the poll skipped without a key; `try_link` as a replacement; the rights-log file written nightly (SRC-12, found missing by the gate's test author); F-54's recording scan scoped to Phase 2.

## How it ran

- **The merges were the slow part.** The full suite grew to about 2,370 tests and took up to 15 minutes per merge on the workspace's two cores, so twelve merges took most of the session; agents (up to about seven at once) waited on them.
- **Stacking worked:** builders started on merges of their dependencies' unmerged branches; a dependency's late fix was merged in once.
- **Two red suites stopped merges, as they should:** F-22's recordings tripped F-54's whole-repo scan (ruled), and nothing else.

## Left for later (nits; none blocks)

- F-23: a download refused for good (an unsupported format) is retried every run instead of being set aside; `choose` reads the global settings.
- F-05: after a restart, restored portraits come back "waiting"; a bad saved answer file stops the restore.
- F-22: the rights-log row count counts lines, not CSV rows.
- F-59: `not_shipped` counts every package until `library-ship`'s record format is settled (with the workstation's planning).
- F-28: TRI-08's measures against the hand-made targets (for F-29's examples) aren't built by any card yet; F-29 or F-50 in Phase 6 takes them.
