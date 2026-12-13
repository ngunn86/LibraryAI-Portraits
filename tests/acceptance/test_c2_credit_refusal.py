"""Batch C2, Gemini Neon's round 2 finding R2-10 (adapters part): a candidate whose credit line
can't be built is refused, in `portraits.sources.commons`, `portraits.sources.loc` and
`portraits.sources.wellcome` (SRC-08, SRC-11, SRC-14).

Shapes this file fixes (F-09's, F-10's, F-34's, B2C's and B2D's tests fix the rest):

- Each adapter builds the original's credit (`portraits.sources.credits.original_credit`) for an
  allowed verdict **before** it asks for a preview or `info.json`. When that raises `ValueError`
  (a CC BY / BY-SA licence with no licence link, or no title and no teacher's name), the
  candidate still comes back, with `verdict` `"refused"`, a `verdict_reason` that is a non-empty
  string mentioning the credit (any case; its wording is the builder's, the `ValueError`'s own
  message will do), `licence`, `licence_kind`, `licence_tier` and `credit` None, and
  `preview_url` None.
- Nothing more is asked about a refused file: no Commons thumbnail request (`prop=imageinfo`
  with `iiurlwidth`), no `info.json` request (LoC or Wellcome).
- So `portraits survey` (which counts `tier1` and `tier2`) no longer counts it.

The responses are hand-made (`tests/fixtures/c2/README.md`), with B2D's LoC and Wellcome
documents served read-only and overridden per test.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "c2"


def _helpers():
    name = "c2_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "c2_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()


class Teacher:
    def __init__(self, name, aliases, born, died, wikidata_qid, lcnaf_id):
        self.name, self.aliases, self.born, self.died = name, aliases, born, died
        self.wikidata_qid, self.lcnaf_id = wikidata_qid, lcnaf_id


FILLMORE = Teacher("Charles Fillmore", [], 1854, 1948, None, "n99900101")

# Commons (C2's fixtures)
CC_NO_LINK = "File:C2 Fillmore CC BY no link.jpg"  # 4000 x 3000: its preview is a thumbnail
SMALL_NO_LINK = "File:C2 Fillmore CC BY-SA small.jpg"  # 1200 x 900: its own preview
UNTITLED = "File:C2 untitled CC BY.jpg"  # CC BY with its link, no ObjectName

# LoC (B2D's fixtures)
LOC_IIIF_ONLY = "9990002001"  # its size comes only from info.json
LOC_CC_BY = "9990002004"  # "This image is licensed under CC BY 4.0." (a sized JPEG)
LOC_SEARCH = (
    "https://www.loc.gov/photos/?q=Charles Fillmore&fo=json&c=25"
    "&fa=partof:prints and photographs division"
)
CC_ADVISORY = "This image is licensed under CC BY 4.0."

# Wellcome (B2D's fixtures)
WELLCOME_API = "https://api.wellcomecollection.org/catalogue/v2/"
WORK = "b2dwm01"
WORK_URL = (
    WELLCOME_API + f"works/{WORK}?include=identifiers,images,subjects,contributors,production"
)
IMAGE_URL = WELLCOME_API + "images/b2dim001"
CC_BY_LABEL = "Attribution 4.0 International (CC BY 4.0)"
CC_BY_URL = "http://creativecommons.org/licenses/by/4.0/"


def _params(url: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))


def _thumb_requests(transport) -> list[str]:
    return [u for u in transport.urls() if "iiurlwidth" in _params(u)]


def _info_requests(transport) -> list[str]:
    return [u for u in transport.urls() if urlsplit(u).path.endswith("/info.json")]


def _assert_refused_for_credit(c, label):
    assert c is not None, label
    assert c.verdict == "refused", (label, c.verdict)
    assert isinstance(c.verdict_reason, str) and c.verdict_reason.strip(), label
    assert "credit" in c.verdict_reason.lower(), (label, c.verdict_reason)
    assert (c.licence, c.licence_kind, c.licence_tier) == (None, None, None), label
    assert c.credit is None, label
    assert c.preview_url is None, label


# --- Commons --------------------------------------------------------------------------------


def test_c2_commons_cc_by_without_a_licence_link_is_refused_and_no_thumbnail_is_asked(tmp_path):
    """Neon R2-10 (Commons): `CC BY 4.0` with no `LicenseUrl` can't be credited, so it is
    refused, and its thumbnail is never asked for."""
    from portraits.sources import commons

    transport = h.Transport()
    c = commons.fetch_by_id(h.make_client(tmp_path, transport), CC_NO_LINK)
    _assert_refused_for_credit(c, CC_NO_LINK)
    assert c.source_id == CC_NO_LINK
    assert _thumb_requests(transport) == []
    assert transport.unexpected == []


def test_c2_commons_a_small_cc_file_without_a_link_gets_no_preview_link(tmp_path):
    """Neon R2-10 (Commons): a file small enough to be its own preview gets no preview link once
    it is refused for its missing credit."""
    from portraits.sources import commons

    transport = h.Transport()
    c = commons.fetch_by_id(h.make_client(tmp_path, transport), SMALL_NO_LINK)
    _assert_refused_for_credit(c, SMALL_NO_LINK)
    assert (c.preview_width, c.preview_height) == (None, None)
    assert transport.unexpected == []


def test_c2_commons_an_untitled_cc_file_from_an_owner_link_takes_its_title_from_the_file_name(
        tmp_path):
    """Neon R2-10 (Commons), as Neon 5.13 changed it (ruling 2026-12-12): an owner's link to a
    CC BY file with no `ObjectName` takes its title from its file name, so it can be credited
    and stays at tier 2, with a credit built with that title."""
    from portraits.sources import commons
    from portraits.sources.credits import original_credit

    transport = h.Transport()
    c = commons.fetch_by_id(h.make_client(tmp_path, transport), UNTITLED)
    assert c is not None
    assert c.verdict == "tier2"
    assert (c.licence_kind, c.licence_tier) == ("cc_by", 2)
    assert c.title == "C2 untitled CC BY"
    assert c.credit == original_credit({
        "source": "commons", "title": c.title, "creator": c.creator, "date": c.date,
        "licence": c.licence, "licence_kind": c.licence_kind, "licence_url": c.licence_url,
        "item_url": c.item_url,
    })
    assert c.credit.startswith("C2 untitled CC BY")
    assert c.preview_url is not None  # 1000 x 800: the file is its own preview
    assert transport.unexpected == []


# --- LoC ------------------------------------------------------------------------------------


def _loc_item_with_cc(item_id: str) -> dict:
    doc = h.load(f"https://www.loc.gov/item/{item_id}/?fo=json")
    doc["json"]["item"]["rights_advisory"] = [CC_ADVISORY]
    return {"status": doc["status"], "headers": doc["headers"], "json": doc["json"]}


def test_c2_loc_a_cc_item_is_refused_since_the_loc_gives_no_licence_link(tmp_path):
    """Neon R2-10 (LoC): a CC BY advisory can't be credited (the LoC gives no licence link), so
    the item is refused, not left at tier 2 with no credit."""
    from portraits.sources import loc

    transport = h.Transport()
    c = loc.fetch_by_id(h.make_client(tmp_path, transport), LOC_CC_BY)
    _assert_refused_for_credit(c, LOC_CC_BY)
    assert transport.unexpected == []


def test_c2_loc_a_cc_iiif_item_is_refused_before_its_info_json_is_read(tmp_path):
    """Neon R2-10 (LoC): the credit is built before `info.json`; a CC item that can't be
    credited is refused and its `info.json` is never asked for."""
    from portraits.sources import loc

    item_url = f"https://www.loc.gov/item/{LOC_IIIF_ONLY}/?fo=json"
    transport = h.Transport({item_url: _loc_item_with_cc(LOC_IIIF_ONLY)})
    c = loc.fetch_by_id(h.make_client(tmp_path, transport), LOC_IIIF_ONLY)
    _assert_refused_for_credit(c, LOC_IIIF_ONLY)
    assert _info_requests(transport) == []
    assert transport.unexpected == []


def test_c2_loc_candidates_found_by_search_refuse_a_cc_item_too(tmp_path):
    """Neon R2-10 (LoC): the search path (what the survey counts) refuses it the same way."""
    from portraits.sources import loc

    search = h.load(LOC_SEARCH)
    search["json"]["results"] = [
        {
            "id": f"http://www.loc.gov/item/{LOC_IIIF_ONLY}/",
            "url": f"https://www.loc.gov/item/{LOC_IIIF_ONLY}/",
            "title": "Charles Fillmore, seated",
            "partof": ["prints and photographs division"],
        }
    ]
    item_url = f"https://www.loc.gov/item/{LOC_IIIF_ONLY}/?fo=json"
    transport = h.Transport(
        {
            LOC_SEARCH: {"status": 200, "json": search["json"]},
            item_url: _loc_item_with_cc(LOC_IIIF_ONLY),
        }
    )
    client = h.make_client(tmp_path, transport)
    found = {c.source_id: c for c in loc.loc_candidates(client, FILLMORE)}
    _assert_refused_for_credit(found.get(LOC_IIIF_ONLY), LOC_IIIF_ONLY)
    assert found[LOC_IIIF_ONLY].matched_by == "name_dates"  # it matched; its credit refuses it
    assert _info_requests(transport) == []
    assert transport.unexpected == []


# --- Wellcome -------------------------------------------------------------------------------


def _image_with_licence(licence: dict) -> dict:
    doc = h.load(IMAGE_URL)
    for location in [doc["json"]["thumbnail"], *doc["json"]["locations"]]:
        location["license"] = dict(licence)
    return {"status": doc["status"], "headers": doc["headers"], "json": doc["json"]}


def test_c2_wellcome_cc_by_without_a_licence_link_is_refused_before_info_json(tmp_path):
    """Neon R2-10 (Wellcome): a CC BY licence with no `url` can't be credited, so the work is
    refused, and its `info.json` is never asked for."""
    from portraits.sources import wellcome

    licence = {"id": "cc-by", "label": CC_BY_LABEL, "type": "License"}
    transport = h.Transport({IMAGE_URL: _image_with_licence(licence)})
    c = wellcome.fetch_by_id(h.make_client(tmp_path, transport), WORK)
    _assert_refused_for_credit(c, WORK)
    assert (c.width, c.height) == (None, None)
    assert _info_requests(transport) == []
    assert transport.unexpected == []


def test_c2_wellcome_an_untitled_cc_work_from_an_owner_link_is_refused(tmp_path):
    """Neon R2-10 (Wellcome): an owner's link to a CC BY work with no title (and no teacher's
    name) can't be credited, so it is refused, and its `info.json` is never asked for."""
    from portraits.sources import wellcome

    work = h.load(WORK_URL)
    del work["json"]["title"]
    licence = {"id": "cc-by", "label": CC_BY_LABEL, "url": CC_BY_URL, "type": "License"}
    transport = h.Transport(
        {
            WORK_URL: {"status": 200, "headers": work["headers"], "json": work["json"]},
            IMAGE_URL: _image_with_licence(licence),
        }
    )
    c = wellcome.fetch_by_id(h.make_client(tmp_path, transport), WORK)
    _assert_refused_for_credit(c, WORK)
    assert _info_requests(transport) == []
    assert transport.unexpected == []


