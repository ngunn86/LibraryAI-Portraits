# Contracts

The files the tool shares with Library-AI Rev1. Each contract has one owner, the party that defines it; the other conforms to it. Since D-76 (2026-12-09) portraits are **pushed** to the library through the workstation, and the library's decisions come back by **the tool polling** the library. The plain-words guide to both is [portraits-package.md](portraits-package.md).

## Current

| Contract | Files | Defined by | Written by | Read by | Status |
|---|---|---|---|---|---|
| **The delivery package** (OUT-15) | [portraits-package.schema.json](portraits-package.schema.json), [sample](portraits-package.sample.json) | This project | The tool writes `manifest.json` (and an answer per finished request); the workstation's ship account copies packages to the intake bucket | The library | **"nexus portraits package 1", draft 1** (2026-12-09). Proposed to Rev1; not yet adopted |
| **The decisions outbox** (OUT-16) | [portraits-outbox.schema.json](portraits-outbox.schema.json), [sample](portraits-outbox.sample.json) | Proposed by this project; **Rev1 owns it once adopted** (it serves the route) | The library serves `GET /api/v2/portraits/outbox` | The tool polls it with the portraits key | **"nexus portraits outbox 1", draft 1** (2026-12-09). Proposed to Rev1; not yet adopted |
| The check | [check_contracts.py](check_contracts.py) | This project | — | — | Checks both schemas, their samples (and a re-issue made from one) and 58 payloads that must be refused |

The hand-off that asks Rev1 to adopt them is [../handoffs/library-api.md](../handoffs/library-api.md).

## Rules

- **A package is never changed** once made. A re-issue of the same portrait is a new package, the next version (`<portrait_id>-v2`, `-v3`, …), naming the one it `supersedes`; a remake is a new portrait id (OUT-11).
- **The contract strings change only on a breaking change** (`... package 2`, `... outbox 2`). Within version 1, changes are additive: new optional fields only, and readers ignore fields they don't know.
- **The schema files are the source.** The tool's `delivery/package.py` and `delivery/outbox.py` validate against them with `jsonschema` (F-03, F-58, F-45), and Rev1 copies them unchanged, with the commit.
- **Run the check after any change** to a schema or a sample:

  ```
  python3 brain/contracts/check_contracts.py
  ```

  It needs Python 3.10+ and `jsonschema` 4.18 or later, and runs offline. It prints `fails 0` and exits 0, or names each failure and exits 1.

## Kept for history

| File | What it was | Status |
|---|---|---|
| [teachers-csv.md](teachers-csv.md) | The first teacher list, `teachers.csv` | Superseded (D-45): teachers are synced from library-pipeline's `authors.csv` (IN-12). Kept here as the list's form |
| [withdrawn/portraits-api.openapi.json](withdrawn/portraits-api.openapi.json), [plain words](withdrawn/portraits-api.md), [samples](withdrawn/portraits-api.sample.json), [check_api.py](withdrawn/check_api.py) | The portraits API (draft 8, 2026-10-23): the tool served it on Northflank, and the library pulled from it and sent decisions back (D-37, D-44) | **Withdrawn 2026-12-09, D-75, D-76:** the tool runs on the workstation and serves nothing. Its `Portrait`, `File` and `Source` fields live on in the package; its `Decision` and `NewRequest` shapes and reason codes in the outbox |
| [withdrawn/requests-and-status.md](withdrawn/requests-and-status.md) | `requests.json` and `status.json` in a shared folder | Withdrawn 2026-10-19 (D-37, D-38, D-44); the outbox replaces them now |
| [withdrawn/delivery-folder.md](withdrawn/delivery-folder.md) | A shared Google Drive delivery folder | Withdrawn 2026-10-19 (D-31, D-42); the package is its successor, through the intake bucket, not Drive |
| Rev1's `portraits.manifest.schema.json` | The library's first record shape (2026-10-17) | Replaced by the package; Rev1 retires its copy when it adopts the package |
