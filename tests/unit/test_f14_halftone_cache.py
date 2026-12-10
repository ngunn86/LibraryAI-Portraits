"""F-14 unit tests: the kept threshold map can't be changed by a caller."""

import numpy as np
import pytest

from portraits.imaging.halftone import threshold_map


def test_f14_kept_map_is_read_only_and_shared():
    first = threshold_map(16, 2, 16 / 3, 45)
    assert threshold_map(16, 2, 16 / 3, 45) is first
    with pytest.raises(ValueError):
        first[0, 0] = 0.0
    assert np.isfinite(first).all()
