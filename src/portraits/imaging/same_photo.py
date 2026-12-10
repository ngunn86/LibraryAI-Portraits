"""Same photograph or a different one: the fingerprint and feature-matching layers of PIP-20."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Literal

import cv2
import numpy as np

# PIP-20's thresholds (proposed); callers pass their own settings Mapping with the same keys.
DEFAULT_SETTINGS: Mapping[str, int] = MappingProxyType(
    {"same_min_inliers": 40, "diff_max_inliers": 20, "fingerprint_max_bits": 2}
)

# The prototype's matching recipe (recipe 0.5.0), fixed with the method rather than in settings.
_SIFT_FEATURES = 2000
_LONG_SIDE_PX = 600
_RATIO = 0.75
_RANSAC_PX = 4.0

_sift = cv2.SIFT_create(nfeatures=_SIFT_FEATURES)
_stats = {"feature_point_runs": 0}

Verdict = Literal["same", "different", "unclear"]


@dataclass(frozen=True)
class _Side:
    points: np.ndarray  # (N, 2) float32 keypoint positions, in the 600 px picture
    descriptors: np.ndarray | None


@dataclass(frozen=True)
class Features:
    """SIFT points of a picture and of its mirror image (mirrored prints are matched too)."""

    plain: _Side
    mirrored: _Side


@dataclass(frozen=True)
class Comparison:
    verdict: Verdict
    inliers: int | None  # None when the fingerprint decided
    bits: int  # Hamming distance between the two fingerprints


@dataclass
class PhotographGroup:
    representative: Any
    members: list[Any] = field(default_factory=list)


def _grey8(image: np.ndarray) -> np.ndarray:
    """Grey uint8, as the prototype's `gray8` (F-39's `grey`, clipped, x 255, truncated).

    Kept private here until F-39's `imaging/io.py` lands; it should then call `grey`.
    """
    image = np.asarray(image)
    if image.dtype != np.uint8:
        # A float 0-1 picture would fingerprint as 0 and merge different photographs.
        raise TypeError(f"expected a uint8 image, got {image.dtype}")
    if image.ndim == 2:
        return np.ascontiguousarray(image, dtype=np.uint8)
    rgb = image[..., :3].astype(np.float32) / 255
    g = (rgb @ np.array([0.299, 0.587, 0.114], np.float32)).astype(np.float32)
    return (np.clip(g, 0, 1) * 255).astype(np.uint8)


def _dhash(grey8: np.ndarray) -> int:
    """64-bit difference hash: INTER_AREA to 9 x 8, bit = right pixel brighter than left,
    row by row, first bit most significant (F-39's `dhash`, kept private until F-39 lands)."""
    small = cv2.resize(grey8, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).ravel()
    value = 0
    for b in bits:
        value = (value << 1) | int(b)
    return value


def fingerprint(image: np.ndarray) -> int:
    """The 64-bit difference hash of the whole picture."""
    return _dhash(_grey8(image))


def _sift_side(g: np.ndarray) -> _Side:
    f = _LONG_SIDE_PX / max(g.shape)
    interp = cv2.INTER_AREA if max(g.shape) > _LONG_SIDE_PX else cv2.INTER_CUBIC
    g = cv2.resize(g, None, fx=f, fy=f, interpolation=interp)
    keypoints, descriptors = _sift.detectAndCompute(g, None)
    points = np.float32([k.pt for k in keypoints]).reshape(-1, 2)
    return _Side(points, descriptors)


def feature_points(image: np.ndarray) -> Features:
    """SIFT points (2,000, at 600 px on the long side) of the picture and of its mirror."""
    g = _grey8(image)
    _stats["feature_point_runs"] += 1
    return Features(_sift_side(g), _sift_side(np.ascontiguousarray(g[:, ::-1])))


def _match(a: _Side, b: _Side) -> int:
    if a.descriptors is None or b.descriptors is None or len(a.points) < 3 or len(b.points) < 3:
        return 0
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(a.descriptors, b.descriptors, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < _RATIO * p[1].distance]
    if len(good) < 4:
        return 0
    src = a.points[[m.queryIdx for m in good]]
    dst = b.points[[m.trainIdx for m in good]]
    # OpenCV's RANSAC seeds its own generator on each call, so counts repeat run to run.
    _, mask = cv2.estimateAffinePartial2D(
        src, dst, method=cv2.RANSAC, ransacReprojThreshold=_RANSAC_PX
    )
    return int(mask.sum()) if mask is not None else 0


def _inliers(a: Features, b: Features) -> int:
    """Geometrically consistent matches, the best of b and b mirrored."""
    return max(_match(a.plain, b.plain), _match(a.plain, b.mirrored))


def _compare(
    fp_a: int,
    fp_b: int,
    feats_a: Callable[[], Features],
    feats_b: Callable[[], Features],
    settings: Mapping[str, int],
) -> Comparison:
    bits = (fp_a ^ fp_b).bit_count()
    if bits <= settings["fingerprint_max_bits"]:
        return Comparison("same", None, bits)
    n = _inliers(feats_a(), feats_b())
    if n >= settings["same_min_inliers"]:
        verdict: Verdict = "same"
    elif n <= settings["diff_max_inliers"]:
        verdict = "different"
    else:
        verdict = "unclear"
    return Comparison(verdict, n, bits)


def compare_photos(a: np.ndarray, b: np.ndarray, settings: Mapping[str, int]) -> Comparison:
    """Same, different or unclear: the fingerprint first, then feature matching."""
    return _compare(
        fingerprint(a), fingerprint(b), lambda: feature_points(a), lambda: feature_points(b),
        settings,
    )


def group_by_photograph(
    items: Sequence[Any],
    resolve_unclear: Callable[[Any, Any], bool],
    settings: Mapping[str, int] | None = None,
) -> list[PhotographGroup]:
    """Group the caller's items (each with an `image`) into photographs.

    Each item is compared with one representative per group, in the groups' order, and joins
    the first that is the same (or unclear, with `resolve_unclear(item, representative)` true).
    Fingerprints and feature points are computed at most once per item.
    """
    settings = DEFAULT_SETTINGS if settings is None else settings
    prints = [fingerprint(item.image) for item in items]
    feats: dict[int, Features] = {}

    def features_of(i: int) -> Callable[[], Features]:
        def get() -> Features:
            if i not in feats:
                feats[i] = feature_points(items[i].image)
            return feats[i]

        return get

    groups: list[tuple[int, PhotographGroup]] = []  # (representative's index, group)
    for i, item in enumerate(items):
        for r, group in groups:
            c = _compare(prints[i], prints[r], features_of(i), features_of(r), settings)
            if c.verdict == "same" or (
                c.verdict == "unclear" and resolve_unclear(item, group.representative)
            ):
                group.members.append(item)
                break
        else:
            groups.append((i, PhotographGroup(item, [item])))
    return [g for _, g in groups]


def same_photo_stats() -> dict[str, int]:
    """Running counts since import, for tests (`feature_point_runs`)."""
    return dict(_stats)
