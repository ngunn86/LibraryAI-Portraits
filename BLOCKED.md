# D3: one test outside Owns needs a ruling

`tests/unit/test_f25_run_edges.py::test_f25_no_turn_keeps_a_run_row_that_says_so` (F-25's builder unit test, not locked) fails after Neon 5.7's accepted fix, which it contradicts.

- Its last line asserts `h.jobs(world.ctx.db) == []  # nothing synced or queued without a turn`.
- The accepted fix (triage 5.7, D3) says the nightly holds the worker card only for its run step, and that sync, poll, deliver, backup and the rights log still run with no turn. D3's locked test `test_d3_with_no_turn_tonight_the_nightly_still_syncs_polls_delivers_backs_up_and_writes_the_rights_log` expects the teachers synced. So the queue step now queues the three due teachers, and their jobs stay `queued` for the next night.

Everything else in that test still holds (exit 75, "no turn tonight", the run row stored as `no_turn` and ended).

**Proposed change** (one line, for whoever owns the file to make):

```python
    assert {j["status"] for j in h.jobs(world.ctx.db)} <= {"queued"}  # queued, none begun
```

No product code is blocked: every D3 test passes, and the other tests named pass.
