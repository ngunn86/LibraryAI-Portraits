# C4: blocked on a locked test (needs a ruling)

`tests/acceptance/test_c4_teachers.py::test_c4_a_suggestion_fills_whichever_year_is_missing`
(both cases) fails with `AttributeError: module 'b2e_helpers' has no attribute 'suggestion'`
at line 105 (`h.suggestion(conn, "emmet-fox")`). B2E's locked helper module
(`tests/fixtures/b2e/b2e_helpers.py`) re-exports only `open_db`, `insert_teacher`, `teacher`
and `authors_csv` from F-35's helpers; `suggestion` is in `tests/fixtures/f35/f35_helpers.py`
but isn't re-exported. The code is not at fault.

Checked: with `b2e_helpers.suggestion = f35.suggestion` set before the run (in-process, nothing
edited), all four tests in the file pass on this branch.

Suggested fix, by C4's test author (either one line):

- in `test_c4_teachers.py`, read it as `json.loads(h.teacher(conn, "emmet-fox")["suggestion"])`,
  or call `h.f35.suggestion(conn, "emmet-fox")`; or
- add `suggestion = f35.suggestion` to `tests/fixtures/b2e/b2e_helpers.py` (B2E's fixture).
