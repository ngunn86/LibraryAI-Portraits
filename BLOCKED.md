# B4B: one locked test of another card needs a ruling

`tests/acceptance/test_f55_local_flow.py`, line 125 (F-55, locked):

    assert all(r["backend"] == "local" for r in enhance)

Neon 4.2's accepted fix (and B4B's locked `test_b4b_time_budget.py`) books every CPU-only
`enhance.*` step `backend='cpu'`, so this line now fails; nothing else in that test does.
Suggested change, by F-55's test author under a ruling: every `enhance.*` row is `cpu` or a
worker-card backend (with the default CPU provider, all `cpu`), e.g.

    assert {r["backend"] for r in enhance} <= {"cpu", "local"}

The fix itself is done and committed; only this line waits.
