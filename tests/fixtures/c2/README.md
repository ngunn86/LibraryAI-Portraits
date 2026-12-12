# C2 fixtures: Neon round 2, R2-10 (adapters) and R2-13 part 3 (Wellcome `info.json`)

**Hand-made, not recorded** (2026-12-12): the workspace can't reach Commons, loc.gov or Wellcome. `c2_helpers.py` serves B2D's LoC and Wellcome documents (`tests/fixtures/b2d/recorded/`, read-only) and C2's own Commons documents (`recorded/`), with per-test overrides; a document may carry a text `body` instead of `json`, for HTML pages. Titles and page ids (`993xx`) are made up.

| Response | What it tests |
|---|---|
| `File:C2 Fillmore CC BY no link.jpg` (4000 x 3000, `CC BY 4.0`, no `LicenseUrl`) and its 1280 px preview | R2-10: no credit can be built, so refused, and no preview request (the preview is served so today's code runs to its end) |
| `File:C2 Fillmore CC BY-SA small.jpg` (1200 x 900, `CC BY-SA 4.0`, no `LicenseUrl`) | R2-10: a file small enough to be its own preview gets no preview link when refused |
| `File:C2 untitled CC BY.jpg` (`CC BY 4.0` with its link, no `ObjectName`) | R2-10: an owner's link with no title and no teacher's name: no credit, so refused |
| Overrides in the tests | LoC items `9990002001` (IIIF only) and `9990002004` with a CC BY advisory; Wellcome's image `b2dim001` with a CC BY licence without `url`, or work `b2dwm01` without a title; Wellcome's `info.json` answered 200 with an HTML or CAPTCHA page, or with broken JSON |

The generator isn't kept; edit the JSON by hand.
