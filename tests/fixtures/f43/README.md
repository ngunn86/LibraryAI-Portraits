# F-43 fixtures

- `canned_answers.json`: the local check model's answers to `same_photo.md` v1 (`same`,
  `different`, `unsure`), **written by hand** in the prompt's answer shape. The tests serve them
  through F-17's `stub_model_client`; no model is ever called.
- The pictures come from F-42's fixtures, read-only (`tests/fixtures/f42/doctored.py`: the three
  originals from `prototype/parity/inputs/` and the prototype's doctored copies), plus synthetic
  images made in the tests.
