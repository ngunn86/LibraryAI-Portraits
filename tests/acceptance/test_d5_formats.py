"""Batch D5, Neon 5.8 (`_extension` part): GIF and WebP originals download (SRC-05, OUT-11).

The accepted fix (`brain/reviews/phase-5-gemini-triage.md`): `download_original` recognises GIF
and WebP by their own first bytes, as it does JPEG, PNG and TIFF. *claude:* LoC's JPEG 2000
masters aren't used as originals (the package contract has no `jp2`; batch D2 skips them in
`sources/loc.py`), so a JPEG 2000 file stays refused here.

Shapes these tests fix (F-11's, extended):

- `portraits.sources.candidates.download_original(ctx, copy, portrait_id) -> StoredOriginal`
  stores a GIF (`GIF87a`/`GIF89a`) as `original.gif` and a WebP (`RIFF....WEBP`) as
  `original.webp`, byte for byte, at F-37's `portrait_path(teacher_id, portrait_id, ...)`, and
  writes their SHA-256 and size on the copy's rights-log row.
- A JPEG 2000 file (C3's `tiny.jp2`) is still refused with `ValueError`, and nothing is stored.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "d5" / "d5_helpers.py"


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


def _copy(cand):
    import numpy as np

    from portraits.sources.candidates import Copy
    from portraits.sources.rights_log import candidate_id_for

    return Copy(
        candidate_id=candidate_id_for(cand.source, cand.source_id), teacher_id=TID,
        source=cand.source, source_id=cand.source_id, matched_by=cand.matched_by,
        licence_tier=1, width=cand.width, height=cand.height, file_url=cand.file_url,
        preview_url=cand.preview_url, preview_sha256="0" * 64,
        image=np.zeros((4, 4, 3), np.uint8),
    )


def _archive_files(tmp_path):
    root = tmp_path / "archive"
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


def test_d5_gif_and_webp_originals_download_and_jpeg_2000_stays_refused(tmp_path, monkeypatch):
    """Neon 5.8 (`_extension`): a GIF or WebP original a source accepted is stored as
    `original.gif` / `original.webp`; a JPEG 2000 file is refused (claude) and nothing is
    stored."""
    from portraits.files import portrait_path
    from portraits.sources.candidates import download_original

    w = D.f11()
    ctx, server, _stub, _teacher = D.f11_rig(tmp_path, monkeypatch)
    pic = D.gradient(40, 30)
    files = {"gif": D.gif(pic), "webp": D.webp(pic)}

    for n, (ext, data) in enumerate(files.items()):
        cand = w.candidate("commons", f"File:D5 original {ext}.{ext}",
                           file_url=f"https://upload.wikimedia.org/wikipedia/commons/d/d5/"
                                    f"D5_original.{ext}")
        server.serve(cand.file_url, data, content_type=f"image/{ext}")
        pid = f"{TID}-{n + 1}"

        stored = download_original(ctx, _copy(cand), pid)

        assert stored.rel_path == portrait_path(TID, pid, f"original.{ext}"), ext
        assert ctx.store.get(stored.rel_path) == data, "stored byte for byte"
        assert stored.sha256 == hashlib.sha256(data).hexdigest()
        assert stored.bytes == len(data)

    stored_before = _archive_files(tmp_path)
    jp2 = D.C3_JP2.read_bytes()
    cand = w.candidate("loc", "9990055009",
                       file_url="https://tile.loc.gov/storage-services/service/pnp/d5/x.jp2")
    server.serve(cand.file_url, jp2, content_type="image/jp2")
    with pytest.raises(ValueError):
        download_original(ctx, _copy(cand), f"{TID}-9")
    assert _archive_files(tmp_path) == stored_before, "nothing stored for a JPEG 2000 file"
