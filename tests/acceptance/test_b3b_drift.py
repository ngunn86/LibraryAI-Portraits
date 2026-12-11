"""B3b regression tests for Neon 3.4 (PIP-13, PIP-25): a drift that isn't a finite number refuses
the copy, in the local chain and in the recipe; an inset face box with nothing left in the frame
gives an infinite drift instead of a crash; and `ChainResult.enhanced` is `None` whenever the copy
isn't used.

Shapes fixed here (the triage's accepted fix: "`not isfinite or >`; empty box -> infinite drift;
`enhanced` cleared when not used"; where it's silent, the plainest):

- `portraits.imaging.align.local_drift(grey, aligned_grey, alignment, face_box, cell_px,
  settings)` (F-30's signature): when the face box, shrunk by `drift_box_inset` and clamped to the
  frame, is empty (`x1 <= x0` or `y1 <= y0`), it returns `float("inf")` and raises nothing.
- `portraits.restore.chain.run_chain` and `portraits.imaging.recipe.render_portrait` call
  `local_drift` by the names they import (`portraits.restore.chain.local_drift`,
  `portraits.imaging.recipe.local_drift`; the tests replace them there, as F-41's unit test does);
  a drift of NaN or infinity refuses the copy as a drift above `enhance_max_drift_cells` does: the
  reason names "drift", the chain's mask is matted from the descreened original, and the recipe
  doesn't blend (`blended` False, `blend_reason` naming "drift", the picture as without a copy).
- `ChainResult.enhanced`: the `EnhancedCopy` only when `used` is true; `None` whenever the copy is
  refused (alignment or drift).
- `ChainResult.copy` (new, added here so PIP-13's record survives: "the copy is kept even when not
  used, with the alignment and drift scores"): the `EnhancedCopy` that was made (the upscaled copy
  and its alignment), whether used or not; when used, the same picture as `enhanced`. Phase 4's
  `restore/route.py` reads the copy for `enhanced.png` from here once the phases are merged
  forward.
"""

from __future__ import annotations

import dataclasses
import importlib.util
import math
from pathlib import Path

import cv2
import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "b3b" / "b3b_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("b3b_helpers_drift", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _load_helpers()
H = B.f56()
NAME = "ernest-holmes"


def _run(monkeypatch, tmp_path, *, drift=None, refuse_alignment=False):
    from portraits.restore import chain
    from portraits.restore.matte import StubMatter
    from portraits.restore.upscale import StubUpscaler

    if drift is not None:
        monkeypatch.setattr(chain, "local_drift", lambda *a, **k: drift)
    if refuse_alignment:
        real = chain.align_enhanced

        def refused(*a, **k):
            got = real(*a, **k)
            return dataclasses.replace(got, refused=True, reason="test: alignment refused")

        monkeypatch.setattr(chain, "align_enhanced", refused)
    rgb = H.original_rgb(NAME)
    matter = H.SpyMatter(StubMatter(H.cutout(NAME)))
    result = chain.run_chain(
        rgb, H.face(NAME), H.settings(monkeypatch, tmp_path), upscaler=StubUpscaler(), matter=matter
    )
    return rgb, matter, result


# --- Neon 3.4 part 1: a drift that isn't finite refuses the copy ------------------------------


@pytest.mark.parametrize("bad", [float("nan"), float("inf")], ids=["nan", "inf"])
def test_b3b_a_nan_or_infinite_drift_refuses_the_copy_in_the_chain(bad, monkeypatch, tmp_path):
    """Neon 3.4 (1): `NaN > 0.7` is False, so a NaN drift passed the chain's gate; a drift that
    isn't finite must refuse the copy, with the mask matted from the descreened original."""
    rgb, matter, result = _run(monkeypatch, tmp_path, drift=bad)
    h, w = rgb.shape[:2]

    assert result.used is False
    assert isinstance(result.reason, str) and "drift" in result.reason.lower(), result.reason
    assert result.enhanced is None
    # the cut-out comes from a second matte, of the descreened original at its own size
    assert len(matter.inputs) == 2, [i.shape for i in matter.inputs]
    assert np.asarray(matter.inputs[-1]).shape == (h, w, 3)
    mask = np.asarray(result.mask)
    assert mask.shape == (h, w) and np.isfinite(mask).all()


