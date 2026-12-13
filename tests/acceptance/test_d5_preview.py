"""Batch D5, Neon 5.12 (helper part) and 5.19 (decoders): one hardened preview decoder (PIP-22).

The accepted fix (`brain/reviews/phase-5-gemini-triage.md`): one preview helper in
`imaging/io.py`, built on `decode_image`; the candidates (F-11), the offers (F-48) and the
requests (F-45) use it instead of their own `Image.open` decoders. (The trial and side-by-side
are batch D4's.)

Shapes these tests fix (where the triage is silent, the plainest choice):

- `portraits.imaging.io.decode_preview(data: bytes, max_px: int,
  max_megapixels: float | None = None) -> numpy.ndarray`:
  - decodes through `decode_image` (`max_megapixels` passed on; None: the settings' default, as
    `decode_image` does), so: only `FORMATS` are read (a BMP is refused), a picture over the
    limit raises `ImageTooLargeError` before decoding, the EXIF orientation is applied, 16-bit
    grey is scaled (not clipped) to 8 bits, and a picture with alpha is composited onto white;
  - returns uint8, either H x W (grey) or H x W x 3 (RGB): the builder's choice, as F-11's
    `Copy.image` takes either; values are compared here as RGB (`d5_helpers.as_rgb`);
  - at most `max_px` on its long side (aspect kept, within a pixel), never enlarged;
  - an unreadable file raises (an `OSError` or `ValueError`, `ImageTooLargeError` included).
- The callers pass the context's `max_decode_megapixels` and `preview_px`. A preview the helper
  refuses is an unreadable preview, handled as each caller handles one now: F-11 leaves the
  candidate out of the photographs (its rights-log row is kept, `preview_sha256` NULL); F-48's
  copy fetched again is left out (no pre-check of it); a `try_link` whose preview can't be read
  is refused `no_candidates`, with nothing downloaded or pre-checked.
- `sources/candidates.py`, `pipeline/offers.py` and `pipeline/requests.py` call no
  `Image.open(` of their own (Neon 5.19: one decoder, no drift).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "d5" / "d5_helpers.py"
SRC = Path(__file__).resolve().parents[2] / "src" / "portraits"


def _load():
    if "d5_helpers" in sys.modules:
        return sys.modules["d5_helpers"]
    spec = importlib.util.spec_from_file_location("d5_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["d5_helpers"] = module
    spec.loader.exec_module(module)
    return module


D = _load()
TID = D.TID


@pytest.fixture(autouse=True)
def _forget():
    yield
    D.forget_f11()
    D.forget_fakes()


# --- the helper ------------------------------------------------------------------------------


def test_d5_decode_preview_reads_only_the_format_list():
    """Neon 5.12 (helper): a BMP preview (not in `FORMATS`) is refused."""
    from portraits.imaging.io import decode_preview

    with pytest.raises((OSError, ValueError)):
        decode_preview(D.bmp(D.gradient(30, 20)), 1600)
    assert decode_preview(D.png(D.gradient(30, 20)), 1600).dtype == np.uint8


def test_d5_decode_preview_refuses_a_picture_over_the_size_limit():
    """Neon 5.12 (helper): the decode limit applies to previews too."""
    from portraits.imaging.io import ImageTooLargeError, decode_preview

    data = D.png(np.zeros((1000, 1000), np.uint8))  # 1 megapixel
    with pytest.raises(ImageTooLargeError):
        decode_preview(data, 1600, max_megapixels=0.5)
    assert decode_preview(data, 100, max_megapixels=2.0).shape[:2] == (100, 100)


def test_d5_decode_preview_turns_an_exif_rotated_preview_upright():
    """Neon 5.12 (helper): the EXIF orientation is applied (a rotated preview isn't compared or
    pre-checked sideways)."""
    from portraits.imaging.io import decode_image, decode_preview

    stored = D.gradient(60, 40)  # 60 wide, 40 tall as stored
    data = D.jpeg_with_orientation(stored, 6)

    out = D.as_rgb(decode_preview(data, 1600))

    assert out.shape[:2] == (60, 40), "shown 40 wide and 60 tall"
    upright = decode_image(data).rgb
    np.testing.assert_allclose(out.astype(float), upright.astype(float), atol=2)


def test_d5_decode_preview_scales_16_bit_grey_instead_of_clipping():
    """Neon 5.12 (helper): a 16-bit grey preview at half scale comes out mid-grey, not white."""
    from portraits.imaging.io import decode_preview

    out = D.as_rgb(decode_preview(D.png16(20, 10, 32896), 1600))  # 128 x 257

    np.testing.assert_allclose(out.astype(float), 128.0, atol=1)


def test_d5_decode_preview_puts_alpha_onto_white():
    """Neon 5.12 (helper): a transparent preview is composited onto white, not left black."""
    from portraits.imaging.io import decode_preview

    clear = D.as_rgb(decode_preview(D.rgba_png(16, 12, 0), 1600))
    half = D.as_rgb(decode_preview(D.rgba_png(16, 12, 128), 1600))
    solid = D.as_rgb(decode_preview(D.rgba_png(16, 12, 255, (200, 40, 40)), 1600))

    np.testing.assert_allclose(clear.astype(float), 255.0, atol=1)
    np.testing.assert_allclose(half.astype(float), 255 * (1 - 128 / 255), atol=2)
    np.testing.assert_allclose(solid.astype(float),
                               np.broadcast_to([200.0, 40.0, 40.0], solid.shape), atol=1)


def test_d5_decode_preview_fits_max_px_and_never_enlarges():
    """Neon 5.12 (helper): the long side is at most `max_px`; a small preview isn't enlarged."""
    from portraits.imaging.io import decode_preview

    big = decode_preview(D.png(D.gradient(400, 200)), 100)
    small = decode_preview(D.png(D.gradient(40, 20)), 100)

    assert big.dtype == np.uint8 and big.shape[1] == 100 and abs(big.shape[0] - 50) <= 1
    assert small.shape[:2] == (20, 40)


