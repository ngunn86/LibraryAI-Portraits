"""F-38's stand-in for the registry's Commons module: the real `portraits.sources.commons`
functions under the name `commons`. The CLI tests point `portraits.sources.registered` at this
folder, so the survey's registry holds only sources these fixtures can answer, whether or not
F-10 (LoC) or F-34 (Wellcome) are registered in the tree."""

from __future__ import annotations

from portraits.sources import commons
from portraits.sources.registry import RegisteredSource

SOURCE = RegisteredSource(
    name="commons",
    hosts=("www.wikidata.org", "commons.wikimedia.org", "upload.wikimedia.org"),
    find=commons.commons_candidates,
    fetch_by_id=commons.fetch_by_id,
)
