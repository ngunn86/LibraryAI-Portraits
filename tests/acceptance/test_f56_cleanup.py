"""F-56 acceptance: the scratch clean-up in code, `clean_up` (PIP-25, step 1).

Covers the check: `clean_up` removes synthetic scratches (thin bright and dark lines) so the
scratched pixels end within 0.05 of the clean picture, and changes a clean picture by no more
than 0.01 on average.

Shapes fixed here (the card names the function; where it's silent, the plainest form):

`src/portraits/restore/chain.py`
- `clean_up(grey, settings) -> ndarray`
  - `grey`: H x W float32, tones 0..1 (the descreened working region); it is not changed;
  - `settings`: what F-51's `portraits.config.load_settings()` returns; it reads
    `restore.cleanup.scratch_max_width_px` (committed: 3) and
    `restore.cleanup.scratch_min_length_px` (committed: 15) with `settings.value(...)`;
  - returns H x W float32 in 0..1.

"Within 0.05" is read as: the 95th percentile of the absolute difference from the clean picture,
over the scratched pixels, is at most 0.05 (before the clean-up it is about 0.3). The synthetic
picture (`clean_picture`, `scratched` in `tests/fixtures/f56/f56_helpers.py`) is a soft ramp with
a brighter oval head and a faint fine texture; the scratches are three bright and three dark
straight lines, 1 to 3 px wide and 60 to 220 px long.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f56" / "f56_helpers.py"


def load_helpers():
    spec = importlib.util.spec_from_file_location("f56_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = load_helpers()


def _clean_up(grey, settings):
    from portraits.restore.chain import clean_up

    return clean_up(grey, settings)


def _check(out, grey) -> np.ndarray:
    out = np.asarray(out)
    assert out.shape == grey.shape
    assert out.dtype == np.float32
    assert np.isfinite(out).all()
    assert out.min() >= -1e-6 and out.max() <= 1 + 1e-6
    return out.astype(np.float64)


def test_f56_clean_up_removes_thin_bright_and_dark_scratches_to_within_005_of_the_clean_picture(
    monkeypatch, tmp_path
):
    settings = H.settings(monkeypatch, tmp_path)
    clean = H.clean_picture()
    dirty, where = H.scratched(clean)
    before = dirty.copy()
    assert np.percentile(np.abs(dirty - clean)[where], 95) > 0.25  # the scratches are real

    out = _check(_clean_up(dirty, settings), dirty)

    np.testing.assert_array_equal(dirty, before)  # the input is not changed
    diff = np.abs(out - clean)[where]
    assert float(np.percentile(diff, 95)) <= 0.05, float(np.percentile(diff, 95))


def test_f56_clean_up_changes_a_clean_picture_by_no_more_than_001_on_average(monkeypatch, tmp_path):
    settings = H.settings(monkeypatch, tmp_path)
    clean = H.clean_picture()
    before = clean.copy()

    out = _check(_clean_up(clean, settings), clean)

    np.testing.assert_array_equal(clean, before)
    assert float(np.abs(out - clean).mean()) <= 0.01
