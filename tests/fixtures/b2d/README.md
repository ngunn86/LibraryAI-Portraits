# B2D fixtures: real-API shapes for Neon 2.5 (LoC, Wellcome, id.loc.gov)

**Hand-made, not recorded.** The workspace can't reach `www.loc.gov`, `tile.loc.gov`, `api.wellcomecollection.org`, `iiif.wellcomecollection.org` or `id.loc.gov`. These responses write the shapes Gemini Neon's audit (finding 2.5) describes for the live APIs, beside the hand-made F-10, F-34 and F-35 forms, so both are handled. Ids are made up (`9990002001`.., `3x99101`.., `b2dwm01`, `V99D0001`, `n80009001`..). Check them against the real recording in Phase 6.

`b2d_helpers.py`: a mock transport over `recorded/*.json` (F-08's format, matched on the normalised URL) with per-test overrides, a fake clock, and F-06's client.

| Response | What it tests |
|---|---|
| LoC search `Charles Fillmore` | finds `9990002001`, `9990002002`, `9990002005` |
| LoC `9990002001` | plain-string headings; the only image entry is IIIF (`info` and `url`), size from `info.json` 2400 x 3200 |
| LoC `9990002002` | an object heading `{"title", "link": "https://id.loc.gov/.../n99900101"}` |
| LoC `9990002003` | a IIIF entry with `info` and no `url` (`full/max`), 3000 x 2000 |
| LoC `9990002004` | advisory "This image is licensed under CC BY 4.0." (credit None, ruling 2026-12-10); found through an overridden search |
| LoC `9990002005` | plain-string headings only (`Fillmore, Charles, 1854-1948--Portraits`), a sized JPEG |
| Wellcome work `b2dwm01`, image `b2dim001` | `accessConditions` in the Catalogue v2 shape (status `open`; tests override it); `full/max` |
| Wellcome work `b2dgone` | `410 Gone` |
| id.loc.gov `n80009001` | heading with a MARC trailing full stop; also its suggest2 hit |
| id.loc.gov `n80009002` | the record node's `@id` in `https://` |
