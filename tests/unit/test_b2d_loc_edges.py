"""B2D's own unit tests: a sized IIIF entry competes with small plain files (Neon 2.5)."""

from __future__ import annotations

from portraits.sources import loc

IIIF = "https://tile.loc.gov/image-services/iiif/service:pnp:cph:3x99900:"


def _data(entries: list[dict]) -> dict:
    return {"item": {}, "resources": [{"files": [entries]}]}


def test_b2d_a_sized_iiif_entry_beats_plain_thumbnails():
    files, info_url = loc._files(
        _data(
            [
                {"mimetype": "image/gif", "url": "https://tile.loc.gov/t.gif",
                 "width": 150, "height": 200, "size": 9000},
                {"mimetype": "image/jpeg", "url": "https://tile.loc.gov/m.jpg",
                 "width": 480, "height": 640, "size": 60000},
                {"mimetype": "image/jpeg", "info": IIIF + "x/info.json",
                 "url": IIIF + "x/full/pct:100/0/default.jpg", "width": 3000, "height": 4000},
            ]
        )
    )
    assert info_url == IIIF + "x/info.json"
    chosen = loc._largest(files, (None, None))
    assert chosen["url"] == IIIF + "x/full/pct:100/0/default.jpg"
    assert (chosen["width"], chosen["height"]) == (3000, 4000)


def test_b2d_an_unsized_iiif_entry_stays_a_fallback_beside_sized_plain_files():
    files, _ = loc._files(
        _data(
            [
                {"mimetype": "image/jpeg", "url": "https://tile.loc.gov/m.jpg",
                 "width": 480, "height": 640, "size": 60000},
                {"mimetype": "image/jpeg", "info": IIIF + "y/info.json"},
            ]
        )
    )
    assert [f["url"] for f in files] == ["https://tile.loc.gov/m.jpg"]
