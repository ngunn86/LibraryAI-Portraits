# Phase 2 notes: teachers and sources (2026-12-09/10)

See [phase-1-notes.md](phase-1-notes.md) for how the night ran.

## What was built

| Card | Built | Acceptance tests |
|---|---|---|
| F-02 | The authors list reader and row checks (all 182 active rows of the real `authors.csv` load) | 45 |
| F-06 | The outbound client: SRC-01's allowlist (redirects re-checked), per-source pacing, `Retry-After`, a 7-day cache, record and replay | 33 |
| F-08 | Wikidata: fetch a person, check an id, search by name | 17 |
| F-07 | The licence classifier (tiers, held, refused) and credit lines (D-48) | 52 |
| F-32 | The rights log: one row per original, refusals for missing fields, the CSV export | 20 |
| F-09 | Commons (P18 and depicts) and the source registry (`load_sources`, `FoundCandidate`) | 25 |
| F-31 | Teacher sync through GitHub, with stable teacher ids | 23 |
| F-10 | Library of Congress pictures | 23 |
| F-34 | Wellcome Collection | 23 |
| F-38 | The coverage survey and `portraits survey` | 13 |
| F-35 | Missing dates and ids, filled only when Wikidata and the LoC name authority agree, otherwise suggested | 23 |
| F-61 | Cleanup: held originals stay held without a credit; F-01's loopback test can't hang | 12 |
| F-54 | Gate (verifier): a teacher from a fixture `authors.csv` through every source to the rights log, offline; every recorded URL on the allowlist | 8 |

Suite on the gate: 695 passed.

## The big limit: no real recordings

The cloud workspace's proxy blocks Wikidata, Commons, the LoC and Wellcome, so **every source response in the tests is hand-made** from the documented API shapes, with made-up item ids, and each fixture folder's README says so. The real recordings (`python -m portraits.net.record F-NN`) wait for the workstation (Phase 6). Each README lists the guesses to check then (for example, where the LoC puts a heading's name-authority link).

## What the reviews caught

- F-07: "not public domain" was read as public domain; it took three rounds (negations, then n't-words and "U.S.", then hedges) before a ruling settled the full list.
- F-31: an active author with a broken row was dropped from the list; a wrong id pasted into the list could take another teacher's id.
- F-35: the tool overwrote ids the owner had put on the list (must-fix); it now only suggests.
- F-09: a missing credit crashed `fetch_by_id`; a very tall file used the full file as its preview.
- F-34: failed Wellcome answers looked like "no records"; contributors (who made the picture) were counted as matches (ruled out, as on the LoC).
- F-54's verifier found that held originals turned into refused ones in the rights log; F-61 fixed it.

## Rulings

Recordings hand-made; F-10/F-34 contributors don't match; F-31 and F-32 got small migrations (`teachers.notes`, `candidates.medium`/`bytes`) for fixed requirements; F-35's enrichment is opt-in (F-25 turns it on). Details in [../rulings.md](../rulings.md).

## Red runs that weren't the card's code

None this phase beyond the import-order fixes.
