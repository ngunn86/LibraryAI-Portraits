# F-54 fixtures: the Phase 2 gate's teacher

**These responses are hand-made, not recorded.** On 2026-12-10 the verifier's workspace could not reach the sources' hosts or `api.github.com` (its network proxy refuses them), so they were written by hand in F-08's format (`url`, `status`, `headers`, `json`), copying the shapes of the merged cards' hand-made fixtures (F-31's GitHub answer and Wikidata item, F-38's Commons answers, F-10's loc.gov answers, F-34's Wellcome answers) and the request forms those cards' tests fix. They use a real teacher's name and years but **made-up ids and files**: Wikidata `Q9900005401`, LoC name `n80005401`, Commons page ids `99054001`..`99054004`, LoC items `9990054001`..`9990054003`, Wellcome works `f54wel01`..`f54wel03` and images `f54im001`..`f54im003`, and the GitHub owner `f54-owner`.

## Files

- `authors_f54.csv`: the real `authors.csv` header with the optional id columns, and two rows: Charles Fillmore (active, 1854-1948, `Q9900005401`, `n80005401`) and an excluded row.
- `recorded/github-authors.json`: GitHub's contents answer for that file (base64 in 60-character lines, `sha` its git blob id), at `f54-owner/library-pipeline`.
- `recorded/*.json` (the rest): every answer the sync and the three sources need for the teacher, no more (the chain test checks the set).
- `record.json`: `{"card", "made", "urls"}`, the source URLs to record when the workstation can (GitHub's isn't listed: it needs the token).
- `f54_helpers.py`: the replay-mode world (F-06's client with no transport, every GET kept), the command runner, and the gate's glue from a `FoundCandidate` to F-32's `RightsEntry`.

## What each source finds

| Source | Found | Verdict | Rule |
|---|---|---|---|
| Commons | `File:Charles Fillmore (f54).jpg` (the P18), public domain | tier 1 | `wikidata_p18` |
| Commons | `File:Charles Fillmore CC BY (f54).jpg`, CC BY 4.0 | tier 2 | `commons_p180` |
| Commons | `File:Charles Fillmore NC (f54).jpg`, CC BY-NC 2.0 | refused | `commons_p180` |
| Commons | `File:Charles Fillmore BY-SA 1.0 (f54).jpg`, CC BY-SA 1.0 | held | `commons_p180` |
| LoC | `9990054001`, heading linked to `n80005401`, no known restrictions | tier 1 | `lcnaf_id` |
| LoC | `9990054002`, `Fillmore, Charles, 1854-1948`, rights status not evaluated | refused | `name_dates` |
| LoC | `9990054003`, `Fillmore, Charles, 1850-1920` | not found (near miss) | |
| Wellcome | `f54wel01`, subject with `n80005401`, Public Domain Mark | tier 1 | `lcnaf_id` |
| Wellcome | `f54wel02`, subject `Fillmore, Charles, 1854-1948`, CC BY-NC 4.0 | refused | `name_dates` |
| Wellcome | `f54wel03`, subject `Mental healing` | not found | |

When the real recording can be made, replace these and have a test author update the tests' ids (a ruling in `brain/rulings.md` first, since the tests are locked).
