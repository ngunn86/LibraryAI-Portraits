# F-59 fixtures: the status's fixture database

**Everything here is made by hand, in code; nothing is recorded.** F-59 makes no request to a source or the library, so there is nothing to record.

- `f59_helpers.py`: the fixture database (`make_fixture_db`), built row by row as the cards that own each table write them (F-25's run reports, F-31's teachers, F-32's held originals, F-45's decisions and requests, F-58's packages and `deliver_cursor`, F-17's ledgers, F-28's trial runs), with made-up teachers (`ada-identified`, `bea-unknown`, ...), item ids (`lib-f59-000001` ...) and trial ids; the status context (`status_ctx`) with the test's own paths, a fake clock at 2026-12-12 04:00 UTC and ports that record and refuse any call; the command schemas' loader and checks; fake secrets built at run time (never written whole in a file).
- The commands' `--json` outputs are made by running each command on its own card's fixtures, read-only: `tests/fixtures/f31/`, `f38/`, `f25/`, `f28/` (over F-23's world), `f58/` and `f45/`.

What the fixture database holds, and what `status` should make of it, is listed in `fill_fixture_db`'s comments and in `test_f59_status.py`'s docstring.
