"""F-38's stand-in R3 source, `standin`: canned candidates, no requests.

It answers like F-10's LoC source would (R3: `name_dates` and `lcnaf_id`), so the survey's counts
cover a second source and the R3 rules while F-10 and F-34 aren't merged. Its candidates carry the
attributes F-09's `FoundCandidate` fixes (test_f09_commons.py's docstring); the survey reads them
only through those attributes.

- Charles Fillmore (by name): one `name_dates` candidate, tier 1, 3000 x 4000.
- the LoC name id `n80003802` (Emma Curtis Hopkins): one `lcnaf_id` candidate, tier 1, 2000 x 2600.
- Myrtle Fillmore (by name): one record refused ("rights status not evaluated").
- anyone else: nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from portraits.sources.registry import RegisteredSource

NAME = "standin"


@dataclass
class StandInCandidate:
    source: str
    source_id: str
    matched_by: str
    matched_to: str
    verdict: str
    verdict_reason: str | None
    licence: str | None
    licence_kind: str | None
    licence_tier: int | None
    width: int
    height: int
    bytes: int
    item_url: str
    file_url: str
    preview_url: str | None
    preview_width: int | None
    preview_height: int | None
    title: str | None = None
    creator: str | None = None
    date: str | None = None
    licence_url: str | None = None
    credit: str | None = None
    match_evidence: str = "stand-in record"
    mime: str = "image/jpeg"
    format: str = "jpeg"
    rights_evidence: object = None
    raw_record: dict = field(default_factory=dict)


def _tier1(source_id, matched_by, matched_to, width, height, size):
    item = f"https://www.loc.gov/item/{source_id}/"
    return StandInCandidate(
        source=NAME, source_id=source_id, matched_by=matched_by, matched_to=matched_to,
        verdict="tier1", verdict_reason=None,
        licence="No known restrictions on publication", licence_kind="no_known_restrictions",
        licence_tier=1, width=width, height=height, bytes=size, item_url=item,
        file_url=f"https://tile.loc.gov/storage-services/{source_id}.jpg",
        preview_url=f"https://tile.loc.gov/image-services/{source_id}/full/!1600,1600/0/default.jpg",
        preview_width=1200, preview_height=1600,
        credit="Stand-in credit. No known restrictions on publication.",
    )


def find(client, teacher):
    if teacher.name == "Charles Fillmore":
        return [_tier1("standin-101", "name_dates", "Fillmore, Charles, 1854-1948",
                       3000, 4000, 2100000)]
    if getattr(teacher, "lcnaf_id", None) == "n80003802":
        return [_tier1("standin-102", "lcnaf_id", "n80003802", 2000, 2600, 1300000)]
    if teacher.name == "Myrtle Fillmore":
        return [StandInCandidate(
            source=NAME, source_id="standin-103", matched_by="name_dates",
            matched_to="Fillmore, Myrtle, 1845-1931", verdict="refused",
            verdict_reason="the LoC's rights status not evaluated", licence=None,
            licence_kind=None, licence_tier=None, width=1800, height=2400, bytes=900000,
            item_url="https://www.loc.gov/item/standin-103/",
            file_url="https://tile.loc.gov/storage-services/standin-103.jpg",
            preview_url=None, preview_width=None, preview_height=None,
        )]
    return []


def fetch_by_id(client, item_id):
    return None


SOURCE = RegisteredSource(name=NAME, hosts=("www.loc.gov",), find=find, fetch_by_id=fetch_by_id)
