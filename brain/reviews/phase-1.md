# Review packet: phase 1, foundations (2026-12-10)

For Gemini Neon. A review proposes; save your notes beside this file as `phase-1-gemini.md`.

## What to review

The branch `phase/1-foundations`: compare https://github.com/ngunn86/LibraryAI-Portraits/compare/main...phase/1-foundations. It turns on the Python package, the offline test setup, settings and secrets, the SQLite records and job queue, the archive file store and the delivery contracts in code. Nothing runs on the workstation yet.

## The cards

See [phase-1-notes.md](phase-1-notes.md): F-01, F-51, F-03, F-37, F-04, and the gate F-53.

## How it was built and checked

Each card's acceptance tests were written first by a separate Claude session and locked; a second session built to them; the conductor ran ruff and the tests in a clean venv on the card's final commit; a fresh reviewer read the commits, and a second fresh reviewer read any fix commits. The gate's tests were written by a fresh verifier. The whole suite also passes with no network at all. Rulings are in [../rulings.md](../rulings.md).

## Look hard at

1. **Secrets** (`src/portraits/config.py`; IN-11, RUN-13): can a key reach a log, an error, `repr`, a file or a `--json` answer? Is the secrets file's permission check right?
2. **The offline guard** (`tests/conftest.py`; RUN-06): can any test reach the network (sockets, name lookups, proxies, subprocesses)?
3. **The queue** (`src/portraits/db/queue.py`; RUN-02, RUN-07): can a job be claimed twice, lost, or written by a worker that lost it? Is `check_same_thread=False` used safely?
4. **The store** (`src/portraits/files.py`; OUT-12, OUT-15): can a file escape the archive root, be overwritten, or land in a sealed package? Can a package change after its manifest is written?
5. **The contracts in code** (`src/portraits/delivery/contract.py`; OUT-15, OUT-16): do they agree with `brain/contracts/check_contracts.py` exactly?
6. **Weight:** anything heavier than the owner asked for ("work reasonably well without bugs").

## Known and already queued

- F-01's loopback test could hang if loopback was down: fixed in F-61 (Phase 2).
- The values the specs don't give in `config.py` (model ids, ports, the library's host, price caps, ONNX file names) are marked "proposed default"; the install sets them.
- Held nits from the reviews (write-once race in the store, symlinks in package folders, `read_text` encoding) are in the phase notes.
