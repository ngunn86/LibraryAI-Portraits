"""F-10's checks, part 1: Library of Congress picture records by R3 (SRC-03, SRC-05, SRC-08, AC-06).

Shapes this file fixes (the card names the module, `loc_candidates` and `fetch_by_id`; the
candidate's shape is F-09's `FoundCandidate`; the rest is the test author's plainest choice):

- `portraits.sources.loc.loc_candidates(client, teacher) -> list[FoundCandidate]` and
  `portraits.sources.loc.fetch_by_id(client, item_id) -> FoundCandidate | None` (the function
  `SOURCE.fetch_by_id` uses; see test_f10_registry.py).
- `client` is F-06's `HttpClient` (`make_http_client`, here in `live` mode over a transport serving
  the recorded responses, with a fake clock; nothing reaches the network). Every request goes
  through it, so F-06 paces `www.loc.gov` to one call every 3 seconds (20 a minute).
- `teacher` is any object with `name`, `aliases`, `born`, `died`, `wikidata_qid` and `lcnaf_id`
  (F-04's `teachers` columns). A teacher who has no `lcnaf_id` and not both years can match
  nothing: `[]`, with no request.
- **The requests**, all GETs (matched like F-06's replay: query parameters in any order, decoded);
  `tests/fixtures/f10/record.json` lists every one:
  1. one search per name, the teacher's `name` first, then each alias in order:
     `https://www.loc.gov/photos/?q=<name>&fo=json&c=25&fa=partof:prints and photographs division`
     (first page only). Each result whose `id` is an item link (`http://www.loc.gov/item/<id>/`)
     names an item `<id>`; other results are skipped;
  2. each item named, once (an item found by two searches is read once):
     `https://www.loc.gov/item/<id>/?fo=json`;
  3. only when needed (below), the IIIF `info.json` of the item's image, at the `info` link its
     record gives (on `tile.loc.gov`). No image file and no preview is downloaded (F-11 fetches
     previews).
- **The name headings** are the entries of the item record's `item.subject_headings`. An entry is
  a heading string, or an object `{"title": <heading>, "link": <url>}`. (Contributors are the
  pictures' makers, not their subjects: they are not name headings for matching.)
- **The match (SRC-05):**
  - `lcnaf_id`: a heading object whose `link` is an id.loc.gov name link
    (`http(s)://id.loc.gov/authorities/names/<id>`, optionally ending `.html` or `.json`) with
    `<id>` equal to the teacher's `lcnaf_id`. Dates aren't needed then. `matched_to` is the id.
  - `name_dates`: a heading of the form `<Surname>, <Forenames>, <born>-<died>` (anything after
    `--` and a final full stop ignored), reordered to `<Forenames> <Surname>` and normalised
    (accents removed, case folded, punctuation as spaces, spaces collapsed), equals the teacher's
    name or an alias normalised the same way, and `<born>` and `<died>` equal the teacher's
    `born` and `died` (both must be set). `matched_to` is the heading as given.
  - An id match is taken before a name-and-dates match. Nothing else matches: not the title, not
    a heading without dates or id, not a heading whose dates differ, not another person's id.
  - `match_evidence`: a non-empty string.
- **The candidate** (`FoundCandidate`, from `portraits.sources.registry`, as F-09's tests fix it):
  - `source`: `"loc"`; `source_id`: the item id (`"9990001001"`); `item_url`:
    `https://www.loc.gov/item/<id>/`;
  - `title`, `date`: `item.title`, `item.date` as given; `creator`: `item.contributor_names`
    joined with `"; "`, as given, or None when absent or empty;
  - `rights_evidence`: F-07's `RightsEvidence(source="loc", statements=tuple(item.rights_advisory),
    licence_url=None)`; `verdict`, `verdict_reason`, `licence`, `licence_kind`, `licence_tier`
    from F-07's `classify_licence` exactly as F-09 maps them; `licence_url` None;
  - `credit`: for tiers 1 and 2, F-07's `original_credit` of `source`, `title`, `creator`,
    `date`, `licence`, `licence_kind`, `licence_url`, `item_url` and (from `loc_candidates`)
    `teacher_name`; None when held or refused;
  - `matched_by`, `matched_to`, `match_evidence` as above; from `fetch_by_id`: `"owner_link"`,
    `matched_to` None;
  - `raw_record`: the item answer's JSON, as a dict (it has the key `"item"`).
- **The image (PIP-21):** the record's image files are the entries of `resources[0].files[0]`
  whose `mimetype` starts with `image/` and that have no `info` key; the entry with an `info` key
  names the IIIF service (its `info` link, ending `/info.json`; the service's base is that link
  without `/info.json`).
  - The **largest** file is the one with the most pixels (ties: the larger `size`, then the
    first). A file whose record lacks `width` or `height` takes the full size from the IIIF
    `info.json` (`width`, `height`); `info.json` is read only then, never when every file has its
    size. `file_url`, `width`, `height`, `bytes` (the file's `size`, or None), `mime` and `format`
    (`jpeg`, `tiff`, `png` or `gif`) describe that file. JPEG 2000 masters are never the file
    (Neon 5.8, ruling 2026-12-12): an item with only a JP2 has no usable file.
  - The **preview**: `preview_url` = `<service base>/full/!1600,1600/0/default.jpg`;
    `preview_width`, `preview_height` = the full size scaled to fit inside 1,600 x 1,600 (never
    enlarged), rounded to the nearest pixel.
  - A held or refused record gets no `info.json` request and `preview_url` None.
  - A record with no image file (no resources, or no `image/` file) is left out entirely
    (`fetch_by_id` gives None).
- **What comes back:** every item record that matches, once each, in the order first found,
  **held and refused ones included** (marked by `verdict`, for F-11 to log; never candidates).
- `fetch_by_id(client, item_id)`: `item_id` is a LoC item id (the `<id>` of `loc.gov/item/<id>`
  or `loc.gov/pictures/item/<id>`); it reads request 2 for that item (and 3 when needed). A 404
  gives None.

The responses are hand-made (see `tests/fixtures/f10/README.md`): the workspace couldn't reach
the LoC.
"""

