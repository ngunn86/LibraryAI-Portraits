# BLOCKED: F-17 needs a one-line change in F-04's `src/portraits/db/store.py`

**What fails:** two locked F-17 tests marked `loopback`
(`test_f17_a_request_goes_to_the_local_endpoint_with_response_format_and_no_thinking`,
`test_f17_with_the_local_server_not_answering_it_raises_model_unavailable_after_retries`).
They build the context (and so `open_test_db()`) in pytest's thread, then call the client inside
`h.run_with_limit`, which runs it in a worker thread. F-04's `open_db` uses SQLite's default
`check_same_thread=True`, so the client's first database read raises
`sqlite3.ProgrammingError: SQLite objects created in a thread can only be used in that same
thread`.

**Why F-17 can't fix it:** the connection is made by F-04's `open_db`; the client must use
`ctx.db` (the ledgers and the step cache), and an in-memory database can't be reopened from
another thread. `store.py` isn't in F-17's `Owns`.

**The fix (checked):** in `src/portraits/db/store.py`, `open_db`:

```python
conn = sqlite3.connect(name, timeout=BUSY_TIMEOUT_S, check_same_thread=False)
```

With it applied (temporarily, then reverted), all 52 F-17 acceptance tests pass and the whole
suite passes (214 at the time; nothing else changes). Python's `sqlite3` is built serialized, so
one connection may be used from several threads; the code still uses one connection per job.

**Alternative:** the test author changes the two tests to call the client in the test's own
thread (the `StandInLlamaServer` already runs in its own thread, so `run_with_limit` only guards
against a hang). The builder's suggestion is the F-04 change, since later cards (F-25's runs, the
nexus-ai app's long runs) may well pass `ctx` across threads too.
