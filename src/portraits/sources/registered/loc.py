"""The Library of Congress in the source registry (R3)."""

from __future__ import annotations

from portraits.sources import loc
from portraits.sources.registry import RegisteredSource

SOURCE = RegisteredSource(
    name="loc",
    hosts=("www.loc.gov", "tile.loc.gov"),
    find=loc.loc_candidates,
    fetch_by_id=loc.fetch_by_id,
)