def test_c2_wellcome_cc_by_with_its_link_still_comes_back_at_tier_2_with_a_credit(tmp_path):
    """Neon R2-10 (control): a CC BY work whose credit can be built is not over-refused."""
    from portraits.sources import wellcome

    licence = {"id": "cc-by", "label": CC_BY_LABEL, "url": CC_BY_URL, "type": "License"}
    transport = h.Transport({IMAGE_URL: _image_with_licence(licence)})
    c = wellcome.fetch_by_id(h.make_client(tmp_path, transport), WORK)
    assert c.verdict == "tier2"
    assert c.licence_kind == "cc_by"
    assert c.credit and CC_BY_URL in c.credit
    assert c.preview_url is not None
    assert transport.unexpected == []


@pytest.mark.parametrize(("title", "counted"), [(CC_NO_LINK, False), (UNTITLED, True)])
def test_c2_the_survey_no_longer_counts_an_uncreditable_commons_file(tmp_path, title, counted):
    """Neon R2-10 (survey): the survey counts `tier1` and `tier2`; an uncreditable file now
    comes back as neither. The untitled file is creditable since Neon 5.13 (its title comes
    from its file name; ruling 2026-12-12), so it is still counted."""
    from portraits.pipeline.survey import CANDIDATE_VERDICTS
    from portraits.sources import commons

    c = commons.fetch_by_id(h.make_client(tmp_path, h.Transport()), title)
    assert (c.verdict in CANDIDATE_VERDICTS) is counted
