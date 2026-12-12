"""B3b regression tests for Neon 3.3 (PIP-25, RUN-12, RUN-15): the two ONNX adapters refuse a
real model with no SHA-256 in settings, cap onnxruntime's CPU threads from settings, and read
BiRefNet's final matte (the last output), squeezed from 1 x 1 x H x W.

Shapes fixed here (the triage's accepted fix: "load refuses a model with no checksum unless it's a
stand-in; thread cap setting; take the last output and squeeze"; where it's silent, the plainest):

Settings (`portraits.config`, F-51's `load_settings`):
- `restore.allow_unchecked_models`: bool, committed default `False`. Only code (tests building
  stand-in models) turns it on, through `load_settings(overrides=...)`; the workstation's local
  settings file may NOT set it (`ConfigError`, as for any key outside the local file's list).
- `restore.cpu_threads`: int, at least 1 (0 or less -> `ConfigError` at load). The committed
  default is an int of 1 or more (Neon suggests 4).

`Upscaler(model_path, settings)` and `Matter(model_path, settings)` (F-56's shapes):
- the file is checked first: missing -> `ModelMissingError` naming the path, whatever the
  checksum settings (F-56's order is kept);
- `restore.<upscaler|matte>.sha256` unset (None or empty) and `restore.allow_unchecked_models`
  false -> `ModelChecksumError` (from `portraits.restore.chain`), whose message names the path and
  the setting (`restore.upscaler.sha256` or `restore.matte.sha256`); no onnxruntime session is
  made;
- the allowance covers only a missing checksum: a SHA-256 that differs is still refused;
- every onnxruntime session they make has `intra_op_num_threads == restore.cpu_threads` and
  `1 <= inter_op_num_threads <= restore.cpu_threads` (read back with
  `session.get_session_options()`).

`Matter.matte(rgb)`:
- reads the model's LAST output (multi-output BiRefNet exports put side outputs first);
- a (1, 1, H, W) output is squeezed to (H, W) and resized from its own H x W to the picture's size,
  so an output smaller than `matte_input_px` works;
- an output that isn't one channel (say (1, 2, S, S)) raises `ValueError` naming its shape (as
  numpy prints it, e.g. "(1, 2, 64, 64)").

The tests that check outputs and threads give the stand-in's real SHA-256, so they don't depend on
the allowance.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "b3b" / "b3b_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("b3b_helpers_models", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _load_helpers()
H = B.f56()

MATTE_PX = 64
MEAN = [0.1, 0.2, 0.3]
STD = [0.5, 0.25, 0.2]
LEFT_RGB = (0.6, 0.5, 0.4)  # normalised and weighted: 0.96
RIGHT_RGB = (0.2, 0.3, 0.35)  # normalised and weighted: 0.27


def _make(kind, path, settings):
    if kind == "upscaler":
        from portraits.restore.upscale import Upscaler

        return Upscaler(path, settings)
    from portraits.restore.matte import Matter

    return Matter(path, settings)


def _standin(kind, tmp_path) -> tuple[Path, str]:
    if kind == "upscaler":
        return H.make_upscaler_onnx(tmp_path / "upscaler-standin.onnx", scale=4), "restore.upscaler"
    return H.make_matter_onnx(tmp_path / "matter-standin.onnx", MATTE_PX), "restore.matte"


def _two_halves(h=90, w=150) -> np.ndarray:
    img = np.empty((h, w, 3), np.float32)
    img[:, : w // 2] = LEFT_RGB
    img[:, w // 2 :] = RIGHT_RGB
    return img


def _raw(rgb) -> float:
    z = (np.asarray(rgb) - np.asarray(MEAN)) / np.asarray(STD)
    return float(np.dot(z, H.MATTE_WEIGHTS))


def _sigmoid(x):
    return 1 / (1 + np.exp(-x))


def _matte_settings(monkeypatch, tmp_path, model: Path, **extra):
    return H.settings(
        monkeypatch,
        tmp_path,
        {
            "restore.matte.file": str(model),
            "restore.matte.sha256": H.sha256_of(model),
            "restore.matte.matte_input_px": MATTE_PX,
            "restore.matte.mean": MEAN,
            "restore.matte.std": STD,
            "restore.matte.output_is_logits": True,
            **extra,
        },
    )


# --- Neon 3.3 part 1: no checksum, no load -------------------------------------------------


@pytest.mark.parametrize("kind", ["upscaler", "matter"])
def test_b3b_a_real_model_with_no_sha256_is_refused_at_load(kind, monkeypatch, tmp_path):
    """Neon 3.3 (1): a model file with no SHA-256 in settings is refused when the adapter is made,
    naming the path and the setting, and no onnxruntime session is opened."""
    from portraits.restore.chain import ModelChecksumError

    model, prefix = _standin(kind, tmp_path)
    settings = H.settings(
        monkeypatch,
        tmp_path,
        {f"{prefix}.file": str(model), "restore.matte.matte_input_px": MATTE_PX},
    )
    assert not settings.value(f"{prefix}.sha256")
    assert settings.value("restore.allow_unchecked_models") is False
    sessions = B.spy_on_sessions(monkeypatch)
    before = model.read_bytes()

    with pytest.raises(ModelChecksumError) as err:
        _make(kind, str(model), settings)

    assert str(model) in str(err.value)
    assert f"{prefix}.sha256" in str(err.value)
    assert sessions == []  # nothing loaded
    assert model.read_bytes() == before


@pytest.mark.parametrize("kind", ["upscaler", "matter"])
def test_b3b_the_stand_in_allowance_lets_an_unchecked_model_load_but_never_a_wrong_checksum(
    kind, monkeypatch, tmp_path
):
    """Neon 3.3 (1): `restore.allow_unchecked_models` (for test stand-ins) lets a model with no
    SHA-256 load; a SHA-256 that differs is refused even with it; the right one loads without it."""
    from portraits.restore.chain import ModelChecksumError

    model, prefix = _standin(kind, tmp_path)
    common = {f"{prefix}.file": str(model), "restore.matte.matte_input_px": MATTE_PX}
    real = H.sha256_of(model)
    wrong = ("0" if real[0] != "0" else "1") * 64

    allowed = H.settings(monkeypatch, tmp_path, {**common, "restore.allow_unchecked_models": True})
    adapter = _make(kind, str(model), allowed)
    img = np.random.default_rng(3).random((20, 30, 3), dtype=np.float32)
    out = adapter.upscale(img) if kind == "upscaler" else adapter.matte(img)
    assert np.asarray(out).shape[:2] == ((80, 120) if kind == "upscaler" else (20, 30))

    wrong_but_allowed = H.settings(
        monkeypatch,
        tmp_path,
        {**common, f"{prefix}.sha256": wrong, "restore.allow_unchecked_models": True},
    )
    with pytest.raises(ModelChecksumError):
        _make(kind, str(model), wrong_but_allowed)

    checked = H.settings(monkeypatch, tmp_path, {**common, f"{prefix}.sha256": real})
    assert checked.value("restore.allow_unchecked_models") is False
    _make(kind, str(model), checked)


@pytest.mark.parametrize("kind", ["upscaler", "matter"])
def test_b3b_a_missing_model_file_with_no_sha256_is_still_modelmissingerror(
    kind, monkeypatch, tmp_path
):
    """Neon 3.3 (1): the file is checked before the checksum setting, so a missing file with no
    SHA-256 is reported as missing (F-56's error), naming the path."""
    from portraits.restore.chain import ModelMissingError

    missing = tmp_path / "models" / f"no-such-{kind}.onnx"
    prefix = "restore.upscaler" if kind == "upscaler" else "restore.matte"
    settings = H.settings(monkeypatch, tmp_path, {f"{prefix}.file": str(missing)})
    assert settings.value("restore.allow_unchecked_models") is False

    with pytest.raises(ModelMissingError) as err:
        _make(kind, str(missing), settings)
    assert str(missing) in str(err.value)
    assert not missing.parent.exists()


def test_b3b_the_allowance_is_off_by_default_and_the_local_settings_file_may_not_set_it(
    monkeypatch, tmp_path
):
    """Neon 3.3 (1): the allowance is only for stand-ins in code: off by default, and the
    workstation's local settings file can't switch it on (while it may still set a SHA-256)."""
    from portraits.config import ConfigError, load_settings

    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(tmp_path / "no-env-file"))
    monkeypatch.delenv("LIBRARY_API_URL", raising=False)
    sha = "ab" * 32

    fine = tmp_path / "local-fine.toml"
    fine.write_text(f'[restore.upscaler]\nsha256 = "{sha}"\n', encoding="utf-8")
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(fine))
    s = load_settings(local_file=fine)
    assert s.value("restore.upscaler.sha256") == sha
    assert s.value("restore.allow_unchecked_models") is False

    sneaky = tmp_path / "local-sneaky.toml"
    sneaky.write_text("[restore]\nallow_unchecked_models = true\n", encoding="utf-8")
    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(sneaky))
    with pytest.raises(ConfigError) as err:
        load_settings(local_file=sneaky)
    assert "allow_unchecked_models" in str(err.value)