# --- the callers -----------------------------------------------------------------------------


def test_d5_candidates_decode_previews_through_the_helper(tmp_path, monkeypatch):
    """Neon 5.12 (candidates): F-11's previews are read by the hardened helper with the
    context's limit: upright, alpha on white; a BMP or an over-limit preview is left out."""
    from portraits.sources.candidates import gather_photographs

    w = D.f11()
    ctx, server, _stub, teacher = D.f11_rig(
        tmp_path, monkeypatch, overrides={"max_decode_megapixels": 0.01})  # 10,000 px
    cands = {
        "rot": w.candidate("loc", "9990055101", width=3000, height=4200),
        "alpha": w.candidate("loc", "9990055102", width=2900, height=4100),
        "bmp": w.candidate("wellcome", "d5w0103", width=2800, height=4000),
        "big": w.candidate("wellcome", "d5w0104", width=2700, height=3900),
    }
    w.WORLD.found.update({"loc": [cands["rot"], cands["alpha"]],
                          "wellcome": [cands["bmp"], cands["big"]]})
    server.serve(cands["rot"].preview_url, D.jpeg_with_orientation(D.gradient(60, 40), 6))
    server.serve(cands["alpha"].preview_url, D.rgba_png(40, 60, 0), content_type="image/png")
    server.serve(cands["bmp"].preview_url, D.bmp(D.gradient(40, 60)), content_type="image/bmp")
    server.serve(cands["big"].preview_url, D.png(D.gradient(200, 200)),
                 content_type="image/png")

    photos = gather_photographs(ctx, teacher)

    copies = {c.source_id: c for p in photos for c in p.copies}
    assert set(copies) == {"9990055101", "9990055102"}, "the BMP and the over-limit preview"
    assert copies["9990055101"].image.shape[:2] == (60, 40), "turned upright"
    np.testing.assert_allclose(D.as_rgb(copies["9990055102"].image).astype(float), 255.0,
                               atol=1)
    rows = dict(ctx.db.execute("SELECT source_id, preview_sha256 FROM candidates"))
    assert rows["d5w0103"] is None and rows["d5w0104"] is None, "logged, with no preview"


def test_d5_offers_decode_a_copy_fetched_again_through_the_helper(tmp_path, monkeypatch):
    """Neon 5.12 (offers): a copy F-48 fetches again whose preview the helper refuses (a BMP)
    is left out: it is never pre-checked."""
    from portraits.pipeline.offers import better_copy_offers
    from portraits.pipeline.teacher import process_teacher

    W = D.f23()
    h = D.f48()
    teacher = W.TeacherSpec(
        TID, "Charles Fillmore", 1854, 1948, wikidata_qid="Q9900002301",
        photos=[W.PhotoSpec("d5-of", [W.CopySpec("d5-of-big", date="1910"),
                                      W.CopySpec("d5-of-small", scale=0.49, date="1910")],
                            size=(760, 1000))],
    )
    world = D.request_world(tmp_path, monkeypatch, [teacher])
    first = process_teacher(world.ctx, TID, run_id=W.RUN_ID)
    assert len(first.published) == 1 and world.of("precheck") == ["d5-of-big"], world.events
    small = world.copies["d5-of-small"]
    world.server.serve(small.preview_url, D.bmp(small.rgb), "image/bmp")
    h.later_run(world)  # the first preview has left the client's cache

    offers = better_copy_offers(world.ctx, SimpleNamespace(teacher_id=TID), [],
                                run_id=W.RUN_ID)

    assert "d5-of-small" in world.of("preview"), "the copy was fetched again"
    assert "d5-of-small" not in world.of("precheck"), "an unreadable preview isn't pre-checked"
    assert offers == []


def test_d5_a_try_link_preview_is_decoded_through_the_helper(tmp_path, monkeypatch):
    """Neon 5.12 (requests): a pasted link whose preview the helper refuses (a BMP) is refused
    `no_candidates`; nothing is downloaded, pre-checked or published."""
    W = D.f23()
    H = D.f45()
    teacher = W.TeacherSpec(TID, "Charles Fillmore", 1854, 1948, wikidata_qid="Q9900002301",
                            photos=[W.PhotoSpec("d5-bmp", [W.CopySpec("d5-bmp", date="1900")])])
    world = D.request_world(tmp_path, monkeypatch, [teacher])
    ctx = world.ctx
    copy = world.copies["d5-bmp"]
    world.server.serve(copy.preview_url, D.bmp(copy.rgb), "image/bmp")
    H.LINKS.found[("loc", copy.source_id)] = H.linked_candidate(world, "d5-bmp")
    the_item = H.item(511, "try_link", TID, None, link=H.link_to(world, "d5-bmp"))

    H.settle(ctx, the_item)

    row = H.request_row(ctx.db, the_item["id"])
    assert (row["status"], row["refused_reason"]) == ("refused", "no_candidates"), row
    assert "d5-bmp" in world.of("preview")
    assert world.of("download") == [] and world.of("precheck") == []
    assert ctx.db.execute("SELECT COUNT(*) FROM portraits").fetchone()[0] == 0


def test_d5_no_caller_keeps_its_own_preview_decoder():
    """Neon 5.19 (decoders) / 5.12: the candidates, offers and requests read previews only
    through `imaging/io.py`'s helper."""
    for rel in ("sources/candidates.py", "pipeline/offers.py", "pipeline/requests.py"):
        text = (SRC / rel).read_text(encoding="utf-8")
        assert "Image.open(" not in text, rel
        assert "decode_preview" in text, rel
