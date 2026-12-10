# F-11 fixtures: fake sources and served previews

**Nothing here is recorded, and no source response is hand-made either.** The card's checks say "the tests register fakes", so F-11's tests don't go through the real Commons, LoC or Wellcome modules (F-09, F-10, F-34 test those with their own fixtures). Instead `world.py`:

- writes one small module per fake source (named `commons`, `loc` or `wellcome`, since the rights log accepts only those) into the test's own temp folder, and makes `portraits.sources.registered.__path__` that folder alone for the test (monkeypatched), so F-09's `load_sources()` sees only the fakes. A source left out is "parked";
- has each fake's `find` hand back `FoundCandidate`s built in the test, with their rights already classified (as a real source does), and made-up ids, links and sizes (LoC ids `99900110xx`, Wellcome `f11w000x`, Commons `File:F11 …`);
- serves the previews and full files through an `httpx.MockTransport` behind F-06's real client (live mode, fake clock, its cache under the test's work folder), keeping every URL asked for. The workspace's proxy blocks the sources' hosts anyway, and these bytes are pictures, not API answers.

The pictures are F-42's (`tests/fixtures/f42/doctored.py`, read-only): the three originals read in place from `prototype/parity/inputs/`, and their `crop 80%` and `half size` copies, encoded as JPEG when served. Their F-42 inlier counts keep every grouping here in code (copies far above 40, different photographs at 16 or less), so the model stub is never asked.

When the workstation can record real responses, nothing here needs replacing.
