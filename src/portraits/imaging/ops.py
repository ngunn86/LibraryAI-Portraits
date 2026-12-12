"""The prototype's exact OpenCV, NumPy and SciPy calls, one function each (see its parity/)."""

from __future__ import annotations

import cv2
import numpy as np
from scipy.ndimage import maximum_filter, median_filter

_INTERPOLATION = {"linear": cv2.INTER_LINEAR, "cubic": cv2.INTER_CUBIC}


def gaussian_blur(src: np.ndarray, sigma: float) -> np.ndarray:
    """GaussianBlur with the kernel size worked out from sigma; default border (REFLECT_101)."""
    return cv2.GaussianBlur(src, (0, 0), sigma)


def bilateral_filter(src: np.ndarray, sigma_color: float, sigma_space: float) -> np.ndarray:
    """bilateralFilter with d = -1 (the neighbourhood worked out from sigma_space)."""
    return cv2.bilateralFilter(src, -1, sigma_color, sigma_space)


def log_spectrum(grey: np.ndarray) -> np.ndarray:
    """detect_screen's spectrum: log1p(|fftshift(fft2((L - blur3(L)) * Hann))|), float32."""
    h, w = grey.shape
    hp = grey - cv2.GaussianBlur(grey, (0, 0), 3)
    win = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)
    return np.log1p(np.abs(np.fft.fftshift(np.fft.fft2(hp * win)))).astype(np.float32)


def median_filter_15(a: np.ndarray) -> np.ndarray:
    """SciPy's 15 x 15 median, mode 'reflect' (cv2.medianBlur is too coarse on floats)."""
    return median_filter(a, size=15, mode="reflect")


def maximum_filter_5(a: np.ndarray) -> np.ndarray:
    """SciPy's 5 x 5 maximum."""
    return maximum_filter(a, size=5)


def idft_roundtrip(a: np.ndarray) -> np.ndarray:
    """dft to complex and back, scaled, real output."""
    f = cv2.dft(np.asarray(a, np.float32), flags=cv2.DFT_COMPLEX_OUTPUT)
    return cv2.idft(f, flags=cv2.DFT_SCALE | cv2.DFT_REAL_OUTPUT)


def warp_affine(
    src: np.ndarray,
    matrix: np.ndarray,
    size: tuple[int, int],
    interpolation: str = "linear",
    *,
    inverse: bool = False,
    border_value: float | None = None,
) -> np.ndarray:
    """warpAffine to `size` (width, height); border replicate, or constant `border_value`."""
    flags = _INTERPOLATION[interpolation] + (cv2.WARP_INVERSE_MAP if inverse else 0)
    m = np.asarray(matrix, np.float32)[:2]
    if border_value is None:
        return cv2.warpAffine(src, m, tuple(size), flags=flags, borderMode=cv2.BORDER_REPLICATE)
    return cv2.warpAffine(
        src, m, tuple(size), flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=border_value
    )


def find_transform_ecc(template, image, warp, motion, criteria, mask, gauss_filt_size):
    """findTransformECC with all seven arguments; returns (correlation, 2 x 3 warp).

    Raises cv2.error when it doesn't converge, as OpenCV does; the caller decides what that means.
    """
    cc, out = cv2.findTransformECC(
        template, image, np.array(warp, np.float32), motion, criteria, mask, gauss_filt_size
    )
    return float(cc), out


def flow_input(a: np.ndarray, region: tuple[int, int, int, int] | None = None) -> np.ndarray:
    """8-bit flow input: GaussianBlur(norm(a), 1.0), normalised by the region's statistics."""
    r = a if region is None else a[region[1] : region[3], region[0] : region[2]]
    norm = np.clip(((a - r.mean()) / (r.std() + 1e-6)) * 40 + 128, 0, 255).astype(np.uint8)
    return cv2.GaussianBlur(norm, (0, 0), 1.0)


def optical_flow(prev8: np.ndarray, next8: np.ndarray) -> np.ndarray:
    """Farneback flow with the prototype's parameters; H x W x 2 (dx, dy)."""
    return cv2.calcOpticalFlowFarneback(prev8, next8, None, 0.5, 3, 9, 5, 5, 1.1, 0)


def distance_outside(mask: np.ndarray) -> np.ndarray:
    """Each outside pixel's L2 distance to the figure (nonzero is the figure)."""
    return cv2.distanceTransform((np.asarray(mask) == 0).astype(np.uint8), cv2.DIST_L2, 5)


def component_areas(mask: np.ndarray) -> list[int]:
    """Areas of the 8-connected pieces of the nonzero pixels, smallest first."""
    b = (np.asarray(mask) != 0).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    return sorted(int(v) for v in stats[1:, cv2.CC_STAT_AREA])


def resize_by(src: np.ndarray, f: float, interpolation: int) -> np.ndarray:
    """cv2.resize by the factor f (fx = fy = f, as the prototype), but at least 1 px a side.

    The explicit size is used only when a side would round to 0 (a thin strip): passing a size
    otherwise changes OpenCV's scale slightly and with it the SIFT points (R2-8).
    """
    h, w = src.shape[:2]
    if round(h * f) >= 1 and round(w * f) >= 1:
        return cv2.resize(src, None, fx=f, fy=f, interpolation=interpolation)
    size = (max(1, round(w * f)), max(1, round(h * f)))
    return cv2.resize(src, size, interpolation=interpolation)


def _sift_features(sift, g: np.ndarray):
    f = 600 / max(g.shape)
    g = resize_by(g, f, cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
    return sift.detectAndCompute(g, None)


def sift_ransac_inliers(a: np.ndarray, b: np.ndarray) -> int:
    """Geometrically consistent SIFT matches between two 8-bit grey pictures (no mirror tried)."""
    sift = cv2.SIFT_create(nfeatures=2000)
    ka, da = _sift_features(sift, a)
    kb, db = _sift_features(sift, b)
    if da is None or db is None or len(ka) < 2 or len(kb) < 2:
        return 0
    m = cv2.BFMatcher(cv2.NORM_L2).knnMatch(da, db, k=2)
    good = [p[0] for p in m if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(good) < 4:
        return 0
    src = np.float32([ka[x.queryIdx].pt for x in good])
    dst = np.float32([kb[x.trainIdx].pt for x in good])
    _, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=4.0)
    return int(inl.sum()) if inl is not None else 0


def dhash(grey8: np.ndarray) -> str:
    """64-bit difference hash as '0'/'1' text, row by row: 9 x 8 by area, right > left."""
    s = cv2.resize(grey8, (9, 8), interpolation=cv2.INTER_AREA).astype(np.int16)
    return "".join("1" if v else "0" for v in (s[:, 1:] > s[:, :-1]).ravel())