from __future__ import annotations

import importlib.util
import inspect
import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f10"


def _load_helpers():
    name = "f10_recorded_transport"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "recorded_transport.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_helpers()
Teacher = helpers.Teacher

FILLMORE = Teacher(
    "Charles Fillmore", ["Charles Sherlock Fillmore"], 1854, 1948, "Q9900001101", "n99900101"
)
# An undated teacher known by their LoC name id only.
HOPKINS = Teacher("Emma Curtis Hopkins", [], None, None, None, "n99900102")
COUE = Teacher("Emile Coue", [], 1857, 1926, None, None)

A = "9990001001"  # "Fillmore, Charles, 1854-1948": the main example; every file sized
B = "9990001002"  # "Fillmore, Charles, 1800-1860": the near miss
C = "9990001003"  # "Fillmore, Charles": undated
D = "9990001004"  # the name and dates only in the title
E = "9990001005"  # matches, but "Rights status not evaluated"
F = "9990001006"  # "Fillmore, Charles Sherlock, 1854-1948" (the alias); its TIFF lacks a size
H = "9990001011"  # "Hopkins, Emma Curtis" with Hopkins's LoC name id, no dates
I_ = "9990001012"  # "Hopkins, Emma Curtis, 1849-1925" (the teacher has no dates)
J = "9990001013"  # another person's id, and a search link without an id
K = "9990001021"  # "Coué, Émile, 1857-1926"
NO_IMAGE = "9990001099"
MISSING = "9990009999"

ST = "https://tile.loc.gov/storage-services/service/pnp/cph/3x99000/"
MA = "https://tile.loc.gov/storage-services/master/pnp/cph/3x99000/"
IIIF = "https://tile.loc.gov/image-services/iiif/service:pnp:cph:3x99000:"
NKR = "No known restrictions on publication."


@pytest.fixture
def loc():
    from portraits.sources import loc

    return loc


@pytest.fixture
def clock():
    return helpers.FakeClock()


@pytest.fixture
def transport(clock):
    return helpers.RecordedTransport(FIXTURES, clock)


@pytest.fixture
def client(tmp_path, transport, clock):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f10-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=transport,
        clock=clock,
        cache_dir=tmp_path / "http-cache",
    )


def _params(url: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))


def _by_id(found) -> dict:
    return {c.source_id: c for c in found}


def _item_requests(transport) -> list[str]:
    return [u for u in transport.urls() if urlsplit(u).path.startswith("/item/")]


