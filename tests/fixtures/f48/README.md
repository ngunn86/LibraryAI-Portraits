# F-48 fixtures: F-23's stub world over several runs

**Nothing here is recorded, and every source answer is hand-made.** The sources' hosts are blocked from the cloud workspace, and these tests don't need real answers: F-48's tests reuse F-23's stub world (`tests/fixtures/f23/world.py`, read-only, loaded by file path), whose fake sources hand back hand-made `FoundCandidate`s with made-up ids and links, and whose pictures are synthetic portraits made in code. See F-23's README for the world itself.

`f48_helpers.py` adds only what several runs need:

- `hide` / `reveal`: a copy is taken out of the fake sources' answers before the first run and put back before a later one, so it "turns up" then (its preview and original are served all along);
- `later_run`: the fake clock moves on 35 days;
- `approve`, `set_main`, `turn_down`, `correct`: the library's decisions written straight into the database, as F-45 will apply them (the card: "the library's decisions set in the database by the tests (F-45 isn't needed)"): a `library_decisions` row, the portrait's change, a history event (actor `library`) and its `record.json` rewritten by F-24's `write_record_json`; a turn-down also sets the photograph aside;
- `portrait_files`, `row`, `all_portraits`: reading back.

Copy sizes are chosen so that F-23's world can tell every copy by its pixel size (no two share a size at 1x, 2x or 4x): the "2x" copy is 1000 px tall against the small copy's 490 (about 2.04x), and the "still better" copy 1,600 px (1.6x the 2x one). No copy drafted here is over 1,000 px, so the local chain's upscaler never reduces it.

Models answer through F-17's `stub_model_client`, as the world sets it up; no key, no network.
