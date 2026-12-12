# B2C fixtures: Wikidata and Commons responses for Neon's findings 2.2 and 2.8

**Hand-made, not recorded** (2026-12-10): the workspace can't reach `www.wikidata.org` or `commons.wikimedia.org`. Same file format as F-08's and F-09's (`record.json` lists every request; `recorded/*.json` one response each), served by F-09's `tests/fixtures/f09/recorded_transport.py`, imported read-only. Ids (`Q99000022xx`, `Q99000021xx`, page ids `992xx`), file names, sizes and licences are made up.

**Both request forms are recorded** for the Commons file pages: with `redirects=1` (the accepted fix) and without it (today's form), so the code runs to its end either way and the tests fail on what it returns, not on a missing response. The one difference is the renamed P18 title, `File:Fillmore old name.jpg`: with `redirects=1` MediaWiki follows it to `File:Charles Fillmore 1920.jpg` (a `query.redirects` entry and the target's page); without it, the redirect page comes back with no `imageinfo`.

| Item | What it tests |
|---|---|
| `Q9900002101` (Charles Fillmore), P18 `Fillmore old name.jpg` | 2.2: a redirected P18 title still yields its candidate, under the target's title; its preview (`thumb.wikimedia.org`, 1280 px) asked with `redirects=1`; its P50 search answers nothing (served so today's code runs) |
| `File:Charles Fillmore 1920.jpg` | the redirect's target, also tagged as depicting: comes back once, as `wikidata_p18` |
| `File:Fillmore NonFree.jpg` | 2.2: `Public domain` short name with `extmetadata.NonFree` `"true"`: refused |
| `File:Fillmore personality.jpg` | 2.2: `CC BY 4.0` with `extmetadata.Restrictions` `"personality"`: refused |
| `File:Fillmore clean.jpg` | `NonFree` `"false"`, `Restrictions` `""`: still tier 1 (no over-refusal) |
| `Q9900002201` (Nona Brooks), P800 `Q9900002901`, P50 hit `Q9900002902` | 2.8: `fetch_person` makes only the item request unless `include_works=True`; `check_id` makes none; `search_people` still gets the works |

The generator isn't kept; edit the JSON by hand.
