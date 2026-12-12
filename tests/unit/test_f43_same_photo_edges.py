"""F-43 unit tests: preview encoding edges and the real client's image checks."""

from __future__ import annotations

import numpy as np
import pytest

from portraits.models.client import _check_image
from portraits.models.same_photo_check import _preview_png, same_photo_check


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


def test_f43_same_photo_check_sorts_the_pair_and_the_header_is_not_sent():
    from types import SimpleNamespace

    from portraits.context import make_test_ctx
    from portraits.models.stub import stub_model_client

    answer = {"verdict": "same", "evidence": ["collar"], "differences_that_survive_copying": []}
    stub = stub_model_client({"same_photo": [answer]})
    ctx = make_test_ctx(models=stub)
    image = np.zeros((20, 20), np.uint8)
    hi, lo = SimpleNamespace(image=image, preview_sha256="f" * 64), SimpleNamespace(
        image=image, preview_sha256="0" * 64
    )
    assert same_photo_check(ctx, hi, lo).pair == ("0" * 64, "f" * 64)
    assert "Send:" not in stub.requests[0].text
