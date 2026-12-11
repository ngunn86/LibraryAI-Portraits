"""Wikimedia Commons in the source registry (R1 and R2)."""

from __future__ import annotations

from portraits.sources import commons
from portraits.sources.registry import RegisteredSource

SOURCE = RegisteredSource(
    name="commons",
    hosts=(
        "www.wikidata.org",
        "commons.wikimedia.org",
        "upload.wikimedia.org",
        "thumb.wikimedia.org",
    ),
    find=commons.commons_candidates,
    fetch_by_id=commons.fetch_by_id,
)
