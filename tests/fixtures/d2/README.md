# D2 fixtures: hand-made source responses (review batch D2, Neon 5.8 and 5.13)

**Hand-made, not recorded:** the workspace can't reach loc.gov or Commons. Same file format and
transport as F-10's (`tests/fixtures/f10/recorded_transport.py`, used read-only); ids are made up.

- `loc/recorded/`: a search for `Harriet Emilie Cady` naming two items of
  `Cady, Harriet Emilie, 1848-1941`, both "No known restrictions": `9990002001` (JPEGs, the
  largest 1024 x 1280, beside a 4000 x 5000 JPEG 2000 master and an unsized IIIF entry) and
  `9990002002` (a JPEG 2000 master only). Neon 5.8: JP2 masters aren't originals.
- `commons/recorded/`: `File:Emma Curtis Hopkins in 1890.jpeg`, public domain, 1200 x 1500 (no
  preview request), whose `ObjectName` is only an empty tag and spaces. Neon 5.13.
