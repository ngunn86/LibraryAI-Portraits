# F-45: blocked on two locked fixtures from other cards

F-45's code is committed (a904126). 61 of F-45's 64 acceptance tests pass, and F-58, F-23, F-57
and F-09 all pass. Four tests fail. Neither fix is in a file F-45 owns.

## 1. F-58's manifest refuses F-23's stub-world teachers (3 F-45 tests)

These three tests fail:

- `test_f45_requests.py::test_f45_a_restoration_note_on_a_waiting_portrait_is_drafted_and_replaces_it`
- `test_f45_requests.py::test_f45_a_try_again_on_an_approved_portrait_is_offered_with_replaces_until_approved`
- `test_f45_requests.py::test_f45_a_try_link_to_a_good_copy_ends_done_with_a_new_portrait`

The request ends `done` as it should. Then `check_done` reads the new portrait's
`Outgoing/<teacher>/<pid>-v1/manifest.json`. That file is never written: F-58's
`make_packages` reports
`failed: teacher/ids_from: None is not one of ['list', 'resolved_by_tool', 'none']` (and the
same for `dates_from`). F-23's `world.py` inserts its teachers without `ids_from` and
`dates_from`. F-58's `package._teacher` copies NULL into the manifest. F-24's `_check_contract`
already treats a missing value as `"none"`.

Either fix works:

- **F-58** (proposed): in `src/portraits/delivery/package.py`, `_teacher`, map NULL `ids_from`
  and `dates_from` to `"none"`, as F-24 does. Checked locally (not committed): with
  `block[k] = block[k] or "none"` for both keys, all 30 tests in `test_f45_requests.py` pass.
  F-26 will need this too, since it reuses F-23's world.
- or F-23's test author sets `ids_from` and `dates_from` in `tests/fixtures/f23/world.py`.

## 2. F-25's stand-in `request` job kind clashes with the real one (1 F-25 test)

`test_f25_queue.py::test_f25_a_queued_request_job_is_claimed_before_queued_teachers` fails
with `ValueError: two job modules define the kind 'request'`. F-25's `add_standin_jobs`
appends `tests/fixtures/f25/jobs/` (whose `f25_request.py` has `KIND = "request"`) to the jobs
package path, beside F-45's real `pipeline/jobs/request.py`, which the card requires. F-25's
`load_kinds` (`pipeline/jobs/__init__.py`) refuses two modules with one kind.

Either fix works:

- F-25's test author makes `add_standin_jobs` replace the path with the real folder minus
  `request.py`, or with the fixture folder plus a copy of `teacher.py`, or gives the stand-in
  another kind;
- or F-25's Owns widens so `load_kinds` lets a module on a later path entry override an
  earlier one.