@pytest.mark.parametrize("bad", [float("nan"), float("inf")], ids=["nan", "inf"])
def test_b3b_a_nan_or_infinite_drift_refuses_the_copy_in_the_recipe(bad, monkeypatch):
    """Neon 3.4 (1): the recipe repeats the drift check (`_copy_to_blend`); a NaN or infinite
    drift there must not blend the copy either."""
    from portraits.config import SETTINGS
    from portraits.imaging import recipe as recipe_module
    from portraits.imaging.align import EnhancedCopy, align_enhanced
    from portraits.imaging.descreen import descreen
    from portraits.imaging.recipe import PortraitInput, render_portrait

    F = B.f41()
    tid = "charles-fillmore"
    s = F.settings()
    c = F.copies().example_copies(tid, s)
    grey, _ = descreen(c["grey"].copy(), c["cell_px"], s)
    copy = EnhancedCopy(rgb=c["keyed"], alignment=align_enhanced(grey, c["keyed"], s))
    assert not copy.alignment.refused
    e = F.example(tid)

    def inp(**extra):
        return PortraitInput(original=e["original"], face=e["face"], mask=e["mask"], **extra)

    monkeypatch.setattr(recipe_module, "local_drift", lambda *a, **k: bad)
    result = render_portrait(inp(enhanced=copy), SETTINGS)

    assert result.blended is False
    assert result.blend_reason is not None and "drift" in result.blend_reason
    plain = render_portrait(inp(), SETTINGS)
    np.testing.assert_array_equal(result.images["white-1000"], plain.images["white-1000"])


# --- Neon 3.4 part 2: an empty inset box gives infinite drift, no crash ----------------------


def _drift_case():
    from portraits.imaging.align import Alignment

    rng = np.random.default_rng(34)
    grey = cv2.GaussianBlur(rng.random((100, 100), dtype=np.float32), (0, 0), 2.0)
    copy = cv2.resize(grey, (400, 400), interpolation=cv2.INTER_CUBIC)
    m = np.array([[4.0, 0, 1.5], [0, 4.0, 1.5], [0, 0, 1]], np.float64)
    alignment = Alignment(
        matrix=m, correlation=1.0, refused=False, reason=None, grey_shape=(100, 100)
    )
    return grey, copy, alignment


@pytest.mark.parametrize(
    "box",
    [[150.0, 150.0, 200.0, 200.0], [-80.0, 20.0, -30.0, 60.0], [50.0, 50.0, 50.4, 50.4]],
    ids=["past-the-far-edge", "before-the-near-edge", "too-small"],
)
def test_b3b_an_empty_inset_face_box_gives_infinite_drift_without_a_crash(box):
    """Neon 3.4 (2): a face box out of frame, or too small to survive the inset, leaves an empty
    slice; `local_drift` returns infinity (refusing the copy) instead of raising."""
    from portraits.config import SETTINGS
    from portraits.imaging.align import local_drift

    grey, copy, alignment = _drift_case()
    drift = local_drift(grey, copy, alignment, box, 2.0, SETTINGS.recipe)
    assert math.isinf(drift) and drift > 0


def test_b3b_a_face_box_inside_the_frame_still_gives_a_finite_drift():
    """Neon 3.4 (2): the guard is only for empty boxes; a normal box is measured as before."""
    from portraits.config import SETTINGS
    from portraits.imaging.align import local_drift

    grey, copy, alignment = _drift_case()
    drift = local_drift(grey, copy, alignment, [20.0, 20.0, 80.0, 80.0], 2.0, SETTINGS.recipe)
    assert math.isfinite(drift) and drift >= 0


# --- Neon 3.4 part 3: `enhanced` only when used; the copy kept for the record ---------------


def test_b3b_a_drift_refusal_leaves_enhanced_none_and_keeps_the_copy_for_the_record(
    monkeypatch, tmp_path
):
    """Neon 3.4 (3): when alignment succeeds but drift refuses the copy, `ChainResult.enhanced`
    is None (no caller can mistake it for a usable copy); the copy itself is kept in
    `ChainResult.copy` (PIP-13: kept even when not used)."""
    from portraits.imaging.align import EnhancedCopy

    rgb, _, result = _run(monkeypatch, tmp_path, drift=5.0)
    h, w = rgb.shape[:2]

    assert result.used is False and "drift" in result.reason.lower()
    assert result.enhanced is None
    assert isinstance(result.copy, EnhancedCopy)
    assert np.asarray(result.copy.rgb).shape == (4 * h, 4 * w, 3)
    assert result.drift_cells == 5.0


def test_b3b_an_alignment_refusal_leaves_enhanced_none_and_keeps_the_copy(monkeypatch, tmp_path):
    """Neon 3.4 (3): the same when the alignment itself is refused."""
    from portraits.imaging.align import EnhancedCopy

    rgb, _, result = _run(monkeypatch, tmp_path, refuse_alignment=True)
    h, w = rgb.shape[:2]

    assert result.used is False
    assert result.enhanced is None
    assert isinstance(result.copy, EnhancedCopy)
    assert result.copy.alignment.refused is True
    assert np.asarray(result.copy.rgb).shape == (4 * h, 4 * w, 3)


def test_b3b_a_used_copy_is_both_enhanced_and_the_kept_copy(monkeypatch, tmp_path):
    """Neon 3.4 (3): when the copy is used, `enhanced` holds it and `copy` is the same picture."""
    rgb, _, result = _run(monkeypatch, tmp_path)

    assert result.used is True, result.reason
    assert result.enhanced is not None and result.copy is not None
    np.testing.assert_array_equal(np.asarray(result.copy.rgb), np.asarray(result.enhanced.rgb))
    assert result.copy.alignment.refused is False
