"""F-56 acceptance: the two ONNX adapters, `Upscaler` (Real-ESRGAN) and `Matter` (BiRefNet), with
tiny stand-in models built in the tests with the `onnx` dev package (no real weights are
downloaded or committed; the real models' names come from settings).

Covers these checks:
- a tiny Real-ESRGAN stand-in (1 x 3 x H x W in, x 4 by nearest neighbour out): a 700 x 500 input
  tiled at 256 px with 16 px overlap equals the untiled result exactly, at 2,800 x 2,000, with
  the colour channels in RGB order;
- a tiny BiRefNet stand-in (1 x 3 x S x S in, 1 x 1 x S x S out): the mask comes back at the
  image's own size, in 0..1, with the input normalised as settings say and the sigmoid applied
  only when settings say the output is logits;
- an onnxruntime provider that isn't available falls back to `CPUExecutionProvider`, with a
  warning naming it;
- the model files, the scale factor and the matting input size come only from settings: a
  stand-in upscaler graph with scale 2, named in settings with scale 2, gives a copy twice the
  input's size;
- a missing model file raises `ModelMissingError` naming the path; a file whose SHA-256 differs
  from the settings' is refused.

Ruling 2026-12-10 (Neon B3B): a model file with no SHA-256 in settings loads only with
`restore.allow_unchecked_models` on (stand-ins in tests); every settings object here turns it on
(`_settings`), so "none at all" below means none with the allowance.

Shapes fixed here (the card names the classes; where it's silent, the plainest form):

`src/portraits/restore/upscale.py`
- `Upscaler(model_path, settings)`: `model_path` a `str` or `Path` (the caller passes
  `settings.value("restore.upscaler.file")`); `settings` is F-51's `load_settings()` result. It
  reads `restore.upscaler.scale`, `.tile_px`, `.tile_overlap_px`, `.sha256` and
  `restore.providers`. The file is checked when the object is made: missing ->
  `ModelMissingError`; `restore.upscaler.sha256` set and different from the file's ->
  `ModelChecksumError`; each message names the path.
- `Upscaler.upscale(rgb) -> ndarray`: `rgb` H x W x 3 float32 RGB in 0..1; returns
  (H * scale) x (W * scale) x 3 float32 in 0..1. The model gets 1 x 3 x h x w float32 tiles (NCHW,
  channel 0 = red), by the input name the model declares, and its first output is read. Each tile
  fed is at most `tile_px + 2 * tile_overlap_px` on each side (either tiling convention passes),
  through `onnxruntime.InferenceSession.run`.
- `Upscaler.providers`: the providers the session actually uses (`get_providers()`).

`src/portraits/restore/matte.py`
- `Matter(model_path, settings)`: as `Upscaler`, reading `restore.matte.matte_input_px`, `.mean`,
  `.std`, `.output_is_logits`, `.sha256` and `restore.providers`; same two errors.
- `Matter.matte(rgb) -> ndarray`: `rgb` H x W x 3 float32 RGB in 0..1; the picture is resized to
  `matte_input_px` square, normalised per channel as `(rgb - mean) / std` (RGB order), fed as
  1 x 3 x S x S; the first output's 1 x 1 x S x S map is passed through a sigmoid only when
  `output_is_logits` is true, otherwise used as it is (clipped to 0..1; no min-max stretch), and
  resized back to H x W. Returns H x W float32 in 0..1.
- `Matter.providers`: as `Upscaler.providers`.

`src/portraits/restore/chain.py`
- `ModelMissingError` and `ModelChecksumError` are importable from `portraits.restore.chain`, and
  are the classes `Upscaler` and `Matter` raise (they may be defined in `upscale.py` and imported).

The provider fallback warns through `logging` (a WARNING record) or `warnings.warn`; either
passes, as long as the text names the missing provider.
"""

from __future__ import annotations

import importlib.util
import logging
import warnings
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f56" / "f56_helpers.py"