# --- Neon 3.3 part 2: CPU threads capped from settings -------------------------------------


@pytest.mark.parametrize("kind", ["upscaler", "matter"])
def test_b3b_onnxruntime_sessions_use_the_cpu_thread_cap_from_settings(kind, monkeypatch, tmp_path):
    """Neon 3.3 (2): each session's intra-op threads are `restore.cpu_threads`, and its inter-op
    threads at most that, instead of every core on the workstation."""
    model, prefix = _standin(kind, tmp_path)
    common = {
        f"{prefix}.file": str(model),
        f"{prefix}.sha256": H.sha256_of(model),
        "restore.matte.matte_input_px": MATTE_PX,
    }

    for cap in (2, 3):
        settings = H.settings(monkeypatch, tmp_path, {**common, "restore.cpu_threads": cap})
        sessions = B.spy_on_sessions(monkeypatch)
        _make(kind, str(model), settings)
        assert len(sessions) == 1, sessions
        opts = sessions[0].get_session_options()
        assert opts.intra_op_num_threads == cap
        assert 1 <= opts.inter_op_num_threads <= cap

    # and the committed default is used when nothing overrides it
    settings = H.settings(monkeypatch, tmp_path, common)
    default = settings.value("restore.cpu_threads")
    assert isinstance(default, int) and not isinstance(default, bool) and default >= 1
    sessions = B.spy_on_sessions(monkeypatch)
    _make(kind, str(model), settings)
    assert sessions[0].get_session_options().intra_op_num_threads == default


