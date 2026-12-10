# F-38 fixtures: the coverage survey's five teachers

**These responses are hand-made, not recorded.** On 2026-12-09 the test author's workspace could not reach `www.wikidata.org` or `commons.wikimedia.org` (its network proxy refuses the sources' hosts), so the card's recording (`python -m portraits.net.record F-38`, which needs O-10) could not be made. They were written by hand in F-08's format (`tests/fixtures/f08/`, as F-09 copies it), from the documented API shapes and the request forms F-08's and F-09's tests fix (Wikidata `wbgetentities` and `list=search` with `haswbstatement:P50=`; Commons `list=search` with `haswbstatement:P180=`, `prop=imageinfo` with `extmetadata`, and `iiurlwidth` for a preview), with real teachers' names and life years but:

- **made-up ids and files:** item ids `Q9900003801` to `Q9900003804` (not F-08's, F-09's or F-31's, and far beyond any real Wikidata id), LoC name ids `n80003801` and `n80003802`, page ids `98001` and up, file names, sizes, authors, dates and licences;
- a **stand-in R3 source** (`registered/f38_standin.py`, named `standin`) in place of the LoC and Wellcome, which F-10 and F-34 had not yet fixed: it makes no request and returns canned look-alikes of F-09's `FoundCandidate`.

When the workstation can make the real recording, replace these: put the real teachers' URLs in `record.json`, record, and have the test author update the tests' titles and expected counts (a ruling in `brain/rulings.md` first, since the tests are locked).

## Files

- `record.json`: `{"card", "made", "urls"}`. `urls` is every request a survey of the five teachers makes through F-08's `fetch_person` and F-09's `commons_candidates`, no more (test_f38_survey.py checks the set).
- `recorded/*.json`: one response each: `url`, `status`, `headers`, and the body as `json`. The file name doesn't matter; the URL does.
- `recorded_transport.py`: a copy of F-09's `RecordedTransport` (an `httpx.MockTransport` serving these files to F-06's client, matched on the normalised URL, raising `NoRecordedResponse` for anything else), and the `Teacher` dataclass `run_survey` is given (F-09's teacher fields plus `teacher_id`).
- `registered/`: the folder the command tests point `portraits.sources.registered` at, so the registry holds only sources these fixtures answer: `f38_commons.py` (the real `portraits.sources.commons` functions, named `commons`) and `f38_standin.py`.

## The five teachers

| Teacher | Commons (F-09) | Stand-in | Candidates | Not candidates |
|---|---|---|---|---|
| Charles Fillmore (`Q9900003801`) | P18 `File:Charles Fillmore 1910.jpg`, 2400 x 3000, public domain (tier 1; a 1280 px preview request); tagged: the P18 again, `…at his desk.jpg` 1200 x 1500 CC0 (tier 1), `File:Charles and Myrtle Fillmore 1890s.jpg` 1500 x 1100 CC BY-SA 3.0 (tier 2), `…NC.jpg` CC BY-NC 2.0, and a PDF | `standin-101`, `name_dates`, tier 1, 3000 x 4000 | 4 (6 pairs) | the NC file (refused); the PDF (not an image, left out) |
| Emma Curtis Hopkins (`Q9900003802`, `n80003802`) | P18 `File:Emma Curtis Hopkins portrait.jpg`, 1000 x 1400, CC BY 2.0 (tier 2); tagged: the P18 again and a CC BY-SA 1.0 file | `standin-102`, `lcnaf_id`, tier 1, 2000 x 2600 | 2 (1 pair) | the CC BY-SA 1.0 file (held) |
| Ralph Waldo Trine (`Q9900003803`) | no P18; tagged: `File:Ralph Waldo Trine 1900.jpg`, 1100 x 1500, public domain (tier 1) | nothing | 1 | |
| Myrtle Fillmore (`Q9900003804`) | no P18; nothing tagged | `standin-103`, refused ("rights status not evaluated") | 0 | the stand-in record |
| Clara Example (no ids, no years) | no request (F-09: no Wikidata id, nothing asked) | nothing | 0 | |

Totals: 7 candidates (by rule: `wikidata_p18` 2, `commons_p180` 3, `name_dates` 1, `lcnaf_id` 1); files by verdict: tier 1 5, tier 2 2, held 1, refused 2; Commons alone: 5 candidates (tier 1 3, tier 2 2, held 1, refused 1).