def _info_requests(transport) -> list[str]:
    return [u for u in transport.urls() if urlsplit(u).path.endswith("/info.json")]


def _expected_credit(c, teacher_name=None) -> str:
    from portraits.sources.credits import original_credit

    record = {
        "source": "loc",
        "title": c.title,
        "creator": c.creator,
        "date": c.date,
        "licence": c.licence,
        "licence_kind": c.licence_kind,
        "licence_url": c.licence_url,
        "item_url": c.item_url,
    }
    if teacher_name:
        record["teacher_name"] = teacher_name
    return original_credit(record)


# --- the match (check 1 and the main example) -----------------------------------------------


def test_f10_a_record_headed_with_the_teachers_name_and_matching_dates_matches(
    loc, client, transport
):
    found = loc.loc_candidates(client, FILLMORE)
    c = _by_id(found)[A]

    assert c.source == "loc"
    assert c.source_id == A
    assert c.item_url == f"https://www.loc.gov/item/{A}/"
    assert c.matched_by == "name_dates"
    assert c.matched_to == "Fillmore, Charles, 1854-1948"
    assert isinstance(c.match_evidence, str) and c.match_evidence.strip()

    # the rights advisory, classified by F-07
    assert c.verdict == "tier1"
    assert (c.licence, c.licence_kind, c.licence_tier) == (NKR, "no_known_restrictions", 1)
    assert c.licence_url is None
    assert tuple(c.rights_evidence.statements) == (NKR,)
    assert c.rights_evidence.source == "loc"

    # title, creator and date as given, and the credit (SRC-08, SRC-11)
    assert c.title == "Charles Fillmore, half-length portrait, facing front"
    assert c.creator == "Hartsook, Fred, photographer"
    assert c.date == "1895"
    assert c.credit == _expected_credit(c, FILLMORE.name)
    assert c.credit == (
        "Charles Fillmore, half-length portrait, facing front, 1895. Hartsook, Fred, "
        "photographer. Library of Congress, Prints & Photographs Division. No known "
        "restrictions on publication."
    )
    assert c.raw_record["item"]["id"] == f"http://www.loc.gov/item/{A}/"
    assert transport.unmatched == []


def test_f10_a_heading_matching_an_alias_with_matching_dates_matches(loc, client):
    c = _by_id(loc.loc_candidates(client, FILLMORE))[F]
    assert c.matched_by == "name_dates"
    assert c.matched_to == "Fillmore, Charles Sherlock, 1854-1948"
    assert c.verdict == "tier1"
    assert c.creator is None  # no contributor given: the credit says so
    assert "Photographer unknown." in c.credit
    assert c.credit == _expected_credit(c, FILLMORE.name)


def test_f10_a_heading_with_accents_matches_the_plain_name(loc, client):
    found = loc.loc_candidates(client, COUE)
    assert [c.source_id for c in found] == [K]
    c = found[0]
    assert c.matched_by == "name_dates"
    assert c.matched_to == "Coué, Émile, 1857-1926"
    assert c.verdict == "tier1"
    assert c.credit == _expected_credit(c, COUE.name)


def test_f10_a_record_whose_name_heading_carries_the_teachers_loc_name_id_matches(
    loc, client, transport
):
    found = loc.loc_candidates(client, HOPKINS)
    # H carries the id; I has the name and dates, but this teacher has no dates; J carries
    # another person's id and a link that isn't an id
    assert [c.source_id for c in found] == [H]
    c = found[0]
    assert c.matched_by == "lcnaf_id"
    assert c.matched_to == "n99900102"
    assert isinstance(c.match_evidence, str) and c.match_evidence.strip()
    assert c.verdict == "tier1"
    assert c.creator == "Morrison, W. J., photographer"
    assert c.credit == _expected_credit(c, HOPKINS.name)
    # every result was read, and nothing else was asked
    assert sorted(_item_requests(transport)) == sorted(
        f"https://www.loc.gov/item/{i}/?fo=json" for i in (H, I_, J)
    )
    assert transport.unmatched == []


# --- what doesn't match (check 2 and the failure example) -----------------------------------


