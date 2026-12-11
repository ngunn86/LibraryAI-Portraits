# Phase 1 notes: foundations (2026-12-09/10)

The first night of the Claude build (D-74). Phases 1 to 4 were built in one push, by the playbook, with up to about twenty fresh subagents at a time: test authors working ahead on later cards, builders stacked on unmerged dependencies, and a reviewer for every card. These notes cover what Phase 1 taught; [phase-2-notes.md](phase-2-notes.md), [phase-3-notes.md](phase-3-notes.md) and [phase-4-notes.md](phase-4-notes.md) cover the rest. The rulings are in [../rulings.md](../rulings.md).

## What was built

| Card | Built | Acceptance tests |
|---|---|---|
| F-01 | The Python package (`nexus-portraits`), `requirements.lock`, the offline test setup (every outbound connection and name lookup refused, proxies cleared, secrets removed, paths in a temporary folder), the command frame (`portraits <command> --json`, exit codes 0/1/2/75) | 38 (its own setup tests) |
| F-51 | `config.py`: the settings (recipe 0.5.0 with its hash guard, models, routes, budgets, sources), the secrets file, paths, the local settings file | 52 |
| F-03 | The package and outbox contracts in code (`check_against_contract`, `validate_package_folder`), agreeing with `check_contracts.py` on all 67 payloads | 83 |
| F-37 | The archive file store (`ArchiveStore`): write-once files, sealed packages, path checks, no delete | 20 |
| F-04 | SQLite (17 tables in `0001_init.sql`), the crash-safe job queue, the step cache, `backup_db`, `Ctx` and `FakeClock` | 20 |
| F-53 | Gate (verifier): the foundations together on a temporary folder; no fake secret anywhere in the repo or the suite's output | 4 |

Suite on the gate: 245 passed. It also passes with **no network at all** (`unshare -rn`).

## What the reviews caught

- F-01: loopback-marked tests could tunnel out through the workspace's local proxy (proxy variables weren't cleared); four name-lookup functions weren't blocked; one broken command module crashed every command.
- F-04: a slow worker could still write to a job that had been reclaimed by another worker.
- F-37: a portrait could be filed under another teacher's folder.
- F-51: values the specs don't give (model ids, ports, the library's host, price caps, ONNX file names) are now marked "proposed default" in the code.

## Rulings

F-01's not-built tests use a stand-in commands package; import order in locked tests is fixed mechanically (`ruff --fix --select I`, F-01 names `portraits` first-party); `open_db` uses `check_same_thread=False` (one connection per thread); portrait ids start with their teacher id. Details in [../rulings.md](../rulings.md).

## Red runs that weren't the card's code

- Locked tests failed `ruff` on import order in every worktree, because ruff sorted `portraits` differently before F-01 named it first-party. Ruled a plain mistake and fixed mechanically at merge (`card-prep`).
- F-17's tests (Phase 4) needed `check_same_thread=False` in F-04: a builder's `BLOCKED.md`, settled by ruling.

## For the next phases

- The playbook's merge evidence is built by a script; see [../reference/build-process.md](../reference/build-process.md), "Lessons from the first night".
