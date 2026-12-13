"""Review batch D2, part 2: publishing (F-24's `publish_portrait`) for Neon 5.4, 5.8 and 5.13.

Regression tests for Gemini Neon's Phase 5 audit (`brain/reviews/phase-5-gemini.md`), with the
fixes accepted in `brain/reviews/phase-5-gemini-triage.md`:

- **Neon 5.4:** `pipeline/portrait.py` reads the original's format and **upright** size the way
  F-39's `decode_image` does (EXIF orientation, the format list, the size limit), so a JPEG with
  EXIF Orientation 6 (stored 350 x 250, upright 250 x 350) publishes with the mask F-23 made in
  upright pixels. The original's bytes stay untouched (`original.jpg` is the draft's bytes, byte
  for byte), and its `files` entry gives the upright `width` and `height` (the mask's), as the
  viewing copy and the mask do.
- **Neon 5.8, portrait part:** GIF and WebP originals publish: `original.gif` / `original.webp`,
  `format` `gif` / `webp`, the upright size, the bytes unchanged, and the record passes the
  package contract.
- **Neon 5.13, record part:** `_source()` never writes an empty title: a rights-log row whose
  `title` is NULL or empty still publishes, and the record's `source.title` is a non-empty string
  (which fallback, e.g. the source's file name or `source_id`, is the builder's choice).

Shapes are F-24's (`tests/acceptance/test_f24_publish.py`'s docstring); the world, the drafts and
the rights-log rows come from F-24's helpers (`tests/fixtures/f24/f24_helpers.py`, read only).
Each test has its own store under `tmp_path` and its own database; nothing reaches the network.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

_F24 = Path(__file__).resolve().parents[1] / "fixtures" / "f24" / "f24_helpers.py"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


H = _load("d2_f24_helpers", _F24)
TID = H.TID


@pytest.fixture()
def ctx(tmp_path):
    return H.make_ctx(tmp_path)


def _by_role(record) -> dict:
    return {f["role"]: f for f in record["files"]}


def _point_candidate_at(db, cid: str, data: bytes, fmt: str, width: int, height: int) -> None:
    """Make the rights-log row describe `data` (the original as downloaded)."""
    with db:
        db.execute(
            "UPDATE candidates SET format = ?, width = ?, height = ?, sha256 = ?, bytes = ?"
            " WHERE candidate_id = ?",
            (fmt, width, height, hashlib.sha256(data).hexdigest(), len(data), cid),
        )


def _assert_published(ctx, record, data: bytes, name: str, fmt: str, size: tuple[int, int]):
    from portraits.delivery.contract import check_against_contract

    pid = record["portrait_id"]
    files = _by_role(record)
    original = files["original"]
    assert original["name"] == name
    assert original["format"] == fmt
    assert (original["width"], original["height"]) == size
    assert original["sha256"] == hashlib.sha256(data).hexdigest()
    assert original["bytes"] == len(data)
    on_disk = H.folder(ctx, TID, pid) / name
    assert on_disk.read_bytes() == data  # the original's bytes untouched (OUT-11)
    assert H.png(ctx.store.get(f"portraits/{TID}/{pid}/mask.png")).size == size
    assert check_against_contract("manifest", H.in_sample_manifest(record)) == []
    assert H.count(ctx.db, "SELECT count(*) FROM changes WHERE kind = 'published'"
                           " AND portrait_id = ?", pid) == 1


# --- Neon 5.4: an EXIF-rotated original ------------------------------------------------------


def _exif_rotated_jpeg(rgb: np.ndarray, orientation: int = 6) -> bytes:
    """The upright picture stored turned a quarter (counter-clockwise), with the EXIF
    Orientation that tells a viewer to turn it back: decoded upright, it is `rgb` again."""
    stored = Image.fromarray(rgb, "RGB").transpose(Image.Transpose.ROTATE_90)
    exif = Image.Exif()
    exif[0x0112] = orientation
    buf = io.BytesIO()
    stored.save(buf, "JPEG", quality=92, exif=exif.tobytes())
    return buf.getvalue()


def test_d2_exif_rotated_original_publishes_with_its_upright_size_and_bytes_unchanged(ctx):
    """Neon 5.4: an Orientation-6 JPEG (stored 350 x 250, upright 250 x 350) publishes."""
    from portraits.imaging.io import decode_image
    from portraits.pipeline.portrait import publish_portrait

    e = H.example()
    h, w = e["mask"].shape  # upright: 350 x 250 (H x W)
    data = _exif_rotated_jpeg(e["rgb"])
    with Image.open(io.BytesIO(data)) as raw:
        assert raw.size == (h, w)  # stored turned: width and height swapped
    assert decode_image(data).height == h and decode_image(data).width == w  # upright

    cid = H.add_candidate(ctx.db, TID, "public_domain")
    _point_candidate_at(ctx.db, cid, data, "jpeg", w, h)
    result = publish_portrait(ctx, H.make_draft(TID, cid, original=data))

    assert result.status == "waiting"
    _assert_published(ctx, result.record, data, "original.jpg", "jpeg", (w, h))
    view = H.png(ctx.store.get(f"portraits/{TID}/{result.portrait_id}/original-view.png"))
    assert view.size == (w, h)  # the viewing copy is upright too
    assert json.loads(ctx.store.get(f"portraits/{TID}/{result.portrait_id}/record.json")) == \
        result.record


# --- Neon 5.8: GIF and WebP originals publish ------------------------------------------------


@pytest.mark.parametrize(("pil_format", "fmt", "ext"), [("GIF", "gif", "gif"),
                                                         ("WEBP", "webp", "webp")])
def test_d2_gif_and_webp_originals_publish(ctx, pil_format, fmt, ext):
    """Neon 5.8 (portrait): GIF and WebP originals publish as `original.gif` / `.webp`."""
    from portraits.pipeline.portrait import publish_portrait

    e = H.example()
    h, w = e["mask"].shape
    buf = io.BytesIO()
    Image.fromarray(e["rgb"], "RGB").save(buf, pil_format)
    data = buf.getvalue()

    cid = H.add_candidate(ctx.db, TID, "public_domain", source_id=f"Charles_Fillmore.{ext}")
    _point_candidate_at(ctx.db, cid, data, fmt, w, h)
    result = publish_portrait(ctx, H.make_draft(TID, cid, original=data))

    assert result.status == "waiting"
    _assert_published(ctx, result.record, data, f"original.{ext}", fmt, (w, h))


# --- Neon 5.13: the record never has an empty title ------------------------------------------


@pytest.mark.parametrize("title", [None, ""])
def test_d2_a_record_never_has_an_empty_source_title(ctx, title):
    """Neon 5.13 (record): a rights-log row without a title still publishes, with a title."""
    from portraits.pipeline.portrait import portrait_record, publish_portrait

    cid = H.add_candidate(ctx.db, TID, "public_domain")
    with ctx.db:
        ctx.db.execute("UPDATE candidates SET title = ? WHERE candidate_id = ?", (title, cid))

    result = publish_portrait(ctx, H.make_draft(TID, cid))

    assert result.status == "waiting"
    source = portrait_record(ctx.db, result.portrait_id)["source"]
    assert isinstance(source["title"], str) and source["title"].strip()
    assert result.record["source"]["title"] == source["title"]
    stored = json.loads(ctx.store.get(f"portraits/{TID}/{result.portrait_id}/record.json"))
    assert stored["source"]["title"] == source["title"]
    assert H.count(ctx.db, "SELECT count(*) FROM changes WHERE kind = 'published'") == 1
