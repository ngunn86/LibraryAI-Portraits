"""F-24 builder's unit tests: refusals the acceptance tests don't name, and plain draft mistakes."""

from __future__ import annotations

import dataclasses
import importlib.util
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f24" / "f24_helpers.py"
_spec = importlib.util.spec_from_file_location("f24_helpers", _HELPERS)
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
TID = H.TID


def test_f24_a_contract_failure_names_its_field_and_sets_the_candidate_aside(tmp_path):
    from portraits.pipeline.portrait import RecordRefused, publish_portrait

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID, blank="medium")  # the pre-check never filled it
    with pytest.raises(RecordRefused) as caught:
        publish_portrait(ctx, H.make_draft(TID, cid))
    assert caught.value.field == "source.medium"
    outcome = ctx.db.execute("SELECT outcome, outcome_reason FROM candidates "
                             "WHERE candidate_id = ?", (cid,)).fetchone()
    assert outcome["outcome"] == "set_aside" and "source.medium" in outcome["outcome_reason"]
    assert not list(Path(ctx.store.root).rglob("*.png"))


def test_f24_a_held_original_is_never_adapted(tmp_path):
    from portraits.pipeline.portrait import RecordRefused, publish_portrait

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID, "cc_by_sa")
    with ctx.db:
        ctx.db.execute("UPDATE candidates SET verdict = 'held' WHERE candidate_id = ?", (cid,))
    with pytest.raises(RecordRefused) as caught:
        publish_portrait(ctx, H.make_draft(TID, cid))
    assert caught.value.field == "source.licence"
    assert H.count(ctx.db, "SELECT count(*) FROM changes") == 0


def test_f24_a_published_candidate_is_marked_used(tmp_path):
    from portraits.pipeline.portrait import publish_portrait

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID)
    pid = publish_portrait(ctx, H.make_draft(TID, cid)).portrait_id
    row = ctx.db.execute("SELECT outcome, outcome_reason FROM candidates WHERE candidate_id = ?",
                         (cid,)).fetchone()
    assert row["outcome"] == "used" and pid in row["outcome_reason"]


@pytest.mark.parametrize("change", [
    dict(enhanced=None),  # no copy, yet a route named
    dict(enhance_route="none"),  # a copy, yet no route
    dict(enhanced=None, enhance_route="none", enhance_reason=None, enhanced_used=False),
    dict(attempt=0),
    dict(enhance_route="magic"),
])
def test_f24_plain_draft_mistakes_raise_before_an_id_is_taken(tmp_path, change):
    from portraits.pipeline.portrait import publish_portrait

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID)
    draft = dataclasses.replace(H.make_draft(TID, cid), **change)
    with pytest.raises(ValueError):
        publish_portrait(ctx, draft)
    assert H.count(ctx.db, "SELECT count(*) FROM portraits") == 0


def test_f24_a_wrong_sized_version_or_mask_is_a_mistake(tmp_path):
    from portraits.pipeline.portrait import publish_portrait

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID)
    draft = H.make_draft(TID, cid)
    images = dict(draft.images, **{"white-500": draft.images["white-1000"]})
    with pytest.raises(ValueError):
        publish_portrait(ctx, dataclasses.replace(draft, images=images))
    with pytest.raises(ValueError):
        publish_portrait(ctx, dataclasses.replace(draft, mask=draft.mask[1:]))
    assert H.count(ctx.db, "SELECT count(*) FROM portraits") == 0


def test_f24_a_float_copy_and_mask_are_scaled_not_cast(tmp_path):
    """The local chain's copy (EnhancedCopy.rgb) and the matte are float32 0..1."""
    import io

    import numpy as np
    from PIL import Image

    from portraits.pipeline.portrait import publish_portrait

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID)
    draft = H.make_draft(TID, cid)
    copy8 = draft.enhanced
    draft = dataclasses.replace(draft, enhanced=copy8.astype(np.float32) / 255,
                                mask=draft.mask.astype(np.float32))
    pid = publish_portrait(ctx, draft).portrait_id
    base = f"portraits/{TID}/{pid}/"
    got = np.asarray(Image.open(io.BytesIO(ctx.store.get(base + "enhanced.png"))).convert("RGB"))
    np.testing.assert_array_equal(got, copy8)
    mask = np.asarray(Image.open(io.BytesIO(ctx.store.get(base + "mask.png"))))
    np.testing.assert_array_equal(mask, np.round(np.clip(draft.mask, 0, 1) * 255))


def test_f24_a_uint8_mask_is_kept_as_it_is(tmp_path):
    import io

    import numpy as np
    from PIL import Image

    from portraits.pipeline.portrait import publish_portrait

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID)
    draft = H.make_draft(TID, cid)
    mask8 = np.round(np.clip(draft.mask, 0, 1) * 255).astype(np.uint8)
    pid = publish_portrait(ctx, dataclasses.replace(draft, mask=mask8)).portrait_id
    mask = np.asarray(Image.open(io.BytesIO(ctx.store.get(f"portraits/{TID}/{pid}/mask.png"))))
    np.testing.assert_array_equal(mask, mask8)


def test_f24_long_check_notes_are_cut_to_the_contracts_limit(tmp_path):
    from portraits.pipeline.portrait import publish_portrait

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID)
    result = publish_portrait(ctx, H.make_draft(TID, cid, check_notes="x" * 2500))
    assert result.record["portrait"]["check"]["notes"] == "x" * 2000
