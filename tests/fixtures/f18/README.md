# F-18 fixtures

- `canned_verdicts.json`: the local check model's answers to `precheck.md` v2 (a pass, a fail
  for two people, a caption naming someone else, an engraving, a face too small, and a `pass`
  contradicted by heavy damage), **written by hand** in the prompt's answer shape. The tests serve
  them through F-17's `stub_model_client`, or wrapped in llama-server's or OpenRouter's reply by
  F-17's helpers over its `RecordingHttp`; no model is ever called and no socket opened.
- `f18_helpers.py`: candidates, teachers, contexts and the preview images, all made in memory:
  the owner's three originals read in place from `prototype/parity/inputs/` (Fillmore and Cady
  are printed screens, Holmes isn't, per F-13), a synthetic screened print and a clean synthetic
  picture (built with F-13's helpers, read-only), a small 16-bit TIFF and an oversized JPEG.
- No source responses are recorded: the pre-check reads only the candidate's preview bytes and
  size, which the tests give directly.
