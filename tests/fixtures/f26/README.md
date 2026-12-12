# F-26 fixtures: the end-to-end world

**Everything here is hand-made; nothing is recorded.** On 2026-12-12 the test author's workspace could not reach `api.github.com` or `www.wikidata.org` (its proxy refuses those hosts), the sources are F-23's stub world, and the library is F-05's stand-in.

- `authors_f26.csv`: the real `authors.csv` header with six active teachers (Charles Fillmore, Emma Curtis Hopkins, Ernest Holmes, Nona Brooks, Malinda Cramer, Annie Rix Militz), each with a **made-up Wikidata id** (`Q99000026xx`) and both years, so the sync needs no enrichment, and one `excluded` row the sync must skip.
- `recorded/github-authors.json`: GitHub's contents answer for that file, in F-08's file format (`url`, `status`, `headers`, `json`), at the URL the committed `sources.library_pipeline` setting gives: base64 `content`, a line break every 60 characters, and the file's git blob id as `sha`. Replayed by F-06's client in replay mode.
- `recorded/entity-<teacher>.json`: Wikidata's `wbgetentities` answer for each made-up id (a human, with birth and death years), for F-08's `check_id` in the sync.
- `record.json`: the URLs above, in F-08's form, for a real recording later.
- `f26_helpers.py`: the world. F-23's stub world (`tests/fixtures/f23/world.py`, read-only) for the sources, ComfyUI and the check model, with six teachers (`main_teachers()`) and one refused file added for Malinda Cramer; the library stand-in (`tools/library_standin.py`, F-05) as a real server on 127.0.0.1, reached through a transport that carries the made-up library host (`https://library.f26.test`) to it; the fake secrets built at run time (no secret-shaped literal in the tree), kept in a secrets file outside the scanned folders; the recorders (requests, sockets, jobs, log lines, command outputs) and the secret scan. Its docstring lists every name it takes from other cards.

When real recordings are made, replace the hand-made files and have the test author update the ids (a ruling in `brain/rulings.md` first, since the tests are locked).