def test_f10_a_near_miss_an_undated_heading_and_a_name_only_in_the_title_dont_match(
    loc, client, transport
):
    found = loc.loc_candidates(client, FILLMORE)
    ids = [c.source_id for c in found]
    assert B not in ids  # the same name, other dates (the failure example)
    assert C not in ids  # an undated heading
    assert D not in ids  # the name and dates only in the title
    assert ids == [A, E, F]  # in the order first found; F once, though both searches found it
    # they were read and judged, not skipped by luck
    asked = set(_item_requests(transport))
    for i in (B, C, D):
        assert f"https://www.loc.gov/item/{i}/?fo=json" in asked, i
    assert transport.unmatched == []


def test_f10_each_name_and_alias_is_searched_in_prints_and_photographs_and_each_item_read_once(
    loc, client, transport
):
    loc.loc_candidates(client, FILLMORE)
    searches = [u for u in transport.urls() if urlsplit(u).path == "/photos/"]
    assert [_params(u)["q"] for u in searches] == ["Charles Fillmore", "Charles Sherlock Fillmore"]
    for u in searches:
        p = _params(u)
        assert urlsplit(u).netloc == "www.loc.gov"
        assert p["fo"] == "json"
        assert p["fa"] == "partof:prints and photographs division"
    items = _item_requests(transport)
    assert len(items) == len(set(items)) == 6


def test_f10_a_teacher_with_neither_dates_nor_an_id_gets_nothing_and_no_request_is_made(
    loc, client, transport
):
    assert loc.loc_candidates(client, Teacher("Emma Curtis Hopkins", [], None, None)) == []
    assert loc.loc_candidates(client, Teacher("Charles Fillmore", [], 1854, None)) == []
    assert transport.requests == []


# --- rights (check 3) -------------------------------------------------------------------------


def test_f10_the_rights_advisory_is_classified_by_f07_and_rights_status_not_evaluated_is_refused(
    loc, client, transport
):
    from portraits.sources.licences import RightsEvidence, classify_licence

    found = loc.loc_candidates(client, FILLMORE)
    c = _by_id(found)[E]
    statement = (
        'Rights status not evaluated. For general information see "Copyright and Other '
        'Restrictions..." (http://www.loc.gov/rr/print/195_copr.html)'
    )
    evidence = RightsEvidence(source="loc", statements=(statement,), licence_url=None)
    assert c.rights_evidence == evidence
    expected = classify_licence(evidence)
    assert expected.status == "refused"
    assert c.verdict == "refused"
    assert c.verdict_reason == expected.reason
    assert c.matched_by == "name_dates"  # it matched; its rights refuse it
    # never a candidate: no tier, no licence, no credit, no preview, no info.json read
    assert (c.licence, c.licence_kind, c.licence_tier) == (None, None, None)
    assert c.credit is None
    assert c.preview_url is None
    assert not any("3x99005" in u for u in _info_requests(transport))

    for teacher in (FILLMORE, HOPKINS, COUE):
        for c in loc.loc_candidates(client, teacher):
            v = classify_licence(c.rights_evidence)
            assert c.verdict == v.status, c.source_id
            assert c.licence == v.licence, c.source_id
            assert c.licence_kind == v.licence_kind, c.source_id
            assert c.licence_tier == v.tier, c.source_id


# --- images and previews (check 4) ------------------------------------------------------------


def test_f10_the_largest_image_link_is_chosen_with_its_pixel_size_from_the_record(
    loc, client, transport
):
    c = _by_id(loc.loc_candidates(client, FILLMORE))[A]
    assert c.file_url == MA + "3x99001/3x99001u.tif"
    assert (c.width, c.height, c.bytes) == (4000, 5000, 60001234)
    assert c.mime == "image/tiff"
    assert c.format == "tiff"
    # every file had its size: no info.json was read for it
    assert not any("3x99001" in u for u in _info_requests(transport))

    k = loc.loc_candidates(client, COUE)[0]
    assert k.file_url == MA + "3x99021/3x99021u.tif"
    assert (k.width, k.height, k.bytes) == (2000, 2500, 15000000)

    h = loc.loc_candidates(client, HOPKINS)[0]  # no TIFF: the largest JPEG
    assert h.file_url == ST + "3x99011/3x99011v.jpg"
    assert (h.width, h.height, h.bytes) == (2400, 3000, 900000)
    assert (h.mime, h.format) == ("image/jpeg", "jpeg")


