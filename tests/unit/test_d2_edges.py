"""Builder's unit tests for review batch D2: edges of the LoC JP2 rule, file-name titles and
upright sizes (Neon 5.4, 5.8, 5.13)."""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from portraits.pipeline.portrait import _upright
from portraits.sources import loc
from portraits.sources.commons import title_from_file_name

INFO = "https://tile.loc.gov/image-services/iiif/service:pnp:cph:1:2/info.json"


def _item(entries: list[dict]) -> dict:
    return {"item": {}, "resources": [{"files": [entries]}]}


def test_d2_loc_a_jp2_master_with_an_iiif_link_gives_the_services_full_jpeg():
    files, info_url = loc._files(_item([
        {"mimetype": "image/jp2", "info": INFO, "url": "https://tile.loc.gov/x/2u.jp2",
         "width": 4000, "height": 5000, "size": 9000000},
    ]))
    assert info_url == INFO
    assert files == [{"url": INFO.removesuffix("/info.json") + "/full/max/0/default.jpg",
                      "mime": "image/jpeg", "width": 4000, "height": 5000, "size": None}]


def test_d2_loc_an_iiif_entry_named_jp2_but_serving_jpeg_is_a_jpeg():
    files, _ = loc._files(_item([
        {"mimetype": "image/jp2", "info": INFO, "width": 4000, "height": 5000},
    ]))
    assert [(f["mime"], f["url"].endswith("/full/max/0/default.jpg")) for f in files] == [
        ("image/jpeg", True)]


def test_d2_loc_a_plain_jp2_entry_is_left_out_beside_a_tiff():
    files, _ = loc._files(_item([
        {"mimetype": "image/jp2", "url": "https://tile.loc.gov/x/2u.jp2", "width": 9, "height": 9},
        {"mimetype": "image/tiff", "url": "https://tile.loc.gov/x/2u.tif", "width": 8, "height": 8},
    ]))
    assert [f["mime"] for f in files] == ["image/tiff"]


@pytest.mark.parametrize(("name", "title"), [
    ("File:Charles_Fillmore.jpg", "Charles Fillmore"),
    ("File:Emma Curtis Hopkins in 1890.jpeg", "Emma Curtis Hopkins in 1890"),
    ("File:H. Emilie Cady", "H. Emilie Cady"),  # no extension: nothing cut
    ("File:.jpg", ".jpg"),  # only an extension: kept rather than empty
    ("File:  ", None),
])
def test_d2_title_from_file_name(name, title):
    assert title_from_file_name(name) == title


def _jpeg(width: int, height: int, orientation: int | None) -> bytes:
    buf = io.BytesIO()
    exif = Image.Exif()
    if orientation is not None:
        exif[0x0112] = orientation
    Image.fromarray(np.zeros((height, width, 3), np.uint8)).save(buf, "JPEG", exif=exif.tobytes())
    return buf.getvalue()


@pytest.mark.parametrize(("orientation", "size"), [
    (None, (40, 30)), (1, (40, 30)), (3, (40, 30)), (5, (30, 40)), (6, (30, 40)),
    (8, (30, 40)),
])
def test_d2_upright_size_follows_the_exif_orientation(orientation, size):
    assert _upright(_jpeg(40, 30, orientation)) == ("JPEG", *size)


def test_d2_an_mpo_original_publishes_as_a_jpeg(tmp_path):
    """Review of 3441bfe: a camera JPEG with extra frames opens as MPO; it publishes as a jpeg
    original, its bytes unchanged."""
    import hashlib
    import importlib.util
    from pathlib import Path

    from portraits.pipeline.portrait import publish_portrait

    path = Path(__file__).resolve().parents[1] / "fixtures" / "f24" / "f24_helpers.py"
    spec = importlib.util.spec_from_file_location("d2_unit_f24_helpers", path)
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)

    e = h.example()
    height, width = e["mask"].shape
    buf = io.BytesIO()
    Image.fromarray(e["rgb"], "RGB").save(buf, "MPO", save_all=True,
                                          append_images=[Image.new("RGB", (width, height))])
    data = buf.getvalue()
    assert _upright(data) == ("MPO", width, height)

    ctx = h.make_ctx(tmp_path)
    cid = h.add_candidate(ctx.db, h.TID, "public_domain")
    with ctx.db:
        ctx.db.execute("UPDATE candidates SET format = 'jpeg', width = ?, height = ?, sha256 = ?,"
                       " bytes = ? WHERE candidate_id = ?",
                       (width, height, hashlib.sha256(data).hexdigest(), len(data), cid))
    result = publish_portrait(ctx, h.make_draft(h.TID, cid, original=data))
    original = next(f for f in result.record["files"] if f["role"] == "original")
    assert (original["name"], original["format"]) == ("original.jpg", "jpeg")
    assert (original["width"], original["height"]) == (width, height)
    assert ctx.store.get(f"portraits/{h.TID}/{result.portrait_id}/original.jpg") == data


def test_d2_upright_refuses_an_over_limit_png_before_reading_its_exif(monkeypatch):
    from portraits.pipeline import portrait

    monkeypatch.setattr(Image.Image, "getexif",
                        lambda self: pytest.fail("EXIF read before the size check"))
    class _Tiny:
        def value(self, key):
            return 0.0001  # 100 pixels

    monkeypatch.setattr(portrait, "SETTINGS", _Tiny())
    buf = io.BytesIO()
    Image.new("RGB", (40, 30)).save(buf, "PNG")
    with pytest.raises(ValueError, match="over the limit"):
        _upright(buf.getvalue())


def test_d2_upright_refuses_a_format_the_decoder_does_not_read():
    buf = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buf, "BMP")
    with pytest.raises(Exception):  # noqa: B017 - Pillow's own "cannot identify" error
        _upright(buf.getvalue())
