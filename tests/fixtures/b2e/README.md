# B2E fixtures: regression tests for Neon 2.6, 2.7 and 2.9 (survey)

**Hand-made, not recorded** (2026-12-10): the workspace can't reach `www.wikidata.org` or `id.loc.gov`. The files follow F-35's format and request forms (`tests/fixtures/f35/README.md`), with **made-up ids** (`Q99000026xx`, `n800026xx`). The tests also use F-35's own recorded files, read in place through `b2e_helpers.py`.

| Teacher (list) | Wikidata | Name search | id.loc.gov | Expected (Neon 2.6, part 3) |
|---|---|---|---|---|
| Ernest Holmes, list Q9900002601 | Q9900002601 "Ernest Shurtleff Holmes", 1887-1960, P244 n80002601 | "Ernest Holmes" finds only a namesake, Q9900002699 (1900-1970) | n80002601 "Holmes, Ernest, 1887-1960" | the list's Q-id fetched directly: accepted |
| Harriet Emilie Cady, list Q9900002602 | Q9900002602 "H. Emilie Cady", 1848-1941, P244 n80002602 | finds nothing | n80002602 "Cady, Harriet Emilie, 1848-1941" | the list's Q-id fetched directly: accepted |
