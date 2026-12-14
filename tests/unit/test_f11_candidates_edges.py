"""F-11 edge cases: merging duplicates, file kinds, photograph ids, download errors."""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest

from portraits.context import make_test_ctx
from portraits.db.store import open_test_db
from portraits.net.client import HttpStatusError
from portraits.sources import candidates as cm
from portraits.sources.registry import FoundCandidate

TID = "charles-fillmore"


def _cand(source_id, matched_by, file_url=None, **kw):
    return FoundCandidate(
        source="commons",
        source_id=source_id,
        file_url=file_url or f"https://upload.wikimedia.org/{source_id}",
        matched_by=matched_by,
        verdict="tier1",
        licence_tier=1,
        **kw,
    )


def test_f11_merge_keeps_the_strongest_rule_in_any_order():
    weak, strong = _cand("a", "name_dates"), _cand("a", "wikidata_p18")
    assert [c.matched_by for c in cm._merge([weak, strong])] == ["wikidata_p18"]
    assert [c.matched_by for c in cm._merge([strong, weak])] == ["wikidata_p18"]


def test_f11_merge_by_the_same_file_link():
    a = _cand("a", "commons_p180", file_url="https://upload.wikimedia.org/x.jpg")
    b = _cand("b", "name_dates", file_url="https://upload.wikimedia.org/x.jpg")
    c = _cand("c", "name_dates")
    assert [x.source_id for x in cm._merge([b, a, c])] == ["a", "c"]


def test_f11_extension_from_the_files_own_bytes():
    assert cm._extension(b"\xff\xd8\xff\xe0rest") == "jpg"
    assert cm._extension(b"\x89PNG\r\n\x1a\nrest") == "png"
    assert cm._extension(b"II*\x00rest") == "tif"
    assert cm._extension(b"MM\x00*rest") == "tif"
    assert cm._extension(b"GIF89arest") == "gif"  # Neon 5.8
    assert cm._extension(b"RIFF\x00\x00\x00\x00WEBPrest") == "webp"
    with pytest.raises(ValueError):  # JPEG 2000 isn't an original (Neon 5.8, claude)
        cm._extension(b"\x00\x00\x00\x0cjP  \r\n\x87\n")


def _ctx():
    db = open_test_db()
    db.execute(
        "INSERT INTO teachers (teacher_id, name, aliases, key_works) VALUES (?, ?, ?, ?)",
        (TID, "Charles Fillmore", json.dumps([]), json.dumps([])),
    )
    db.commit()
    return make_test_ctx(db=db)


def _link(db, cid, pid, set_aside=None):
    db.execute(
        "INSERT OR IGNORE INTO photographs (photograph_id, teacher_id, set_aside_reason)"
        " VALUES (?, ?, ?)",
        (pid, TID, set_aside),
    )
    db.execute(
        "INSERT INTO candidates (candidate_id, teacher_id, source, photograph_id)"
        " VALUES (?, ?, 'commons', ?)",
        (cid, TID, pid),
    )
    db.commit()


def _copy(cid):
    return SimpleNamespace(candidate_id=cid)


def test_f11_photograph_ids_reuse_known_ones_and_number_new_ones_after_the_highest():
    ctx = _ctx()
    _link(ctx.db, "commons:a", f"{TID}-ph1")
    _link(ctx.db, "commons:b", f"{TID}-ph4")
    ids = cm._photograph_ids(ctx, TID, [[_copy("commons:new")], [_copy("commons:b")]])
    assert ids == [f"{TID}-ph5", f"{TID}-ph4"]


def test_f11_a_merged_group_keeps_its_set_aside_id_and_ids_are_never_shared():
    ctx = _ctx()
    _link(ctx.db, "commons:a", f"{TID}-ph1")
    _link(ctx.db, "commons:b", f"{TID}-ph1")
    _link(ctx.db, "commons:c", f"{TID}-ph2", set_aside="draft failed twice")
    merged = [_copy("commons:a"), _copy("commons:b"), _copy("commons:c")]
    ids = cm._photograph_ids(ctx, TID, [merged, [_copy("commons:a")]])
    assert ids == [f"{TID}-ph2", f"{TID}-ph1"]


class _Http:
    def __init__(self, status, body=b""):
        self.resp = SimpleNamespace(ok=200 <= status < 300, status=status, body=body)

    def get(self, url, **kw):
        return self.resp


def _a_copy():
    return cm.Copy(
        candidate_id="commons:a",
        teacher_id=TID,
        source="commons",
        source_id="a",
        matched_by="wikidata_p18",
        licence_tier=1,
        width=10,
        height=10,
        file_url="https://upload.wikimedia.org/a.jpg",
        preview_url="https://upload.wikimedia.org/a-small.jpg",
        preview_sha256="0" * 64,
        image=np.zeros((4, 4), np.uint8),
    )


def test_f11_a_failed_download_raises_and_stores_nothing():
    ctx = _ctx()
    ctx.http = _Http(404)
    with pytest.raises(HttpStatusError):
        cm.download_original(ctx, _a_copy(), f"{TID}-1")  # the store refuses every call


def test_f11_a_copy_without_a_file_link_is_refused():
    ctx = _ctx()
    copy = _a_copy()
    copy.file_url = None
    with pytest.raises(ValueError):
        cm.download_original(ctx, copy, f"{TID}-1")


def test_f11_download_original_skips_the_client_cache():
    ctx = _ctx()
    seen = []

    class _Recording(_Http):
        def get(self, url, **kw):
            seen.append(kw)
            return self.resp

    ctx.http = _Recording(404)
    with pytest.raises(HttpStatusError):
        cm.download_original(ctx, _a_copy(), f"{TID}-1")
    assert seen == [{"cache": False}]


def test_f11_merging_two_known_photographs_is_logged():
    ctx = _ctx()
    _link(ctx.db, "commons:a", f"{TID}-ph1")
    _link(ctx.db, "commons:b", f"{TID}-ph2")
    ids = cm._photograph_ids(ctx, TID, [[_copy("commons:a"), _copy("commons:b")]])
    assert ids == [f"{TID}-ph1"]
    warnings = [m for level, m in ctx.log.records if level == "warning"]
    assert warnings == [
        f"grouping merged photographs {TID}-ph1, {TID}-ph2 of {TID}; kept {TID}-ph1"
    ]


def test_f11_one_known_photograph_logs_nothing():
    ctx = _ctx()
    _link(ctx.db, "commons:a", f"{TID}-ph1")
    cm._photograph_ids(ctx, TID, [[_copy("commons:a"), _copy("commons:new")]])
    assert ctx.log.records == []
