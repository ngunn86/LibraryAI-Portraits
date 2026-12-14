# F-25 fixtures: the queue, the nightly and the run report

**The recorded responses are hand-made, not recorded.** On 2026-12-12 the test author's workspace could not reach `api.github.com` or `www.wikidata.org` (its proxy refuses the sources' hosts), and F-25's card asks for no recording. They follow F-08's file format (`url`, `status`, `headers`, `json`; see `tests/fixtures/f08/README.md`) and are served by F-06's client in replay mode, with **made-up Wikidata ids** (`Q99000025xx`) and made-up teachers.

F-25's card names F-23's stub world (`tests/fixtures/f23/`) as its test data. It didn't exist when these tests were written (F-23's tests were being written at the same time), so the tests replace F-23's `process_teacher` with a stand-in (`FakeTeacher`) and use F-17's real model client over a fake HTTP port. F-26 runs the real teacher end to end.

## Files

- `authors_f25.csv`: the real `authors.csv` header with three active teachers (Alice, Bertram and Cora Teacher, each with a Wikidata id and both years, so the sync needs no enrichment) and one active row with an unreadable date (`Bad Row`, reported by the sync, IN-02).
- `recorded/github-authors.json`: GitHub's contents answer for that file at `https://api.github.com/repos/ngunn86/library-pipeline/contents/collection/authors.csv` (the committed `sources.library_pipeline` setting): base64 `content` with a line break every 60 characters and the file's git blob id as `sha`.
- `recorded/entity-*.json`: Wikidata's `wbgetentities` answer for each teacher's id (a human, with birth and death years), for F-08's `check_id` in the sync.
- `record.json`: the URLs above, in F-08's form, for a real recording later.
- `jobs/f25_request.py`: a stand-in for the job kind `request`. Its `run` replaces the `run` of F-45's real kind (`portraits.pipeline.jobs.request`) in the test, so two modules never define one kind (ruling 2026-12-12); before F-45 it was loaded by adding this folder to `portraits.pipeline.jobs.__path__`.
- `f25_helpers.py`: the tests' world (a database file, archive, work and marker folders under `tmp_path`; settings pointing there; F-17's model client over `Http`, which replays the recordings for GETs and answers model POSTs in llama-server's and OpenRouter's shapes), a hook clock, `FakeTeacher`, markers, and the command runner. Every name taken from another card is in this one file.

When real recordings are made, replace the hand-made files and have the test author update the ids (a ruling in `brain/rulings.md` first, since the tests are locked).
