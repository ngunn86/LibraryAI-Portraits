"""The source registry: the candidate every source returns, and the sources in `registered/`."""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any

from portraits.sources.licences import RightsEvidence

REGISTERED_PACKAGE = "portraits.sources.registered"


@dataclass(frozen=True, kw_only=True)
class FoundCandidate:
    """One file a source found, named as F-04's `candidates` columns and SRC-08's record.

    Held and refused files come back too, marked by `verdict`, so they can be logged; only
    `tier1` and `tier2` ones are candidates."""

    source: str
    source_id: str
    item_url: str | None = None
    file_url: str | None = None
    width: int | None = None
    height: int | None = None
    bytes: int | None = None
    mime: str | None = None
    format: str | None = None
    preview_url: str | None = None
    preview_width: int | None = None
    preview_height: int | None = None
    title: str | None = None
    creator: str | None = None
    date: str | None = None
    rights_evidence: RightsEvidence | None = None
    verdict: str | None = None  # "tier1", "tier2", "held" or "refused"
    verdict_reason: str | None = None
    licence: str | None = None
    licence_kind: str | None = None
    licence_tier: int | None = None
    licence_url: str | None = None
    credit: str | None = None
    matched_by: str | None = None  # "wikidata_p18", "commons_p180", "name_dates", ...
    matched_to: str | None = None
    match_evidence: str | None = None
    raw_record: dict[str, Any] = field(default_factory=dict)

    @property
    def is_candidate(self) -> bool:
        return self.verdict in ("tier1", "tier2")


@dataclass(frozen=True, kw_only=True)
class RegisteredSource:
    """What each module in `registered/` defines as `SOURCE`."""

    name: str
    hosts: Collection[str]
    find: Callable[[Any, Any], list[FoundCandidate]]
    fetch_by_id: Callable[[Any, str], FoundCandidate | None]


def load_sources() -> list[RegisteredSource]:
    """Every `SOURCE` in `portraits.sources.registered`, sorted by name; read afresh each call."""
    package = importlib.import_module(REGISTERED_PACKAGE)
    importlib.invalidate_caches()  # a module added since the last call is seen
    sources: dict[str, RegisteredSource] = {}
    for info in pkgutil.iter_modules(package.__path__):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{REGISTERED_PACKAGE}.{info.name}")
        source = getattr(module, "SOURCE", None)
        if not isinstance(source, RegisteredSource):
            raise TypeError(f"{module.__name__} defines no RegisteredSource named SOURCE")
        if source.name in sources:
            raise ValueError(f"two registered sources are named {source.name!r}")
        sources[source.name] = source
    return [sources[name] for name in sorted(sources)]
