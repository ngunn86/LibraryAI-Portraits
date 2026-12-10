"""F-39 acceptance: the prototype's exact library calls, moved into `portraits.imaging.ops`, and
`grey`.

Covers the checks: each operation matches its reference in `prototype/parity/` (both crops,
Fillmore and Holmes); `find_transform_ecc`, `component_areas`, `sift_ransac_inliers` and `dhash`
against `results.json`; `grey` of each input equals the matching `input.f32`.

Shapes fixed here (the card names the functions; the signatures are the plainest form of the
prototype's calls, listed in `prototype/parity/index.json` and `prototype/export_parity.py`):

`portraits.imaging.ops` (arrays are NumPy; float images are float32):
- `gaussian_blur(src, sigma) -> ndarray`: `cv2.GaussianBlur(src, (0, 0), sigma)`, default border.
- `bilateral_filter(src, sigma_color, sigma_space) -> ndarray`: `cv2.bilateralFilter(src, -1,
  ...)`.
- `log_spectrum(grey) -> ndarray`: detect_screen's spectrum, log1p(|fftshift(fft2((L - blur3(L))
  * Hann))|).
- `median_filter_15(a) -> ndarray`: `scipy.ndimage.median_filter(a, size=15, mode="reflect")`.
- `maximum_filter_5(a) -> ndarray`: `scipy.ndimage.maximum_filter(a, size=5)`.
- `idft_roundtrip(a) -> ndarray`: `cv2.idft(cv2.dft(a, DFT_COMPLEX_OUTPUT), DFT_SCALE |
  DFT_REAL_OUTPUT)`.
- `warp_affine(src, matrix, size, interpolation="linear") -> ndarray`: `cv2.warpAffine` with
  `BORDER_REPLICATE`; `size` is OpenCV's `(width, height)`; `interpolation` is `"linear"` or
  `"cubic"`. Later cards may add keyword arguments (an inverse map, a border value); these
  defaults stay.
- `find_transform_ecc(template, image, warp, motion, criteria, mask, gauss_filt_size) ->
  tuple[float, ndarray]`: `cv2.findTransformECC` with all seven arguments, positional, in that
  order; returns `(correlation, 2 x 3 warp)`.
- `flow_input(a, region=None) -> ndarray (uint8)`: `GaussianBlur(norm(a), 1.0)` with `norm =
  clip((a - mean) / (std + 1e-6) * 40 + 128)` as uint8; the mean and std are of the whole array,
  or of `a[y0:y1, x0:x1]` when `region=(x0, y0, x1, y1)` is given (local_drift's form, F-30).
- `optical_flow(prev8, next8) -> ndarray`: Farneback with `(None, 0.5, 3, 9, 5, 5, 1.1, 0)`; H x
  W x 2 (dx, dy).
- `distance_outside(mask) -> ndarray`: `cv2.distanceTransform(mask == 0, DIST_L2, 5)`; nonzero is
  the figure.
- `component_areas(mask) -> list[int]`: 8-connected pieces of the nonzero pixels, background
  excluded, areas sorted ascending.
- `sift_ransac_inliers(a, b) -> int`: two 8-bit grey pictures; each resized to 600 px on its long
  side (INTER_AREA shrinking, INTER_CUBIC enlarging); SIFT with 2,000 features, ratio 0.75,
  `estimateAffinePartial2D` RANSAC at 4 px; the inlier count (0 when fewer than 4 matches). No
  mirror image here (F-42 tries the mirror by calling it twice).
- `dhash(grey8) -> str`: 64 characters of "0"/"1", row by row: INTER_AREA to 9 x 8, bit = right
  pixel brighter than left (results.json's form).

`portraits.imaging.io.grey(rgb) -> ndarray`: float32 0-1, L = 0.299 R + 0.587 G + 0.114 B; a
uint8 picture is divided by 255 first, a float picture (0-1) is used as it is.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import cv2
import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f39" / "f39_helpers.py"


def load_helpers():
    spec = importlib.util.spec_from_file_location("f39_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = load_helpers()
CASES = sorted(H.CASES)


def _ops():
    from portraits.imaging import ops

    return ops


def _assert_within(got, want, tolerance, label):
    got = np.asarray(got)
    assert got.shape == want.shape, f"{label}: shape {got.shape}, reference {want.shape}"
    if tolerance == "exact":
        np.testing.assert_array_equal(
            got.astype(np.float64), want.astype(np.float64), err_msg=label
        )
    elif "max_abs" in tolerance:
        np.testing.assert_allclose(
            got.astype(np.float64),
            want.astype(np.float64),
            rtol=0,
            atol=tolerance["max_abs"],
            err_msg=label,
        )
    elif "p95_abs_px" in tolerance:
        diff = np.hypot(*(got.astype(np.float64) - want.astype(np.float64)).transpose(2, 0, 1))
        p95 = float(np.percentile(diff, 95))
        assert p95 <= tolerance["p95_abs_px"], f"{label}: 95th percentile difference {p95:.4f} px"
    else:  # pragma: no cover - a reference with a tolerance this test doesn't know
        raise AssertionError(f"{label}: unknown tolerance {tolerance!r}")


def _compute(op: str, case: str):
    ops = _ops()
    src = H.load_f32(case, "input")
    if op == "gaussian_s3":
        return ops.gaussian_blur(src, 3.0)
    if op == "bilateral_s1.8":
        return ops.bilateral_filter(src, 0.08, 1.8)
    if op == "bilateral_s6.0":
        return ops.bilateral_filter(src, 0.08, 6.0)
    if op == "logspec":
        return ops.log_spectrum(src)
    if op == "median15":
        return ops.median_filter_15(H.load_f32(case, "logspec"))
    if op == "max5":
        return ops.maximum_filter_5(H.load_f32(case, "logspec") - H.load_f32(case, "median15"))
    if op == "idft_roundtrip":
        return ops.idft_roundtrip(src)
    if op == "warp_linear":
        return ops.warp_affine(src, H.WARP, (96, 96), interpolation="linear")
    if op == "warp_cubic":
        return ops.warp_affine(src, H.WARP, (96, 96), interpolation="cubic")
    if op == "flow_in0":
        return ops.flow_input(src)
    if op == "flow_in1":
        return ops.flow_input(H.load_f32(case, "warp_linear"))
    if op == "flow":
        return ops.optical_flow(
            H.load_f32(case, "flow_in0").astype(np.uint8),
            H.load_f32(case, "flow_in1").astype(np.uint8),
        )
    if op == "dist_outside":
        return ops.distance_outside(H.load_f32(case, "mask").astype(np.uint8))
    raise AssertionError(op)


OPERATIONS = [
    "gaussian_s3",
    "bilateral_s1.8",
    "bilateral_s6.0",
    "logspec",
    "median15",
    "max5",
    "idft_roundtrip",
    "warp_linear",
    "warp_cubic",
    "flow_in0",
    "flow_in1",
    "flow",
    "dist_outside",
]


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("op", OPERATIONS)
def test_f39_each_operation_matches_its_reference_in_prototype_parity(op, case):
    want = H.load_f32(case, op)
    tolerance = H.sidecar(case, op)["tolerance"]
    got = _compute(op, case)
    _assert_within(got, want, tolerance, f"{case}/{op}")


def test_f39_flow_input_is_8_bit_and_its_region_form_matches_the_whole_array():
    ops = _ops()
    src = H.load_f32("fillmore", "input")
    whole = ops.flow_input(src)
    assert np.asarray(whole).dtype == np.uint8
    np.testing.assert_array_equal(ops.flow_input(src, region=(0, 0, 96, 96)), whole)
    # A region with other statistics gives another normalisation.
    assert not np.array_equal(ops.flow_input(src, region=(10, 10, 40, 40)), whole)


def test_f39_warp_affine_size_is_width_then_height():
    ops = _ops()
    src = np.ascontiguousarray(H.load_f32("holmes", "input")[:, :64])
    out = ops.warp_affine(src, H.WARP, (64, 96), interpolation="linear")
    assert np.asarray(out).shape == (96, 64)


@pytest.mark.parametrize("case", CASES)
def test_f39_find_transform_ecc_gives_results_json_warp_and_correlation(case):
    ops = _ops()
    ref = H.results()["ecc"][case]
    template = ops.gaussian_blur(H.load_f32(case, "input"), 1.5)
    image = ops.gaussian_blur(H.load_f32(case, "warp_linear"), 1.5)
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 300, 1e-6)
    cc, warp = ops.find_transform_ecc(
        template, image, np.eye(2, 3, dtype=np.float32), cv2.MOTION_AFFINE, crit, None, 1
    )
    assert abs(float(cc) - ref["cc"]) <= ref["tolerance"]["cc"]
    np.testing.assert_allclose(
        np.asarray(warp, np.float64),
        np.array(ref["warp"]),
        rtol=0,
        atol=ref["tolerance"]["warp_abs"],
    )


def test_f39_component_areas_on_synthetic_blobs_gives_exactly_1_12_317_546():
    ops = _ops()
    blobs = H.load_f32("synthetic", "blobs").astype(np.uint8)
    areas = ops.component_areas(blobs)
    assert list(areas) == [1, 12, 317, 546]
    assert list(areas) == H.results()["connected_components"]["areas_sorted"]


def _gray8(tid):
    from portraits.imaging.io import grey

    return H.gray8(grey(H.original_rgb(tid)))


def _sift_pairs():
    pairs = H.results()["sift_ransac_inliers"]["pairs"]
    return sorted(pairs.items())


@pytest.mark.parametrize(("pair", "want"), _sift_pairs())
def test_f39_sift_ransac_inliers_gives_results_json_counts_within_25_percent(pair, want):
    ops = _ops()
    if " vs " in pair:
        a_id, b_id = pair.split(" vs ")
        a, b = _gray8(a_id), _gray8(b_id)
    else:
        tid, variant = pair.split(" / ")
        a = _gray8(tid)
        h, w = a.shape
        if variant == "rotated 4 degrees":
            rot = cv2.getRotationMatrix2D((w / 2, h / 2), 4, 1.0)
            b = cv2.warpAffine(a, rot, (w, h), borderMode=cv2.BORDER_REPLICATE)
        else:
            assert variant == "half size"
            b = cv2.resize(a, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    got = ops.sift_ransac_inliers(a, b)
    assert isinstance(got, int)
    assert abs(got - want) <= 0.25 * want, f"{pair}: {got} inliers, reference {want}"


@pytest.mark.parametrize("tid", H.EXAMPLES)
def test_f39_dhash_gives_exactly_results_json_hashes_on_the_three_originals(tid):
    ops = _ops()
    got = ops.dhash(_gray8(tid))
    assert isinstance(got, str) and len(got) == 64 and set(got) <= {"0", "1"}
    assert got == H.results()["dhash"]["values"][tid]["hash"]


@pytest.mark.parametrize("case", CASES)
def test_f39_grey_of_each_input_cropped_as_results_json_says_equals_input_f32(case):
    from portraits.imaging.io import decode_image, grey

    tid = H.CASES[case]
    crop = H.results()["crops"][case]
    assert crop["source"] == f"inputs/{tid}.rgb.png"
    x, y, w, h = crop["rect_xywh"]
    want = H.load_f32(case, "input")

    picture = decode_image(H.original_png_bytes(tid))
    from_u8 = np.asarray(grey(picture.rgb))
    assert from_u8.dtype == np.float32
    np.testing.assert_allclose(from_u8[y : y + h, x : x + w], want, rtol=0, atol=1e-6)

    from_float = np.asarray(grey(picture.rgb.astype(np.float32) / 255))
    np.testing.assert_allclose(from_float[y : y + h, x : x + w], want, rtol=0, atol=1e-6)