def load_helpers():
    spec = importlib.util.spec_from_file_location("f56_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = load_helpers()

# Ruling 2026-12-10 (Neon B3B): a model with no SHA-256 in settings is refused at load unless
# `restore.allow_unchecked_models` is on; these tests build stand-ins, so they turn it on.
STANDINS_ALLOWED = {"restore.allow_unchecked_models": True}


def _settings(monkeypatch, tmp_path, overrides: dict | None = None):
    """F-56's helper settings, with the stand-in allowance on (ruling 2026-12-10)."""
    return H.settings(monkeypatch, tmp_path, {**STANDINS_ALLOWED, **(overrides or {})})


MATTE_PX = 64  # not the committed 1,024, so the setting is what's read
MEAN = [0.1, 0.2, 0.3]
STD = [0.5, 0.25, 0.2]
LEFT_RGB = (0.6, 0.5, 0.4)  # normalised: (1.0, 1.2, 0.5) -> weighted sum 0.96
RIGHT_RGB = (0.2, 0.3, 0.35)  # normalised: (0.2, 0.4, 0.25) -> weighted sum 0.27
MISSING_PROVIDER = "MIGraphXExecutionProvider"


def _upscaler(path, settings):
    from portraits.restore.upscale import Upscaler

    return Upscaler(path, settings)


def _matter(path, settings):
    from portraits.restore.matte import Matter

    return Matter(path, settings)


def _rgb(h, w, seed=56):
    return np.random.default_rng(seed).random((h, w, 3), dtype=np.float32)


def _spy_on_runs(monkeypatch) -> list[tuple[int, ...]]:
    """Record the shape of every array fed to onnxruntime; results pass through unchanged."""
    import onnxruntime as ort

    real = ort.InferenceSession.run
    shapes: list[tuple[int, ...]] = []

    def run(self, output_names, input_feed, *args, **kwargs):
        for value in input_feed.values():
            shapes.append(tuple(np.asarray(value).shape))
        return real(self, output_names, input_feed, *args, **kwargs)

    monkeypatch.setattr(ort.InferenceSession, "run", run)
    return shapes


def _two_halves(h=90, w=150) -> np.ndarray:
    img = np.empty((h, w, 3), np.float32)
    img[:, : w // 2] = LEFT_RGB
    img[:, w // 2 :] = RIGHT_RGB
    return img


def _sigmoid(x):
    return 1 / (1 + np.exp(-x))


# --- the upscaler: tiling, RGB order --------------------------------------------------------


def test_f56_tiled_700_by_500_equals_the_untiled_result_exactly_at_2800_by_2000_in_rgb_order(
    monkeypatch, tmp_path
):
    model = H.make_upscaler_onnx(tmp_path / "upscaler-standin.onnx", scale=4)
    rgb = _rgb(500, 700)  # 700 wide, 500 high
    before = rgb.copy()
    expected = H.expected_upscale(rgb, 4)

    tiled_settings = _settings(
        monkeypatch,
        tmp_path,
        {
            "restore.upscaler.file": str(model),
            "restore.upscaler.scale": 4,
            "restore.upscaler.tile_px": 256,
            "restore.upscaler.tile_overlap_px": 16,
        },
    )
    untiled_settings = _settings(
        monkeypatch,
        tmp_path,
        {
            "restore.upscaler.file": str(model),
            "restore.upscaler.scale": 4,
            "restore.upscaler.tile_px": 1024,
            "restore.upscaler.tile_overlap_px": 16,
        },
    )
    shapes = _spy_on_runs(monkeypatch)

    tiled = np.asarray(_upscaler(str(model), tiled_settings).upscale(rgb))
    tile_shapes = list(shapes)
    untiled = np.asarray(_upscaler(str(model), untiled_settings).upscale(rgb))

    np.testing.assert_array_equal(rgb, before)
    assert tiled.shape == (2000, 2800, 3) and untiled.shape == (2000, 2800, 3)
    assert tiled.dtype == np.float32 and untiled.dtype == np.float32
    np.testing.assert_array_equal(tiled, untiled)
    # RGB order: each channel got its own gain (0.5, 1.0, 0.25), red first
    np.testing.assert_allclose(tiled, expected, rtol=0, atol=1e-6)
    # it really was tiled: at least 3 x 2 tiles, none larger than a tile and its overlaps
    assert len(tile_shapes) >= 6, tile_shapes
    for s in tile_shapes:
        assert len(s) == 4 and s[0] == 1 and s[1] == 3, s
        assert s[2] <= 256 + 2 * 16 and s[3] <= 256 + 2 * 16, s


# --- the matter: size, range, normalisation, sigmoid only for logits ------------------------


@pytest.mark.parametrize("logits", [True, False])
def test_f56_matte_comes_back_at_the_image_size_in_0_1_normalised_with_sigmoid_only_for_logits(
    logits, monkeypatch, tmp_path
):
    model = H.make_matter_onnx(tmp_path / "matter-standin.onnx", MATTE_PX)
    settings = _settings(
        monkeypatch,
        tmp_path,
        {
            "restore.matte.file": str(model),
            "restore.matte.matte_input_px": MATTE_PX,
            "restore.matte.mean": MEAN,
            "restore.matte.std": STD,
            "restore.matte.output_is_logits": logits,
        },
    )
    img = _two_halves()
    before = img.copy()

    mask = np.asarray(_matter(str(model), settings).matte(img))

    np.testing.assert_array_equal(img, before)
    assert mask.shape == (90, 150)
    assert mask.dtype == np.float32
    assert mask.min() >= 0 and mask.max() <= 1

    def raw(rgb):
        z = (np.asarray(rgb) - np.asarray(MEAN)) / np.asarray(STD)
        return float(np.dot(z, H.MATTE_WEIGHTS))

    want_left, want_right = raw(LEFT_RGB), raw(RIGHT_RGB)  # 0.96 and 0.27
    if logits:
        want_left, want_right = _sigmoid(want_left), _sigmoid(want_right)
    # away from the halves' border, where resizing blends them
    np.testing.assert_allclose(mask[10:80, 5:60], want_left, atol=0.01)
    np.testing.assert_allclose(mask[10:80, 90:145], want_right, atol=0.01)


# --- provider fallback ----------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["upscaler", "matter"])
def test_f56_a_provider_that_isnt_available_falls_back_to_cpu_with_a_warning_naming_it(
    kind, monkeypatch, tmp_path, caplog
):
    import onnxruntime as ort

    if MISSING_PROVIDER in ort.get_available_providers():
        pytest.skip(f"{MISSING_PROVIDER} is available here")
    if kind == "upscaler":
        model = H.make_upscaler_onnx(tmp_path / "upscaler-standin.onnx", scale=4)
        key, make = "restore.upscaler.file", _upscaler
    else:
        model = H.make_matter_onnx(tmp_path / "matter-standin.onnx", MATTE_PX)
        key, make = "restore.matte.file", _matter
    settings = _settings(
        monkeypatch,
        tmp_path,
        {
            key: str(model),
            "restore.matte.matte_input_px": MATTE_PX,
            "restore.providers": [MISSING_PROVIDER],
        },
    )

    caplog.set_level(logging.WARNING)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        adapter = make(str(model), settings)
        img = _rgb(40, 30)
        out = adapter.upscale(img) if kind == "upscaler" else adapter.matte(img)

    providers = list(adapter.providers)
    assert "CPUExecutionProvider" in providers
    assert MISSING_PROVIDER not in providers
    texts = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    texts += [str(w.message) for w in caught]
    assert any(MISSING_PROVIDER in t for t in texts), texts
    # and it still works on the CPU
    if kind == "upscaler":
        np.testing.assert_allclose(out, H.expected_upscale(img, 4), atol=1e-6)
    else:
        assert np.asarray(out).shape == (40, 30)


# --- names and numbers only from settings ---------------------------------------------------


def test_f56_a_scale_2_graph_named_in_settings_with_scale_2_gives_a_copy_twice_the_input(
    monkeypatch, tmp_path
):
    from portraits.restore.chain import run_chain
    from portraits.restore.matte import StubMatter

    model = H.make_upscaler_onnx(tmp_path / "x2-standin.onnx", scale=2, gains=(1.0, 1.0, 1.0))
    settings = _settings(
        monkeypatch,
        tmp_path,
        {
            "restore.upscaler.file": str(model),
            "restore.upscaler.scale": 2,
        },
    )
    upscaler = _upscaler(settings.value("restore.upscaler.file"), settings)

    rgb = _rgb(123, 77)
    out = np.asarray(upscaler.upscale(rgb))
    assert out.shape == (246, 154, 3)
    np.testing.assert_allclose(out, H.expected_upscale(rgb, 2, (1.0, 1.0, 1.0)), atol=1e-6)

    name = "ernest-holmes"
    original = H.original_rgb(name)
    h, w = original.shape[:2]
    result = run_chain(
        original, H.face(name), settings, upscaler=upscaler, matter=StubMatter(H.cutout(name))
    )
    assert result.enhanced is not None
    assert H.copy_image(result.enhanced).shape[:2] == (2 * h, 2 * w)


# --- missing and wrong model files ----------------------------------------------------------


@pytest.mark.parametrize("kind", ["upscaler", "matter"])
def test_f56_a_missing_model_file_raises_modelmissingerror_naming_the_path(
    kind, monkeypatch, tmp_path
):
    from portraits.restore.chain import ModelMissingError

    missing = tmp_path / "models" / f"no-such-{kind}.onnx"
    key = "restore.upscaler.file" if kind == "upscaler" else "restore.matte.file"
    settings = _settings(monkeypatch, tmp_path, {key: str(missing)})
    make = _upscaler if kind == "upscaler" else _matter

    with pytest.raises(ModelMissingError) as err:
        make(str(missing), settings)

    assert str(missing) in str(err.value)
    assert not missing.exists()  # nothing made in its place
    assert not missing.parent.exists()


@pytest.mark.parametrize("kind", ["upscaler", "matter"])
def test_f56_a_model_file_whose_sha256_differs_from_the_settings_is_refused(
    kind, monkeypatch, tmp_path
):
    from portraits.restore.chain import ModelChecksumError

    if kind == "upscaler":
        model = H.make_upscaler_onnx(tmp_path / "upscaler-standin.onnx", scale=4)
        prefix, make = "restore.upscaler", _upscaler
    else:
        model = H.make_matter_onnx(tmp_path / "matter-standin.onnx", MATTE_PX)
        prefix, make = "restore.matte", _matter
    real = H.sha256_of(model)
    wrong = ("0" if real[0] != "0" else "1") * 64
    common = {f"{prefix}.file": str(model), "restore.matte.matte_input_px": MATTE_PX}
    bytes_before = model.read_bytes()

    bad = _settings(monkeypatch, tmp_path, {**common, f"{prefix}.sha256": wrong})
    with pytest.raises(ModelChecksumError) as err:
        make(str(model), bad)
    assert str(model) in str(err.value)
    assert model.read_bytes() == bytes_before  # the file is left as it was

    # the right SHA-256 is accepted, and so is none at all
    good = _settings(monkeypatch, tmp_path, {**common, f"{prefix}.sha256": real})
    make(str(model), good)
    make(str(model), _settings(monkeypatch, tmp_path, common))
