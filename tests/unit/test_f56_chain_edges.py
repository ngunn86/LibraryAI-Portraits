"""F-56 builder's unit tests: clean_up leaves detail alone, odd tilings, a wrong-scale model, and
a copy whose alignment is refused."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import cv2
import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f56" / "f56_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f56_helpers_unit", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()


def test_f56_clean_up_leaves_a_line_among_other_detail_alone(monkeypatch, tmp_path):
    from portraits.restore.chain import clean_up

    # a plaid-like pattern: thin dark lines among other lines, the picture's own detail
    g = np.full((200, 200), 0.6, np.float32)
    for x in range(10, 200, 9):
        cv2.line(g, (x, 0), (x, 199), 0.3, 1)
    for y in range(5, 200, 11):
        cv2.line(g, (0, y), (199, y), 0.85, 2)
    out = clean_up(g, H.settings(monkeypatch, tmp_path))
    assert float(np.abs(out - g).mean()) <= 0.005


def test_f56_clean_up_ignores_a_thin_line_shorter_than_the_minimum(monkeypatch, tmp_path):
    from portraits.restore.chain import clean_up

    g = np.full((80, 80), 0.5, np.float32)
    cv2.line(g, (30, 40), (39, 40), 0.9, 1)  # 10 px, under the 15 px minimum
    out = clean_up(g, H.settings(monkeypatch, tmp_path))
    np.testing.assert_array_equal(out, g)


@pytest.mark.parametrize(("h", "w", "tile", "overlap"), [(97, 301, 64, 7), (130, 130, 128, 0)])
def test_f56_odd_tilings_equal_the_untiled_result(h, w, tile, overlap, monkeypatch, tmp_path):
    from portraits.restore.upscale import Upscaler

    model = H.make_upscaler_onnx(tmp_path / "up.onnx", scale=4)
    rgb = np.random.default_rng(5).random((h, w, 3), dtype=np.float32)
    s = H.settings(
        monkeypatch,
        tmp_path,
        {
            "restore.upscaler.file": str(model),
            "restore.upscaler.tile_px": tile,
            "restore.upscaler.tile_overlap_px": overlap,
            "restore.allow_unchecked_models": True,  # a stand-in with no SHA-256 (Neon 3.3)
        },
    )
    out = Upscaler(str(model), s).upscale(rgb)
    np.testing.assert_allclose(out, H.expected_upscale(rgb, 4), atol=1e-6)


def test_f56_a_model_whose_scale_differs_from_the_settings_is_refused_by_name(
    monkeypatch, tmp_path
):
    from portraits.restore.upscale import Upscaler

    model = H.make_upscaler_onnx(tmp_path / "x2.onnx", scale=2)
    s = H.settings(  # scale 4; a stand-in with no SHA-256 (Neon 3.3)
        monkeypatch,
        tmp_path,
        {"restore.upscaler.file": str(model), "restore.allow_unchecked_models": True},
    )
    with pytest.raises(ValueError, match="restore.upscaler.scale"):
        Upscaler(str(model), s).upscale(np.zeros((20, 30, 3), np.float32))


def test_f56_a_copy_with_no_figure_to_align_is_refused_and_matted_from_the_original(
    monkeypatch, tmp_path
):
    from portraits.restore.chain import run_chain
    from portraits.restore.upscale import StubUpscaler

    name = "charles-fillmore"
    cut = H.cutout(name)
    rgb = H.original_rgb(name)

    class EmptyOnCopy:
        """Matter that finds nothing on the 4x copy, and the cut-out on the original."""

        def __init__(self):
            self.calls = 0

        def matte(self, img):
            self.calls += 1
            h, w = img.shape[:2]
            if (h, w) != cut.shape:
                return np.zeros((h, w), np.float32)
            return cut.copy()

    matter = EmptyOnCopy()
    result = run_chain(
        rgb, H.face(name), H.settings(monkeypatch, tmp_path), upscaler=StubUpscaler(), matter=matter
    )
    assert result.used is False
    assert "figure" in result.reason
    assert result.enhanced is None and result.copy is not None  # kept for the record (Neon 3.4)
    assert result.drift_cells is None and "drift" not in result.steps
    assert matter.calls == 2
    assert H.iou(result.mask, cut) >= 0.99
    assert result.limits.ok is True
    assert set(result.seconds) == set(result.steps)
