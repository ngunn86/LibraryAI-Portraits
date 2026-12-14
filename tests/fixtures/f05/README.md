# F-05 fixtures: the library stand-in's packages, answers and outbox items

**Everything here is hand-made; nothing is recorded.** F-05 makes no request to any outside host:
the stand-in plays the library on `127.0.0.1`, and the tests reach it only there.

- `f05_helpers.py` loads `tools/library_standin.py` by file path and builds what the tests feed it.
- **Packages** are the contract's own samples (`brain/contracts/portraits-package.sample.json`
  and the re-issue `REISSUE` in `check_contracts.py`), read through F-03's helpers
  (`tests/fixtures/f03/cases.py`, read-only). `build_package_folder` writes small made-up file
  contents and rewrites each listed file's `sha256` and `bytes` to fit them.
- **Portraits the samples don't have** (`charles-fillmore-2`, `-3`, `-5`, `-6`) are the first
  sample's manifest with its portrait id, package, photograph id, `made`, `replaces` and
  `replaces_waiting` changed (`variant`), each checked against the contract before use.
- **Answers** are the contract sample's three answers, plus two written in the tests (one for an
  item the stand-in never sent, one that fails the contract).
- **Outbox items** are added in the tests through the stand-in's `add_decision` and
  `add_request`; the item ids `lib-out-000187`... follow the contract sample's form.
- The portraits key is built at run time (`standin_key()`); no secret-shaped literal is kept.
