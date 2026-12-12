# SQLite gotchas

- 2026-12-09 · F-04 · `check_same_thread=False` only lets a connection move between threads; it must never be used by two at once. Each worker thread opens its own connection with `open_db`.
- 2026-12-09 · F-04 · Times are stored as fixed-width UTC text (`…SS.ffffffZ`) so they compare as text.
- 2026-12-10 · F-24 · A portrait id is reserved by committing a `making` row before files are written; a run that stops leaves that row for good. `status` (F-25) and package selection (F-58) must ignore or report `making` rows.
- 2026-12-10 · F-53 · Nothing in Phase 1 creates `System/` before `backup_db`; F-25's nightly copy must create it.
- 2026-12-10 · Neon B1b · Switching a new file to WAL fails "database is locked" at once, without the busy handler, when two connections open it together: `open_db` retries the switch until `BUSY_TIMEOUT_S`. The thread guard is on by default again; production code that works in threads opens its own connection per thread (only `open_test_db` turns the guard off).
- 2026-12-10 · Neon B4a · Phase 5's run creator must set `runs.started` when it inserts a run: the night caps count everything in the run's night window, found from its start.
