# BLOCKED: F-28's trial-set test still expects the examples in design/portraits/

Batch D4, Neon 5.9. Everything else in D4 passes; one locked F-28 test contradicts the ruling.

- **Test:** `tests/acceptance/test_f28_trial_set.py::test_f28_the_set_picked_from_a_fixture_survey_report_covers_every_case_in_tri_02`, lines 121 and 123:

  ```python
  assert item.original.parent == DESIGN / "originals"
  assert item.target == DESIGN / "targets" / f"{item.teacher_id}.png"
  ```

- **Ruling (2026-12-12, Neon D4):** `load_examples()` reads the packaged examples (`portraits.models/originals` and `targets`), not `design/portraits/`. D4's own locked test (`test_d4_load_examples_reads_the_packaged_examples_not_the_checkouts_design_folder`) asserts the examples are **not** under `design/`.
- The test author's commit a1cc92f ("D4: F-28's examples test follows 5.9") changed the module docstring and `test_f28_load_examples_...`, but missed these two lines in the set test. They can't pass alongside D4's tests.
- **Suggested change (the test author's):** compare with the packaged folder, for example `packaged = Path(str(importlib.resources.files("portraits.models")))`, then `item.original.parent == packaged / "originals"` and `item.target == packaged / "targets" / f"{item.teacher_id}.png"`, as the changed `test_f28_load_examples_...` already does.

Results on f49cb96 (PYTHONPATH=src, /home/claude/venvs/final): D4's 13 tests pass; F-28's (trial, side-by-side, trial set, rules), D3's turns, F-25's turns and D3's review edges: 56 passed, and only this one fails.
