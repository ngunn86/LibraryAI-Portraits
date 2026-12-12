# C1 fixtures: Library of Congress item answers (Neon R2-2)

**Hand-made, not recorded**: the workspace can't reach `www.loc.gov`. Each file is B2b's `item-9990002001.json` (itself F-10's format, served by F-10's `recorded_transport.py`, imported read-only) with a new made-up item id, image id and `rights_advisory` in the multi-entry shape Neon describes for real `loc.gov/item/<id>/?fo=json` answers, plus an IIIF `info.json` for each image (4000 x 5000).

| Item | `rights_advisory` entries | Expected |
|---|---|---|
| `9990003001` | `No known restrictions on publication.`, then `For information, see 'Copyright and Other Restrictions...' (https://www.loc.gov/rr/print/195_copr.html)` | tier 1, with a credit |
| `9990003002` | the phrase, then `For information, see "Bain News Service" (http://www.loc.gov/rr/print/res/274_bain.html)` | tier 1, with a credit |
| `9990003003` | the phrase, then `No renewal in Copyright Office.` | tier 1, with a credit |
| `9990003004` | the pointer first, then the phrase | tier 1, with a credit |
| `9990003005` | the pointer alone | refused |
