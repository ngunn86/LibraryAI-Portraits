# F-58: blocked on two locked tests (the `run_queue` spy)

`tests/acceptance/test_f58_command.py`: `test_f58_nightly_runs_deliver_after_the_run_and_before_the_database_copy`
and `test_f58_nightly_skips_deliver_when_after_nightly_is_off` fail only on their first line,
`assert seen.get("calls") == 1` ("nightly() didn't run the queue through run_queue").

**Why it can't be met.** F-25's built `nightly()` doesn't call `run_queue`: it holds the run lock
and the worker-card turn itself and works the queue with `session.work()` inside its `run` step.
The real `run_queue` takes the same `flock` again on a new open file, so called from inside
`nightly()` it raises `RunBusy` (and would wait for the turn again). The only way to make the spy
count a call is to call `run_queue` from the `run` step and let it fail with `RunBusy`, which the
test would then pass, but a real nightly would never run the queue. That's a work-around, not a
fix, so I didn't do it. `nightly.py` is mine only to add the deliver step; `run.py` is F-25's.

**Everything else in both tests passes.** With the spy moved onto the run step (a scratch copy of
the test, outside the repo, wrapping `portraits.pipeline.run.RunSession.work`), all three of
`test_f58_command.py`'s tests pass: nothing delivered when the run starts, both portraits
packaged, the cursor at the last entry, and the newest `System/` copy holding the packages and
the cursor; with `delivery.after_nightly` off, nothing is delivered.

**Proposed ruling (pick one):**
1. (recommended) The test author moves the spy onto what F-25's `nightly()` really calls to work
   the queue: `RunSession.work` in `portraits.pipeline.run` (or `nightly.run_step` through
   `STEPS`). Only `_wrap_run_queue` changes; the assertions stay.
2. F-25 gives `run_queue` a way to run inside a session that already holds the lock and the turn,
   and its `nightly()` calls it. A larger change to a card under review, for a test's sake.
