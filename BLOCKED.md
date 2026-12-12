# BLOCKED: F-48, one locked assertion contradicts its own test

Test: `tests/acceptance/test_f48_better_copies.py::test_f48_a_better_copy_of_a_waiting_portraits_original_replaces_it_the_old_one_becomes_replaced_with_replaced_by_set_keeping_its_files`

The test asks for both of these about the replaced (old, waiting) portrait:

1. line 197: `assert h.portrait_files(world, old) == old_files`, where `old_files` is taken after the
   first run, and `f48_helpers.portrait_files` hashes **every** file in the portrait's folder,
   `record.json` included;
2. lines 198-200: `world.record(old)["status"] == "replaced"` and `["replaced_by"] == <new id>`,
   that is, the same `record.json` rewritten (the docstring: "its `record.json` is rewritten
   (F-24's `write_record_json`) to say `replaced` and `replaced_by`").

`record.json` said `"status": "waiting"` when `old_files` was taken, so it can't both keep its
hash and say `replaced`. Everything else in the test passes (status, `replaced_by`, the image
files and original unchanged, the history event, the new portrait's `replaces_waiting`).

Suggested fix (test author): compare the old portrait's files without `record.json`, e.g.
`{k: v for k, v in portrait_files(...).items() if k != "record.json"}` on both sides. OUT-07's
"keeps its files" means the original and the versions; the record follows the status.

The build does the second (rewrites `record.json`), as the docstring, OUT-07 and IN-07 imply.
The other 11 F-48 acceptance tests pass.
