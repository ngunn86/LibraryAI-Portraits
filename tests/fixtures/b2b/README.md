# B2b fixtures: Library of Congress item answers (Neon 2.3)

**Hand-made, not recorded**: the workspace can't reach `www.loc.gov`. Each file is F-10's `item-fillmore-a.json` (same format, served by F-10's `recorded_transport.py`, imported read-only) with a new made-up item id, image id and `rights_advisory`, plus an IIIF `info.json` for each image (4000 x 5000) so the tests don't depend on whether the image entry carrying `info` is also read as a file (B2d).

| Item | `rights_advisory` | Expected |
|---|---|---|
| `9990002001` | `No known restrictions on publication. For information, see 'Copyright and Other Restrictions...' (https://www.loc.gov/rr/print/195_copr.html)`: the real LoC boilerplate link Neon quotes | tier 1, with a credit |
| `9990002002` | two entries: `No known restrictions on publication.` and `May be restricted: Information on reproduction rights available in LC P&P Restrictions Notebook.` (conjunctive) | refused |
| `9990002003` | `No known restrictions on publication; all rights reserved.` | refused |
