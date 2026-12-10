"""F-16 acceptance (Phase 3's gate): the local chain's output goes through the recipe cleanly.

The card's last check: the local chain with the stand-in models, on each example, gives an
`EnhancedCopy` and a mask that `render_portrait` turns into four versions, each passing its
checker.

Shapes used (as F-56's and F-41's locked tests fix them):
- `portraits.restore.chain.run_chain(original_rgb, face, settings, *, upscaler, matter, clock=None)
  -> ChainResult` (`.enhanced`, `.used`, `.reason`, `.mask`, `.limits`);
- the stand-ins `portraits.restore.upscale.StubUpscaler()` (x4 by interpolation) and
  `portraits.restore.matte.StubMatter(mask)` (the example's fixture cut-out, resized);
- `portraits.imaging.recipe.PortraitInput(original=, face=, mask=, enhanced=)` and
  `render_portrait(inp, settings)`, whose `.images` hold the four versions and `.blended` says
  whether the copy was blended;
- the checkers: F-15's `portraits.imaging.checks.check_master(rgba, size=...)` and F-41's
  `portraits.imaging.versions.check_bw(rgba, master)`, each returning a list of problems.
The settings are the gate's (`tests/fixtures/f16/f16_helpers.py`'s `gate_settings`: the frozen
recipe 0.5.0, the committed settings otherwise); the faces are the given landmarks, with the
detector blocked; the clock is fake. Nothing is written; no network.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f16" / "f16_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f16_helpers_chain", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


h = _load_helpers()


@pytest.mark.parametrize("tid", h.EXAMPLES)
def test_f16_the_local_chain_with_stand_in_models_gives_versions_that_each_pass_their_checker(tid):
    from portraits.imaging.align import EnhancedCopy
    from portraits.imaging.checks import check_master
    from portraits.imaging.recipe import PortraitInput, render_portrait
    from portraits.imaging.versions import check_bw
    from portraits.restore.chain import run_chain
    from portraits.restore.matte import StubMatter
    from portraits.restore.upscale import StubUpscaler

    e = h.example(tid)
    settings = h.gate_settings()
    with h.no_detector():
        chain = run_chain(
            e["original"],
            e["face"],
            settings,
            upscaler=StubUpscaler(),
            matter=StubMatter(e["mask"]),
            clock=h.FakeClock(),
        )
        assert isinstance(chain.enhanced, EnhancedCopy), tid
        assert chain.used, (tid, chain.reason)
        mask = np.asarray(chain.mask)
        assert mask.shape == e["original"].shape[:2], (tid, mask.shape)
        assert float(mask.min()) >= 0 and float(mask.max()) <= 1

        result = render_portrait(
            PortraitInput(
                original=e["original"], face=e["face"], mask=chain.mask, enhanced=chain.enhanced
            ),
            settings,
        )
    assert h.DETECTOR_CALLS == []
    assert result.blended, (tid, result.blend_reason)

    im = result.images
    assert set(im) == set(h.VERSIONS)
    problems = {
        "white-1000": check_master(im["white-1000"], size=1000),
        "white-500": check_master(im["white-500"], size=500),
        "bw-1000": check_bw(im["bw-1000"], im["white-1000"]),
        "bw-500": check_bw(im["bw-500"], im["white-500"]),
    }
    assert all(not p for p in problems.values()), (tid, problems)

    # and it is still the recipe's screen
    across = h.dots_across(h.dot_layer(im["white-1000"], "white-1000"))
    assert abs(across - h.DOTS_ACROSS) <= h.DOTS_TOLERANCE, (tid, across)
