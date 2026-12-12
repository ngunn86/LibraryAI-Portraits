"""Batch C5, regression tests for Gemini Neon's round 2 audit, R2-4 (the model client's part):
the cloud image model's answer bypassed `decode_image` and could poison the step cache
(PIP-22, PIP-13, RUN-03).

Neon R2-4 (1, 2): `models/client.py`'s `_answer_image` returned a data URL's bytes as they came
whenever they started with the PNG signature, so a truncated PNG was cached and try 2 never ran;
any other format was opened with a bare `Image.open` (no format list, no bomb limit, no EXIF
turn) and re-saved as PNG, alpha and all. The accepted fix (triage, C5): the cloud answer goes
through `decode_image` (alpha composited, clean 8-bit PNG); a bad image is no answer, so try 2
runs and nothing is cached.

Shapes fixed here (the plainest where the triage is silent):
- `ModelClient.call_image(request)` decodes the answer's image with
  `portraits.imaging.io.decode_image(data, ctx.settings.value("max_decode_megapixels"))`. An
  answer whose image doesn't decode (truncated, or over the limit: `ImageTooLargeError`) counts
  as an answer without an image: try 2 is asked, as for an answer without an image (F-17, B4a),
  and two such answers raise `ModelAnswerInvalid`. Nothing bad is ever put in the step cache.
- `ImageAnswer.image` is a whole, opaque, 8-bit RGB PNG: upright (the EXIF orientation applied,
  none left), any alpha composited onto white (as R2-9's `model_image` does, triage C3). A clean
  opaque 8-bit PNG answer keeps its pixels (F-17's `answer.image == made` still holds for one).
- The step cache (`step_cache`) holds the clean PNG, so asking again returns it with nothing
  sent.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "c5" / "c5_helpers.py"


def _load():
    name = "c5_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


C = _load()
h = C.h


def test_c5_a_truncated_png_answer_is_no_answer_try_2_runs_and_only_the_good_image_is_cached(
    tmp_path, monkeypatch
):
    """Neon R2-4 (1): a PNG cut short was returned at once and cached; it is no answer, so try 2
    is asked, and the cache holds try 2's whole image."""
    from portraits.models.client import make_model_client

    good = h.png(96, 96, seed=11)
    respond = C.answers(
        C.image_answer(C.data_url("image/png", C.truncated_png())),
        C.image_answer(C.data_url("image/png", good)),
    )
    ctx, http, _ = C.cloud_ctx(tmp_path, monkeypatch, respond)
    run_id = h.add_run(ctx.db)
    request = C.image_request(run_id)

    answer = make_model_client(ctx).call_image(request)

    assert len(http.posts) == 2, "try 2 must run after a truncated image"
    _, pixels = C.png_pixels(answer.image)
    _, expected = C.png_pixels(good)
    np.testing.assert_array_equal(pixels, expected)

    # asked again: the cached image is the good one, and nothing is sent
    again = make_model_client(ctx).call_image(request)
    assert len(http.posts) == 2
    _, cached = C.png_pixels(again.image)
    np.testing.assert_array_equal(cached, expected)


def test_c5_two_truncated_png_answers_raise_and_nothing_is_cached(tmp_path, monkeypatch):
    """Neon R2-4 (1): two bad images raise `ModelAnswerInvalid`, and the step cache stays empty,
    so a later run asks again instead of failing on a poisoned entry."""
    from portraits.models.client import ModelAnswerInvalid, make_model_client

    bad = C.image_answer(C.data_url("image/png", C.truncated_png()))
    ctx, http, _ = C.cloud_ctx(tmp_path, monkeypatch, lambda u, b, hd: bad)
    run_id = h.add_run(ctx.db)
    request = C.image_request(run_id)

    with pytest.raises(ModelAnswerInvalid):
        make_model_client(ctx).call_image(request)
    assert len(http.posts) == 2
    assert C.cache_rows(ctx.db) == 0

    with pytest.raises(ModelAnswerInvalid):
        make_model_client(ctx).call_image(request)
    assert len(http.posts) == 4, "a bad image must never be served from the cache"