def test_f10_the_pixel_size_comes_from_the_iiif_info_json_when_the_record_lacks_it(
    loc, client, transport
):
    c = _by_id(loc.loc_candidates(client, FILLMORE))[F]
    assert c.file_url == MA + "3x99006/3x99006u.tif"
    assert (c.width, c.height) == (3000, 2400)  # from info.json
    assert c.bytes == 20000000
    assert c.format == "tiff"
    assert _info_requests(transport) == [IIIF + "3x99006/info.json"]


@pytest.mark.parametrize(
    ("teacher", "item", "service", "size"),
    [
        (FILLMORE, A, "3x99001", (1280, 1600)),  # 4000 x 5000
        (FILLMORE, F, "3x99006", (1600, 1280)),  # 3000 x 2400, from info.json
        (HOPKINS, H, "3x99011", (1280, 1600)),  # 2400 x 3000
        (COUE, K, "3x99021", (1280, 1600)),  # 2000 x 2500
    ],
)
def test_f10_a_preview_link_at_most_1600_px_is_recorded(loc, client, teacher, item, service, size):
    c = _by_id(loc.loc_candidates(client, teacher))[item]
    assert c.preview_url == IIIF + service + "/full/!1600,1600/0/default.jpg"
    assert (c.preview_width, c.preview_height) == size
    assert max(c.preview_width, c.preview_height) <= 1600
    assert c.preview_url != c.file_url


def test_f10_gathering_downloads_no_image(loc, client, transport):
    for teacher in (FILLMORE, HOPKINS, COUE):
        loc.loc_candidates(client, teacher)
    for url in transport.urls():
        host, path = urlsplit(url).netloc, urlsplit(url).path
        assert host in ("www.loc.gov", "tile.loc.gov"), url
        if host == "tile.loc.gov":
            assert path.endswith("/info.json"), url
    assert transport.unmatched == []


# --- the client and pacing (check 5) ----------------------------------------------------------


def test_f10_its_requests_go_through_f06s_client_paced_to_20_a_minute(
    loc, client, transport, clock
):
    loc.loc_candidates(client, FILLMORE)
    times = [
        t
        for u, t in zip(transport.urls(), transport.times, strict=True)
        if urlsplit(u).netloc == "www.loc.gov"
    ]
    assert len(times) == 8  # two searches, six items
    gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
    assert all(g >= 3.0 - 1e-6 for g in gaps), gaps
    assert clock.elapsed >= 21.0 - 1e-6  # seven gaps of 3 s, waited on the fake clock


def test_f10_every_request_goes_through_the_client(loc):
    source = inspect.getsource(loc)
    for forbidden in ("import httpx", "from httpx", "urllib.request", "import requests", "socket"):
        assert forbidden not in source, forbidden
    assert "time.sleep" not in source


# --- fetch_by_id (check 6) --------------------------------------------------------------------


def test_f10_fetch_by_id_reads_one_item_by_its_loc_id_with_its_rights_advisory_classified(
    loc, client, transport
):
    c = loc.fetch_by_id(client, A)
    assert c is not None
    assert c.source == "loc"
    assert c.source_id == A
    assert c.matched_by == "owner_link"
    assert c.matched_to is None
    assert c.verdict == "tier1"
    assert (c.licence, c.licence_kind, c.licence_tier) == (NKR, "no_known_restrictions", 1)
    assert c.title == "Charles Fillmore, half-length portrait, facing front"
    assert c.credit == _expected_credit(c)
    assert c.file_url == MA + "3x99001/3x99001u.tif"
    assert (c.width, c.height) == (4000, 5000)
    assert c.preview_url == IIIF + "3x99001/full/!1600,1600/0/default.jpg"
    # one item, read by its id: no search
    assert transport.urls() == [f"https://www.loc.gov/item/{A}/?fo=json"]


def test_f10_fetch_by_id_marks_a_refused_item_refused(loc, client, transport):
    c = loc.fetch_by_id(client, E)
    assert c is not None
    assert c.verdict == "refused"
    assert c.verdict_reason
    assert (c.licence_tier, c.credit, c.preview_url) == (None, None, None)
    assert _info_requests(transport) == []


def test_f10_fetch_by_id_gives_none_for_a_missing_item_or_one_without_an_image(loc, client):
    assert loc.fetch_by_id(client, MISSING) is None
    assert loc.fetch_by_id(client, NO_IMAGE) is None
