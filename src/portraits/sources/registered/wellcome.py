"""Wellcome Collection in the source registry (R3)."""

from __future__ import annotations

from portraits.sources import wellcome
from portraits.sources.registry import RegisteredSource

SOURCE = RegisteredSource(
    name="wellcome",
    hosts=("api.wellcomecollection.org", "iiif.wellcomecollection.org"),
    find=wellcome.wellcome_candidates,
    fetch_by_id=wellcome.fetch_by_id,
)