@pytest.mark.parametrize("mime", ["image/png", "image/jpeg"])
def test_c5_an_image_answer_over_the_decode_limit_is_no_answer_and_nothing_is_cached(
    tmp_path, monkeypatch, mime
):
    """Neon R2-4 (2): the answer's image skipped the bomb limit (`max_decode_megapixels`); one
    over it is no answer: try 2 runs, then `ModelAnswerInvalid`, and nothing is cached."""
    from portraits.models.client import ModelAnswerInvalid, make_model_client

    fmt = "PNG" if mime == "image/png" else "JPEG"
    big = h.encoded(fmt, 200, 150, seed=7)  # 0.03 megapixels, over the test's 0.01
    answer = C.image_answer(C.data_url(mime, big))
    ctx, http, _ = C.cloud_ctx(
        tmp_path, monkeypatch, lambda u, b, hd: answer, overrides={"max_decode_megapixels": 0.01}
    )
    run_id = h.add_run(ctx.db)

    with pytest.raises(ModelAnswerInvalid):
        make_model_client(ctx).call_image(C.image_request(run_id))
    assert len(http.posts) == 2
    assert C.cache_rows(ctx.db) == 0


def test_c5_a_jpeg_answer_with_an_exif_orientation_comes_back_an_upright_clean_png(
    tmp_path, monkeypatch
):
    """Neon R2-4 (2): a JPEG data URL with EXIF Orientation 6 was re-saved as PNG without being
    turned, its EXIF dropped, so the copy stayed sideways; it comes back upright, as
    `decode_image` reads it."""
    from portraits.imaging.io import decode_image
    from portraits.models.client import make_model_client

    jpeg = C.jpeg_with_orientation(120, 80, 6)  # stored 120 wide x 80 high, shown 80 x 120
    upright = decode_image(jpeg, 100.0)
    assert (upright.width, upright.height) == (80, 120)

    answer_doc = C.image_answer(C.data_url("image/jpeg", jpeg))
    ctx, http, _ = C.cloud_ctx(tmp_path, monkeypatch, lambda u, b, hd: answer_doc)
    run_id = h.add_run(ctx.db)

    answer = make_model_client(ctx).call_image(C.image_request(run_id))

    assert len(http.posts) == 1
    img, pixels = C.png_pixels(answer.image)
    assert img.mode == "RGB"
    assert img.size == (80, 120), f"the copy is {img.size}, not turned upright"
    np.testing.assert_allclose(pixels.astype(int), upright.rgb.astype(int), atol=2)


@pytest.mark.parametrize(("fmt", "mime"), [("WEBP", "image/webp"), ("PNG", "image/png")])
def test_c5_an_image_answer_with_alpha_comes_back_opaque_composited_onto_white(
    tmp_path, monkeypatch, fmt, mime
):
    """Neon R2-4 (2): an answer with an alpha channel was kept as RGBA (a WebP re-saved, a PNG
    passed through); the alpha is composited onto white and the PNG is opaque 8-bit RGB."""
    from portraits.models.client import make_model_client

    data = C.half_transparent(fmt, 64, 48)
    answer_doc = C.image_answer(C.data_url(mime, data))
    ctx, http, _ = C.cloud_ctx(tmp_path, monkeypatch, lambda u, b, hd: answer_doc)
    run_id = h.add_run(ctx.db)

    answer = make_model_client(ctx).call_image(C.image_request(run_id))

    img, pixels = C.png_pixels(answer.image)
    assert img.mode == "RGB", f"the answer's PNG is {img.mode}, not opaque RGB"
    assert img.size == (64, 48)
    np.testing.assert_allclose(pixels[:, :30].astype(int), 0, atol=2)  # opaque black stays
    np.testing.assert_allclose(pixels[:, 34:].astype(int), 255, atol=2)  # transparent: white
