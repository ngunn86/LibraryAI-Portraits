# D5 fixtures: review batch D5 (Neon 5.6, 5.8, 5.11, 5.12, 5.17, 5.18)

**Everything here is made in code; nothing is recorded.** The sources' hosts are blocked from the
workspace, and none of these findings is about a real API's shape.

- `d5_helpers.py` builds the pictures the tests need (an EXIF-rotated JPEG, a transparent PNG, a
  16-bit grey PNG, BMP, GIF and WebP files) with Pillow, at run time.
- It reuses, read-only and in place, the earlier cards' worlds: F-11's (`tests/fixtures/f11/`),
  F-23's stub world (`tests/fixtures/f23/world.py`) through F-45's helpers
  (`tests/fixtures/f45/f45_helpers.py`: the fake sources whose `fetch_by_id` answers pasted
  links, and the note-kind stand-in), F-48's `hide`/`reveal`/`later_run`
  (`tests/fixtures/f48/f48_helpers.py`), and C3's `tiny.jp2` (`tests/fixtures/c3/`).
- The model stand-ins wrap F-17's stub client: `same_photo` is answered "different", and
  `CostModels` books a cloud call's dollars with F-17's own `record_spend`, as the real client
  does, and puts the cost on the answer.
- To make the resolver be asked, `force_unclear` replaces F-42's pair comparison for one test
  (pytest's `monkeypatch`), so every pair is "unclear".
