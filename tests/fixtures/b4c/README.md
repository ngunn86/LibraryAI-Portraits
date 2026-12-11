# Fixtures for batch B4c (Neon 4.4, 4.7, 4.8; F-62)

- `b4c_helpers.py`: loads F-17's, F-18's and F-21's helpers read-only; adds two teachers
  (`emile-coue`, `emmet-fox`) for the caption tests; makes small synthetic same-photo items;
  wraps settings in F-17's `SettingsProxy` for a cloud draft-check model of the edit model's
  family (settings F-51 would refuse at load; only the model side is tested); and emulates a
  normal install from `pyproject.toml`'s package data (`installed_copy`).

No files are recorded here: every answer is a hand-made canned answer from F-17, F-21 or F-43's
fixtures, or written in the tests.
