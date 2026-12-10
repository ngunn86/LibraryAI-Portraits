# F-35 fixtures: Wikidata and the LoC name authority

**These responses are hand-made, not recorded.** On 2026-12-09 the test author's workspace could not reach `www.wikidata.org` or `id.loc.gov` (its network proxy refused both hosts), so the card's recording (`python -m portraits.net.record F-35`, which needs O-10) could not be made. The responses were written by hand:

- Wikidata's from its documented API shapes, in the request forms F-08 fixed (`wbgetentities`, `wbsearchentities`, `list=search` with `haswbstatement:P50`), as in `tests/fixtures/f08/`;
- id.loc.gov's from its documented services: a record's JSON-LD (`/authorities/names/<id>.json`, an array of nodes, the heading in `madsrdf:authoritativeLabel`) and the `suggest2` search (`hits`, each with `aLabel`, `token`, `uri`). The exact field set of a live `suggest2` answer could not be checked from the workspace; check it when recording.

They use real teachers' names and life years but **made-up ids** (`Q99000035xx`, works `Q990000359x`, LoC ids `n800035xx`) and invented disagreements. When the workstation can make the real recording, replace these: put the real URLs in `record.json`, record, and have the test author update the tests' ids and expected values (a ruling in `brain/rulings.md` first, since the tests are locked).

## Files

- `record.json`: `{"card", "made", "urls"}`; every request the tests let the code make.
- `recorded/*.json`: one response each, in F-08's format: `url`, `status`, `headers`, and the body as `json`. The file name doesn't matter; the URL does.
- `f35_helpers.py`: `Transport` (an `httpx.MockTransport` serving these files on the normalised URL and raising `Unexpected` for anything else, keeping every request), a fake clock for F-06's client (LoC's pacing costs no real time), `make_client`, teacher rows in F-04's `teachers` table, snapshots, and `authors_csv` (the list's header with D-60's id columns).

## The cases

| Teacher | Wikidata | id.loc.gov | Expected |
|---|---|---|---|
| Annie Rix Militz (undated) | Q9900003501, 1856-1924, P244 n80003501 | n80003501 "Militz, Annie Rix, 1856-1924" | accepted: both ids and dates (the main example) |
| Horatio W. Dresser (1866-1954) | Q9900003502, P244 n80003502 | n80003502, same years | accepted: ids; the list's years stay |
| Nona L. Brooks (undated) | Q9900003503, 1861-1945, P244 **n80003599** | search finds n80003503 (same name and years); n80003599 is "Brooks, Nona, 1898-1977" | `p244_mismatch`, skipped |
| Fenwicke L. Holmes (undated) | Q9900003504, 1883-**1973**, P244 n80003504 | n80003504, 1883-**1972** | `years_differ`, skipped |
| Christian D. Larson (undated) | Q9900003505, no P244 | nothing | `wikidata_only`, skipped |
| Emmet Fox (1886-1951) | Q9900003509, no P244 | nothing | `wikidata_only`, suggested, not skipped |
| Elizabeth Towne (undated) | nothing | n80003506, 1865-1960 | `loc_only`, skipped |
| Charles Fillmore (undated) | Q9900003507 theologian (P800 "Christian Healing", P50 "Prosperity", P244 n80003507) and Q9900003508 linguist Charles J. Fillmore (alias "Charles Fillmore", P50 "Frames and the Semantics of Understanding", P244 n80003508) | n80003507, n80003508 and an undated n80003510 | key works pick one: accepted; none or both: `ambiguous` |
| Zebulon Q. Nonesuch | nothing | nothing | `no_match`, skipped |
| (alias) Nona Lovell Brooks | nothing | nothing | the alias is searched on both sides |
| n80003598 | | 404 | `NameNotFoundError` |
