# F-58 fixtures: delivery packages and answers

**Nothing here is recorded; every stand-in is hand-made.** F-58 makes no request of its own, so its card asks for no recording.

- `f58_helpers.py`: the tests' helpers.
  - Portraits are published with F-24's real `publish_portrait`, from F-24's own fixtures (`tests/fixtures/f24/f24_helpers.py`, loaded read-only: the Charles Fillmore example rendered by F-41, the rights-log rows from F-32's `record_original`), into a temporary store under each test's `tmp_path`.
  - The teacher's row (`TEACHER`) uses the contract sample's values (Wikidata `Q5076387`, LCNAF `n50012345`), illustrations only.
  - **The library's settled items are hand-made rows standing for F-45's records** (F-45 is built after this card): a `requests` row whose `status` is the outcome (`done`, `refused`, `conflict`), or a `library_decisions` row with `status` `conflict`, then a `changes` row of kind `answered` with the item's id. The item ids (`lib-out-000188`...) follow the contract sample's form.
  - `RecordingStore` wraps F-37's store to record each `put` in order, or to stop (a `BaseException`) as the manifest is put.
- `test_f58_command.py` builds GitHub's contents answer for a one-row `authors.csv` (an excluded row, so the sync adds nobody) in the test itself, with a fake token built at run time; it isn't a recording either.
