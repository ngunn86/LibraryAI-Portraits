# F-32 fixtures: originals for the rights log

`originals.json` holds one teacher row (for the `candidates.teacher_id` foreign key) and five originals of Charles Fillmore, one per verdict and source:

| Key | Source | Rights (F-07 id) | Verdict |
|---|---|---|---|
| `loc_tier1` | `loc` | `s08` (No known restrictions, with the Bain note and its quotes) | `tier1` |
| `commons_tier2` | `commons` | `s19` (CC BY-SA 3.0) | `tier2` |
| `commons_held` | `commons` | `s25` (CC BY-SA 1.0) | `held` |
| `commons_refused` | `commons` | `s27` (CC BY-NC 2.0), no credit line | `refused` |
| `wellcome_tier1` | `wellcome` | `s10` (Public Domain Mark) | `tier1` |

## Hand-made, not recorded

F-32 makes no requests: its card's test data is "records from F-07's fixtures", read-only. So:

- **every original here is hand-made** (`"hand_made": true`, 2026-12-09), with ids, links and raw records shaped like each source's documented fields (Commons `imageinfo`/`extmetadata`, the LoC item JSON, the Wellcome catalogue work); no real record id was checked, so none is claimed;
- **the rights fields are not copied here:** `test_f32_rights_log.py` reads them from `tests/fixtures/f07/rights_strings.json` in place, by the `rights_id`: the statement as given (`rights_evidence`, and `licence` unless refused), `licence_url`, `licence_kind`, and the verdict from `expected` (`licence_tier` 1 or 2 for `tier1` and `tier2`, otherwise none);
- `verdict_reason` is the test's own wording for held and refused originals (F-07's reason texts are the builder's).

## Fields

`entry` holds the `RightsEntry` fields other than the rights fields above, `teacher_id`, `verdict`, `verdict_reason` and `seen_at` (which the test adds); their names are the `candidates` table's columns (F-04).
