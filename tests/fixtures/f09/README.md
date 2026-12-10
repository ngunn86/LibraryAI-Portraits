# F-09 fixtures: Wikidata and Commons responses

**These responses are hand-made, not recorded.** On 2026-12-09 the test author's workspace could not reach `www.wikidata.org` or `commons.wikimedia.org` (its network proxy refuses the sources' hosts), so the card's recording (`python -m portraits.net.record F-09`, which needs O-10) could not be made. The responses were written by hand from the documented API shapes (Wikidata `wbgetentities` and `list=search`; Commons `prop=imageinfo` with `extmetadata` and `iiurlwidth`, and `list=search` with `haswbstatement:P180=`), in the format F-08 set (`tests/fixtures/f08/`), with the real teachers' names and life years but:

- **made-up ids and files:** item ids `Q9900001101` and `Q9900001102` (not F-08's, and far beyond any real Wikidata id), page ids `99001` and up, file names, sizes, authors, dates and licences;
- invented edge cases: a PDF, a DjVu and an audio file tagged as depicting Fillmore, a CC BY-NC file, a CC BY-SA 1.0 file, a file with no licence, and a file only in Fillmore's category.

When the workstation can make the real recording, replace these: put the real titles and ids in `record.json`, record, and have the test author update the tests' titles and expected values (a ruling in `brain/rulings.md` first, since the tests are locked).

## Files

- `record.json`: `{"card", "made", "urls", "traps"}`. `urls` is every request the tests let `sources/commons.py` (and F-08's `fetch_person`) make; the request forms are fixed in `test_f09_commons.py`'s docstring. `traps` are responses served only so that a wrong implementation runs to its end and fails on what it returns (the category listing and its extra file); they must never be requested, and the recorder skips them.
- `recorded/*.json`: one response each: `url`, `status`, `headers`, and the body as `json`. The file name doesn't matter; the URL does.
- `recorded_transport.py`: a copy of F-08's `RecordedTransport` (an `httpx.MockTransport` serving these files to F-06's client, matched on the normalised URL, raising `NoRecordedResponse` for anything else), and the `Teacher` dataclass the tests pass (F-04's `teachers` column names). Later cards may import it read-only.

| Title | Teacher | Size (px) | Licence as given | What it tests |
|---|---|---|---|---|
| `File:Charles Fillmore.jpg` | Fillmore (P18, also depicts) | 2400 x 3000 | Public domain | the main example: `wikidata_p18`, once; HTML in `Artist`; 1280 px preview |
| `File:Charles and Myrtle Fillmore 1890s.tif` | Fillmore (depicts) | 4000 x 3000 | CC BY-SA 3.0 | tier 2; a TIFF's preview link as the API gives it; entities and `<time>` in the metadata |
| `File:Charles Fillmore at Unity Farm.jpg` | Fillmore (depicts) | 3000 x 4500 | CC0 | a tall file: 960 px preview (1280 would be 1920 px tall); no `ObjectName` |
| `File:Charles Fillmore small.png` | Fillmore (depicts) | 1200 x 1500 | CC BY 4.0 | under 1,600 px: the file itself is the preview |
| `.pdf`, `.djvu`, `.ogg` files | Fillmore (depicts) | | Public domain | skipped |
| `File:Charles Fillmore portrait NC.jpg` | Fillmore (depicts) | 2000 x 2500 | CC BY-NC 2.0 | refused, no preview |
| `File:Charles Fillmore 1894 BY-SA-1.jpg` | Fillmore (depicts) | 2000 x 2600 | CC BY-SA 1.0 | held, no preview |
| `File:Unity Village tower.jpg` | in Fillmore's category only (trap) | | Public domain | never a candidate |
| `File:Emma Curtis Hopkins.jpg` | Hopkins (P18, also depicts) | 1800 x 2400 | CC BY 2.0 | tier 2 P18; 960 px preview |
| `File:Emma Curtis Hopkins 1888.jpg` | Hopkins (depicts) | 1600 x 2000 | (none) | refused as blank |
| `File:No such portrait.jpg` | | | | `fetch_by_id` of a missing file |
