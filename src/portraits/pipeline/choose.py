"""Which photographs fill a teacher's open slots (PIP-16): best-known first, then spread."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from portraits.config import SETTINGS

__all__ = ["choose_photographs", "pick_next", "quality_key"]

_DAMAGE = {"none": 0, "light": 1, "heavy": 2}


def quality_key(item: Any) -> tuple:
    """PIP-16's quality order: licence tier (1 first), damage (none, light, heavy), then pixel
    count (largest first). Smaller sorts first."""
    return (
        int(item.licence_tier or 9),
        _DAMAGE.get(item.damage, len(_DAMAGE)),
        -int(item.pixels or 0),
    )


def _year(item: Any) -> int | None:
    date = getattr(item, "approx_date", None) or {}
    value = date.get("value")
    return None if value is None else int(value)


def pick_next(items: Sequence[Any], chosen: Sequence[Any], spread: int | None = None) -> Any:
    """The item that takes the next slot, given those already `chosen` (read for their
    `approx_date` only), or None when `items` is empty."""
    if not items:
        return None
    spread = int(SETTINGS.value("min_spread_years")) if spread is None else int(spread)
    if not chosen:
        best_known = [i for i in items if i.best_known]
        return min(best_known or items, key=quality_key)
    years = [y for y in (_year(c) for c in chosen) if y is not None]
    dated = [i for i in items if _year(i) is not None]
    if dated:
        def nearest(i: Any) -> float:
            return min((abs(_year(i) - y) for y in years), default=float("inf"))

        far = [i for i in dated if nearest(i) >= spread]
        if far:
            return min(far, key=quality_key)
        return min(dated, key=lambda i: (-nearest(i), quality_key(i)))
    return min(items, key=quality_key)


def choose_photographs(photographs: Sequence[Any], open_slots: int, teacher: Any) -> list[Any]:
    """The photographs that fill `open_slots`, in the order the slots take them (PIP-16)."""
    remaining = list(photographs)
    chosen: list[Any] = []
    while len(chosen) < max(int(open_slots), 0) and remaining:
        item = pick_next(remaining, chosen)
        chosen.append(item)
        remaining = [i for i in remaining if i is not item]
    return chosen