@pytest.mark.parametrize("bad", [0, -2])
def test_b3b_a_cpu_thread_cap_below_one_is_refused_by_the_settings(bad, monkeypatch, tmp_path):
    """Neon 3.3 (2): `restore.cpu_threads` must be 1 or more."""
    from portraits.config import ConfigError

    with pytest.raises(ConfigError) as err:
        H.settings(monkeypatch, tmp_path, {"restore.cpu_threads": bad})
    assert "restore.cpu_threads" in str(err.value)
    assert "unknown setting" not in str(err.value)  # the setting exists; its value is refused


# --- Neon 3.3 part 3: BiRefNet's final output, squeezed --------------------------------------


def test_b3b_the_matter_reads_the_last_output_of_a_multi_output_export(monkeypatch, tmp_path):
    """Neon 3.3 (3): a BiRefNet export with a side output first and the final matte last gives
    the final matte, not the side output."""
    model = B.make_side_outputs_matter_onnx(tmp_path / "birefnet-two-outputs.onnx", MATTE_PX)
    settings = _matte_settings(monkeypatch, tmp_path, model)
    from portraits.restore.matte import Matter

    mask = np.asarray(Matter(str(model), settings).matte(_two_halves()))

    assert mask.shape == (90, 150) and mask.dtype == np.float32
    np.testing.assert_allclose(mask[10:80, 5:60], _sigmoid(_raw(LEFT_RGB)), atol=0.01)
    np.testing.assert_allclose(mask[10:80, 90:145], _sigmoid(_raw(RIGHT_RGB)), atol=0.01)


def test_b3b_a_matte_smaller_than_the_input_is_squeezed_and_resized_to_the_picture(
    monkeypatch, tmp_path
):
    """Neon 3.3 (3): a 1 x 1 x (S/2) x (S/2) output is squeezed and resized from its own size to
    the picture's, instead of failing in `.reshape(S, S)`."""
    model = B.make_half_size_matter_onnx(tmp_path / "birefnet-half.onnx", MATTE_PX)
    settings = _matte_settings(monkeypatch, tmp_path, model)
    from portraits.restore.matte import Matter

    mask = np.asarray(Matter(str(model), settings).matte(_two_halves()))

    assert mask.shape == (90, 150) and mask.dtype == np.float32
    assert mask.min() >= 0 and mask.max() <= 1
    np.testing.assert_allclose(mask[10:80, 5:60], _sigmoid(_raw(LEFT_RGB)), atol=0.01)
    np.testing.assert_allclose(mask[10:80, 90:145], _sigmoid(_raw(RIGHT_RGB)), atol=0.01)


def test_b3b_a_matte_output_that_isnt_one_channel_raises_a_clear_error(monkeypatch, tmp_path):
    """Neon 3.3 (3): a wrong export (1 x 2 x S x S) raises ValueError naming the output's shape,
    not numpy's reshape message."""
    model = B.make_two_channel_matter_onnx(tmp_path / "birefnet-wrong.onnx", MATTE_PX)
    settings = _matte_settings(monkeypatch, tmp_path, model)
    from portraits.restore.matte import Matter

    with pytest.raises(ValueError) as err:
        Matter(str(model), settings).matte(_two_halves())
    assert f"(1, 2, {MATTE_PX}, {MATTE_PX})" in str(err.value)
