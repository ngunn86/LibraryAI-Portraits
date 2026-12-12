# F-34 fixtures: Wellcome Collection responses

**These responses are hand-made, not recorded.** On 2026-12-09 the test author's workspace could not reach `api.wellcomecollection.org` or `iiif.wellcomecollection.org` (its network proxy refuses the sources' hosts), so the card's recording (`python -m portraits.net.record F-34`, which needs O-10) could not be made. The responses were written by hand from the documented shapes of Wellcome's catalogue API (`/catalogue/v2/works` search and single work, with `include=identifiers,images,subjects,contributors,production`; `/catalogue/v2/images/<id>` with its `iiif-image` location and `license`) and of a IIIF Image API 2 `info.json`, in the format F-08 set (`tests/fixtures/f08/`). The teachers' names and life years are real; everything else is made up:

- **made-up ids:** work ids `f34qmb01`.. (`f34qmb09` and `f34coe03` added on 2026-12-10, when the conductor ruled that contributors don't match), `f34coe01`.., image ids `f34im001`.., IIIF ids `V9934001`.., LoC name ids `n99034001` (Quimby) and `n99034002` (Coué) and the decoy `n99099999`; titles, makers, dates, sizes and licences are invented;
- **hypotheses to check at the real recording:** the `workType=k,q` filter (Pictures and Digital Images), the image's licence read from the `iiif-image` location of `/catalogue/v2/images/<id>`, and the IIIF 2 forms `full/full/0/default.jpg` and `full/!1600,1600/0/default.jpg`.

When the workstation can make the real recording, replace these: put the real ids and URLs in `record.json`, record, and have the test author update the tests' ids and expected values (a ruling in `brain/rulings.md` first, since the tests are locked).

## Files

- `record.json`: `{"card", "made", "urls", "traps"}`. `urls` is every request the tests let `sources/wellcome.py` make; the request forms are fixed in `test_f34_wellcome.py`'s docstring. `traps` are responses served only so that a wrong implementation runs on and fails on what it returns (image records of works that don't match, contributors' works included, and `info.json` of images that don't match or are refused); they must never be requested, and the recorder skips them.
- `recorded/*.json`: one response each: `url`, `status`, `headers`, and the body as `json`. The file name doesn't matter; the URL does.
- `recorded_transport.py`: a copy of F-08's `RecordedTransport` (an `httpx.MockTransport` serving these files to F-06's client, matched on the normalised URL, raising `NoRecordedResponse` for anything else), and the `Teacher` dataclass the tests pass (F-04's `teachers` column names). Later cards may import it read-only.

## The records

Teachers: Phineas Quimby (the mind-cure figure; alias Phineas Parkhurst Quimby; 1802-1866; LoC name id `n99034001`) and Émile Coué (1857-1926; `n99034002`).

| Work | Found by searching | Heading | Licence | Size (px) | What it tests |
|---|---|---|---|---|---|
| `f34qmb01` | Phineas Quimby | subject `Quimby, P. P. (Phineas Parkhurst)` with `n99034001` | Public Domain Mark | 2400 x 3000 | the main example: `lcnaf_id` on a subject (an undated heading, matched by the id), tier 1 |
| `f34qmb02` | Phineas Quimby | contributor `Quimby, Phineas Parkhurst, 1802-1866.` | CC BY 4.0 | | a contributor with the name and dates: no match (ruling 2026-12-10) |
| `f34qmb03` | Phineas Quimby | subject `Quimby, Phineas, 1802-1866` | CC BY-NC 4.0 | | the failure example: matched, refused |
| `f34qmb04` | Phineas Quimby | subject `Quimby, Phineas, 1835-1901` with another id | PDM | | a near miss: other dates (and another person's id) |
| `f34qmb05` | both names | subject `Quimby, Phineas Parkhurst` | PDM | | an undated heading, no id |
| `f34qmb06` | Phineas Quimby | the name only in the title | PDM | | not a match |
| `f34qmb07` | Phineas Quimby | subject `Quimby, Phineas Parkhurst, 1802-` | PDM | | a birth year only |
| `f34qmb09` | both names | subject `Quimby, Phineas Parkhurst, 1802-1866.` | CC BY 4.0 | 4000 x 3000 | `name_dates` by the alias; tier 2; found twice, returned once |
| `f34qmb08` | Phineas Parkhurst Quimby only | subject `Quimby, Phineas Parkhurst, 1802-1866` | CC0 | 1200 x 1500 | found only by the alias; no maker, no date; under 1,600 px |
| `f34coe01` | Émile Coué | contributor `Coué, Émile, 1857-1926` with `n99034002` | CC0 | | a contributor with the id (and the name and dates): no match (ruling 2026-12-10) |
| `f34coe03` | Émile Coué | subject `Coué, Émile, 1857-1926` with `n99034002` | CC0 | 3000 x 4500 | `lcnaf_id` on a subject (beats the matching name and dates); tall preview |
| `f34coe02` | Émile Coué | subject `Coue, Emile, 1857-1926` | PDM | 2000 x 2000 | `name_dates` with the accents normalised |
| `f34noimg` | (by id only) | contributor with `n99034002` | | | `fetch_by_id` of a work with no image gives None |
| `f34gone1` | (by id only) | | | | `fetch_by_id` of a missing work (404) gives None |
