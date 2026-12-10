"""F-43 unit tests: preview encoding edges and the real client's image checks."""

from __future__ import annotations

import numpy as np
import pytest

from portraits.models.client import _check_image
from portraits.models.same_photo_check import _pair_key, _preview_png, _prompt_text


def test_f43_previews_pass_the_model_clients_own_image_checks():
    rng = np.random.default_rng(0)
    for image in (
        rng.integers(0, 256, (1700, 900, 3), dtype=np.uint8),  # noisy: the largest PNG
        rng.integers(0, 256, (300, 2000), dtype=np.uint8),
    ):
        _check_image(0, _preview_png(image), 800)  # raises if refused


@pytest.mark.parametrize(
    "image",
    [np.zeros((10, 10), np.float32), np.zeros((10, 10, 4), np.uint8), np.zeros(10, np.uint8)],
)
def test_f43_a_preview_that_isnt_uint8_grey_or_rgb_is_refused(image):
    with pytest.raises(ValueError):
        _preview_png(image)


def test_f43_the_pair_key_is_order_sensitive_so_callers_sort_and_the_header_is_not_sent():
    a, b = "a" * 64, "b" * 64
    assert _pair_key((a, b)) != _pair_key((b, a))  # callers sort; the key itself is plain
    assert "Send:" not in _prompt_text()
