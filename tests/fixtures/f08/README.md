# F-08 fixtures: Wikidata responses

**These responses are hand-made, not recorded.** On 2026-12-09 the test author's workspace could not reach `www.wikidata.org` (its network proxy refused the host), so the card's recording (`python -m portraits.net.record F-08`, which needs O-10) could not be made. The responses were written by hand from Wikidata's documented API shapes (`wbgetentities`, `wbsearchentities`, `list=search`), with the real teachers' names and life years but:

- **made-up item ids** (`Q9900000101` and up, far beyond any real Wikidata id), LoC name ids (`n80000101` and up), file names and works;
- invented edge cases: a duplicate Evans item with a birth year only, a 1950 book and a hall named "Charles Fillmore", a deprecated birth year on Fillmore, a missing item.

When the workstation can make the real recording, replace these: put the real ids in `record.json`, record, and have the test author update `test_f08_wikidata.py`'s ids and expected values (a ruling in `brain/rulings.md` first, since the tests are locked).

## Files

- `record.json`: `{"card", "made", "urls"}`; `urls` is every request the tests let `sources/wikidata.py` make (the request forms are fixed in the test file's docstring).
- `recorded/*.json`: one response each: `url`, `status`, `headers`, and the body as `json` (an object; hand-made files), `body` (text) or `body_b64`. The file name doesn't matter; the URL does.
- `recorded_transport.py`: `RecordedTransport`, an `httpx.MockTransport` that serves these files to F-06's client, matched on the normalised URL (scheme and host lower case, query parameters decoded and sorted), raising `NoRecordedResponse` for anything else; and the `Teacher` dataclass the tests pass. Later cards may import it read-only.

| Item | Who | What it tests |
|---|---|---|
| Q9900000101 | Charles Fillmore, 1854-1948 | the main example: P18, years (a deprecated 1855 ignored), aliases, P244, P800 and P50 works (one in both, one with only a `mul` label) |
| Q9900000102 | Charles J. Fillmore, linguist, 1929-2014 | a second person whose alias is "Charles Fillmore" |
| Q9900000103 | Emma Curtis Hopkins, 1849-1925 | no P244, no works; a year mismatch in the search |
| Q9900000104 | Ernest Holmes, 1887-1960 | no P18 |
| Q9900000105 | Émile Coué, 1857-1926 | `mul` label only, year-precision dates, accents in the search |
| Q9900000106 | Thomas Troward, 1847-1916 | found through the teacher's alias |
| Q9900000107 / 108 | Warren Felt Evans, 1817-1889 / a birth-year-only duplicate | both years required |
| Q9900000201 | Unity School of Christianity (organization) | a non-human id |
| Q9900000202, 204 | a book and a hall named "Charles Fillmore" | non-humans in the search |
| Q9900000999 | (missing) | `not_found` |
