"""F-42 unit test: only uint8 pictures are accepted (a float picture would fingerprint as 0)."""

import numpy as np
import pytest

from portraits.imaging import same_photo as sp


@pytest.mark.parametrize("dtype", [np.float32, np.float64, np.uint16, np.int64])
def test_f42_non_uint8_images_are_refused(dtype):
    img = np.zeros((40, 50, 3), dtype)
    with pytest.raises(TypeError):
        sp.fingerprint(img)
    with pytest.raises(TypeError):
        sp.feature_points(img[..., 0])


def test_f42_uint8_grey_and_rgb_are_accepted():
    rng = np.random.default_rng(0)
    img = rng.integers(0, 256, (40, 50, 3), dtype=np.uint8)
    assert isinstance(sp.fingerprint(img), int)
    assert isinstance(sp.fingerprint(img[..., 0]), int)
