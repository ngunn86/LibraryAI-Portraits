"""Batch B3a, Neon 3.5 part 1: `same_photo.py` uses F-39's helpers instead of its own copies.

Covers the accepted fix in `brain/reviews/phases-1-4-gemini-triage.md` (row 3.5; the upscale part
is put off to F-27): `portraits.imaging.same_photo` turns pictures grey with F-39's
`portraits.imaging.io.grey` (then clipped, x 255, truncated to uint8, as now) and fingerprints them
with F-39's `portraits.imaging.ops.dhash` (its '0'/'1' text read as an int, first bit most
significant), so its private `_grey8`/`_dhash` copies go. Results are unchanged: F-42's locked
tests still hold, and the fingerprints still equal `prototype/parity/results.json`'s hashes.

The spies wrap the real helpers (results pass through) and are set both on the F-39 module and
on `same_photo` itself, so either `from portraits.imaging import ops` or
`from portraits.imaging.ops import dhash` is seen.

SIFT matching is not covered here: F-39's `ops.sift_ransac_inliers(a, b)` takes two pictures
(no mirror, no cached feature points), while F-42's locked tests need each picture's feature
points computed once per grouping and the mirror tried; `ops.py` isn't in B3a's files.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

_F39 = Path(__file__).resolve().parents[1] / "fixtures" / "f39" / "f39_helpers.py"
_spec = importlib.util.spec_from_file_location("f39_helpers_b3a", _F39)
F39 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(F39)


def _spy(monkeypatch, module, name: str, owner) -> list:
    calls = []
    real = getattr(module, name)

    def spy(*args, **kwargs):
        calls.append(name)
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, spy)
    monkeypatch.setattr(owner, name, spy, raising=False)
    return calls


def _grey8(rgb: np.ndarray) -> np.ndarray:
    from portraits.imaging.io import grey

    return (np.clip(grey(rgb), 0, 1) * 255).astype(np.uint8)


def test_b3a_fingerprint_uses_f39s_grey_and_dhash_with_the_same_result(monkeypatch):
    """Neon 3.5: fingerprint goes through io.grey and ops.dhash; the value is unchanged."""
    from portraits.imaging import io as imaging_io
    from portraits.imaging import ops, same_photo

    tid = F39.EXAMPLES[0]
    rgb = F39.original_rgb(tid)
    want = int(ops.dhash(_grey8(rgb)), 2)

    greys = _spy(monkeypatch, imaging_io, "grey", same_photo)
    hashes = _spy(monkeypatch, ops, "dhash", same_photo)
    got = same_photo.fingerprint(rgb)

    assert greys, "same_photo.fingerprint didn't use portraits.imaging.io.grey"
    assert hashes, "same_photo.fingerprint didn't use portraits.imaging.ops.dhash"
    assert got == want
    assert got == int(F39.results()["dhash"]["values"][tid]["hash"], 2)


def test_b3a_feature_points_use_f39s_grey(monkeypatch):
    """Neon 3.5: feature_points greys the picture through io.grey; still one run per call."""
    from portraits.imaging import io as imaging_io
    from portraits.imaging import same_photo

    rgb = F39.original_rgb(F39.EXAMPLES[1])
    greys = _spy(monkeypatch, imaging_io, "grey", same_photo)
    before = same_photo.same_photo_stats()["feature_point_runs"]
    same_photo.feature_points(rgb)
    assert greys, "same_photo.feature_points didn't use portraits.imaging.io.grey"
    assert same_photo.same_photo_stats()["feature_point_runs"] == before + 1


def test_b3a_same_photo_keeps_no_private_copies_of_grey_and_dhash():
    """Neon 3.5: same_photo no longer carries its own grey weights or 9 x 8 hash (thin
    wrappers around F-39's helpers are fine)."""
    from portraits.imaging import same_photo

    src = Path(same_photo.__file__).read_text(encoding="utf-8")
    assert "0.299, 0.587, 0.114" not in src, "same_photo still carries its own grey weights"
    assert "(9, 8)" not in src, "same_photo still carries its own 9 x 8 difference hash"
