"""B2D regression tests, LoC part: Gemini Neon's finding 2.5 (parts 1 and 2) on
`portraits.sources.loc`, and the conductor's ruling of 2026-12-10 on CC credits.

Shapes this file fixes (F-10's locked tests, `test_f10_loc.py`, fix the rest and still hold):

- **Neon 2.5 part 1, headings.** `item.subject_headings` entries may be plain strings (the form
  the real `loc.gov/item/<id>/?fo=json` gives, e.g. `"Fillmore, Charles, 1854-1948"`) or objects
  `{"title", "link"}` (F-10's hand-made form), in the same list. Both are read: a plain string is
  a heading for the name-and-dates rule (it carries no id), and an object's `link` to
  `http://` or `https://id.loc.gov/authorities/names/<id>` gives the id match. A teacher who has
  both an `lcnaf_id` and both years, whose record has only plain-string headings, matches by
  `name_dates`. (These pass already: they guard the accepted fix, triage *claude*.)
- **Neon 2.5 part 2, IIIF entries.** An entry of `resources[0].files[0]` that has an `info` link
  is the IIIF service, and is also an image file (`if`, not `elif`), so a record whose only image
  entry is the IIIF one is kept:
  - with a `url`: `file_url` is that `url`; `width` and `height` come from the IIIF `info.json`
    (the entry has no size); `bytes` None; `mime` the entry's `mimetype` (`image/jpeg`), `format`
    `jpeg`; the preview is `<service base>/full/!1600,1600/0/default.jpg`, sized as F-10 fixes;
  - with no `url`: `file_url` is `<service base>/full/max/0/default.jpg` (Neon's fix), the rest
    as above.
  F-10's locked tests still hold: when every plain file has its size, `info.json` is not read
  (so the unsized IIIF entry must not by itself trigger the read, or win the largest-file choice
  by having no size).
- **Ruling 2026-12-10, as changed on 2026-12-12 (Neon R2-10).** `loc.py` calls
  `original_credit` inside `try`/`except ValueError`: an LoC item whose advisory is a CC BY
  licence (classified tier 2, `cc_by`, with no licence link from the LoC) gives a candidate, not
  an exception (B2B's `credits.py` refuses a CC credit without both links). The candidate is
  refused, with a reason naming the credit, `credit` None and no licence fields.

The responses are hand-made (`tests/fixtures/b2d/README.md`): the workspace can't reach loc.gov.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "b2d"


def _helpers():
    name = "b2d_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "b2d_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()


class Teacher:
    def __init__(self, name, aliases, born, died, wikidata_qid, lcnaf_id):
        self.name, self.aliases, self.born, self.died = name, aliases, born, died
        self.wikidata_qid, self.lcnaf_id = wikidata_qid, lcnaf_id


# Both an LoC name id and life years: plain-string headings can match only by name and dates.
FILLMORE = Teacher("Charles Fillmore", [], 1854, 1948, None, "n99900101")

IIIF_ONLY = "9990002001"  # the only image entry is IIIF (info + url)
OBJECT = "9990002002"  # an object heading linking (https) to n99900101; undated title
INFO_NO_URL = "9990002003"  # the only image entry has `info` and no `url`
CC_BY = "9990002004"  # "This image is licensed under CC BY 4.0."
PLAIN = "9990002005"  # plain-string headings only, a sized JPEG

SEARCH = (
    "https://www.loc.gov/photos/?q=Charles Fillmore&fo=json&c=25"
    "&fa=partof:prints and photographs division"
)

IIIF = "https://tile.loc.gov/image-services/iiif/service:pnp:cph:3x99100:"


@pytest.fixture
def loc():
    from portraits.sources import loc

    return loc


@pytest.fixture
def transport():
    return h.Transport()


@pytest.fixture
def client(tmp_path, transport):
    return h.make_client(tmp_path, transport)


def _info_requests(transport) -> list[str]:
    return [u for u in transport.urls() if urlsplit(u).path.endswith("/info.json")]


# --- Neon 2.5 part 1: plain-string and object headings ------------------------------------------


def test_b2d_plain_string_headings_match_by_name_and_dates_for_a_teacher_with_an_id(
    loc, client, transport
):
    """Neon 2.5 part 1: real LoC headings are plain strings; with no id to see, the name and
    dates decide, even for a teacher who has an LoC name id."""
    found = {c.source_id: c for c in loc.loc_candidates(client, FILLMORE)}
    assert PLAIN in found
    c = found[PLAIN]
    assert c.matched_by == "name_dates"
    assert c.matched_to == "Fillmore, Charles, 1854-1948--Portraits"
    assert transport.unexpected == []


def test_b2d_an_object_heading_with_an_https_name_link_still_matches_by_id(loc, client):
    """Neon 2.5 part 1: the object form (`title`, `link`) keeps the id match, on https too."""
    found = {c.source_id: c for c in loc.loc_candidates(client, FILLMORE)}
    c = found[OBJECT]
    assert c.matched_by == "lcnaf_id"
    assert c.matched_to == "n99900101"


# --- Neon 2.5 part 2: IIIF entries are image files ---------------------------------------------


def test_b2d_a_record_whose_only_image_is_a_iiif_entry_with_a_url_is_kept(loc, client, transport):
    """Neon 2.5 part 2: an entry with both `info` and `url` was dropped by `elif`."""
    c = loc.fetch_by_id(client, IIIF_ONLY)
    assert c is not None
    assert c.verdict == "tier1"
    assert c.file_url == IIIF + "3x99101/full/pct:100/0/default.jpg"
    assert (c.width, c.height) == (2400, 3200)  # from info.json
    assert c.bytes is None
    assert (c.mime, c.format) == ("image/jpeg", "jpeg")
    assert c.preview_url == IIIF + "3x99101/full/!1600,1600/0/default.jpg"
    assert (c.preview_width, c.preview_height) == (1200, 1600)
    assert _info_requests(transport) == [IIIF + "3x99101/info.json"]


def test_b2d_the_iiif_only_record_is_also_found_by_the_teacher_search(loc, client):
    """Neon 2.5 part 2: the search keeps the IIIF-only record as a candidate too."""
    ids = [c.source_id for c in loc.loc_candidates(client, FILLMORE)]
    assert IIIF_ONLY in ids


def test_b2d_a_iiif_entry_without_a_url_gives_the_full_max_image(loc, client, transport):
    """Neon 2.5 part 2: an `info` link with no `url` gives `<base>/full/max/0/default.jpg`."""
    c = loc.fetch_by_id(client, INFO_NO_URL)
    assert c is not None
    assert c.verdict == "tier1"
    assert c.file_url == IIIF + "3x99103/full/max/0/default.jpg"
    assert (c.width, c.height) == (3000, 2000)
    assert (c.mime, c.format) == ("image/jpeg", "jpeg")
    assert c.preview_url == IIIF + "3x99103/full/!1600,1600/0/default.jpg"
    assert (c.preview_width, c.preview_height) == (1600, 1067)


# --- Ruling 2026-12-10: a CC-licensed LoC item doesn't raise -----------------------------------


def test_b2d_a_cc_by_loc_item_is_refused_for_its_missing_credit_instead_of_raising(loc, tmp_path):
    """Ruling 2026-12-10, as changed by the ruling of 2026-12-12 (Neon R2-10): the LoC gives no
    licence link, so the CC BY credit can't be made; the candidate still comes back, refused, with
    a reason naming the credit, no credit and no licence fields."""
    search = h.load(SEARCH)
    search["json"]["results"] = [
        {
            "id": f"http://www.loc.gov/item/{CC_BY}/",
            "url": f"https://www.loc.gov/item/{CC_BY}/",
            "title": "Charles Fillmore at his desk",
            "partof": ["prints and photographs division"],
        }
    ]
    transport = h.Transport({SEARCH: {"status": 200, "json": search["json"]}})
    client = h.make_client(tmp_path, transport)
    found = {c.source_id: c for c in loc.loc_candidates(client, FILLMORE)}
    direct = loc.fetch_by_id(client, CC_BY)
    for c in (found[CC_BY], direct):
        assert c is not None
        assert c.verdict == "refused"
        assert isinstance(c.verdict_reason, str) and "credit" in c.verdict_reason.lower()
        assert c.credit is None
        assert (c.licence, c.licence_kind, c.licence_tier) == (None, None, None)
