# F-10 fixtures: Library of Congress responses

**These responses are hand-made, not recorded.** On 2026-12-09 the test author's workspace could not reach `www.loc.gov` or `tile.loc.gov` (its network proxy refuses the sources' hosts), so the card's recording (`python -m portraits.net.record F-10`, which needs O-10) could not be made. The responses were written by hand from the loc.gov JSON API's documented shapes (search results with `results` and `pagination`; an item answer with `item` and `resources[].files`, each file with `mimetype`, `url`, `width`, `height`, `size`, or `info` for the IIIF service; the IIIF Image API 2 `info.json`), in the format F-08 set (`tests/fixtures/f08/`), with real teachers' names and life years but:

- **made-up ids and files:** item ids `9990001001` and up, image ids `3x99001` and up, LoC name ids `n99900101` and up (none of them real), titles, photographers, dates, sizes;
- **hypotheses to check at the recording:** the search form (`/photos/?q=…&fa=partof:prints and photographs division`), and above all where a heading's LoC name id appears. Here it is a `subject_headings` entry written as an object `{"title": <heading>, "link": "http://id.loc.gov/authorities/names/<id>"}` (the legacy pictures API gives subjects as `{"title", "link"}`); the documentation names no field carrying id.loc.gov links.

When the workstation can make the real recording, replace these: put the real ids in `record.json`, record, and have the test author update the tests' ids and expected values (a ruling in `brain/rulings.md` first, since the tests are locked).

## Files

- `record.json`: `{"card", "made", "urls", "traps"}`. `urls` is every request the tests let `sources/loc.py` make; the request forms are fixed in `test_f10_loc.py`'s docstring. There are no traps.
- `recorded/*.json`: one response each: `url`, `status`, `headers`, and the body as `json`. The file name doesn't matter; the URL does.
- `recorded_transport.py`: F-08's `RecordedTransport` (an `httpx.MockTransport` serving these files to F-06's client, matched on the normalised URL, raising `NoRecordedResponse` for anything else), which also notes each request's time on F-06's `FakeClock` (copied here), and the `Teacher` dataclass (F-04's `teachers` column names). Later cards may import it read-only.

| Item | Teacher | Heading | Rights | Image | What it tests |
|---|---|---|---|---|---|
| `9990001001` | Fillmore | `Fillmore, Charles, 1854-1948` | No known restrictions | TIFF 4000 x 5000, every file sized | the main example: `name_dates`; largest file; no `info.json` |
| `9990001002` | Fillmore | `Fillmore, Charles, 1800-1860` | No known restrictions | | the near miss (the failure example) |
| `9990001003` | Fillmore | `Fillmore, Charles` | No known restrictions | | an undated heading |
| `9990001004` | Fillmore | (unrelated subjects; the title reads `Fillmore, Charles, 1854-1948`) | No known restrictions | | a name only in the title |
| `9990001005` | Fillmore | `Fillmore, Charles, 1854-1948.` | Rights status not evaluated | TIFF without a size | refused; no `info.json`, no preview |
| `9990001006` | Fillmore (alias) | `Fillmore, Charles Sherlock, 1854-1948` | No known restrictions… No renewal | TIFF without a size: 3000 x 2400 from `info.json` | the alias; the size from IIIF; found by both searches, returned once |
| `9990001011` | Hopkins (undated, id `n99900102`) | `{"title": "Hopkins, Emma Curtis", "link": id.loc.gov …/n99900102}` | No known restrictions | JPEG 2400 x 3000 | `lcnaf_id` |
| `9990001012` | Hopkins | `Hopkins, Emma Curtis, 1849-1925` | No known restrictions | | dates, but the teacher has none |
| `9990001013` | Hopkins | another person's id; a search link | No known restrictions | | no id match |
| `9990001021` | Emile Coue | `Coué, Émile, 1857-1926` | No known restrictions (Bain) | TIFF 2000 x 2500 | accents |
| `9990001099` | | | No known restrictions | none (a letter) | `fetch_by_id` gives None |
| `9990009999` | | | | 404 | `fetch_by_id` of a missing item |
