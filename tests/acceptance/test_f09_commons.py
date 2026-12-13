"""F-09's checks, part 1: Commons candidates by R1 (P18) and R2 (depicts) (SRC-03, SRC-08, AC-06).

Shapes this file fixes (the card names the module, the function and `FoundCandidate`; the rest is
the test author's plainest choice):

- `portraits.sources.commons.commons_candidates(client, teacher) -> list[FoundCandidate]` and
  `portraits.sources.commons.fetch_by_id(client, item_id) -> FoundCandidate | None` (the function
  `SOURCE.fetch_by_id` uses; see test_f09_registry.py).
- `client` is F-06's `HttpClient` (`make_http_client`, here in `live` mode over a transport serving
  the recorded responses; nothing reaches the network). Every request goes through it.
- `teacher` is any object with `name`, `aliases`, `born`, `died`, `wikidata_qid` (F-04's
  `teachers` column; the checked Wikidata id, or None) and `lcnaf_id`. A teacher whose
  `wikidata_qid` is None gets `[]`, with no request.
- `FoundCandidate` (defined in `portraits.sources.registry`), with the attributes, named as F-04's
  `candidates` columns and the package contract's `source` record where those have them:
  - `source`: `"commons"`; `source_id`: the Commons title with its namespace, as Commons gives it
    (`"File:Charles Fillmore.jpg"`, spaces, never underscores);
  - `item_url`: imageinfo's `descriptionurl`; `file_url`: imageinfo's `url`;
  - `width`, `height`, `bytes`: imageinfo's `width`, `height`, `size` (the full file);
  - `mime`: imageinfo's `mime`; `format`: `jpeg`, `png`, `tiff`, `gif` or `webp`;
  - `preview_url`, `preview_width`, `preview_height`: see Previews below;
  - `title`, `creator`, `date`: `extmetadata`'s `ObjectName`, `Artist` and `DateTimeOriginal`, as
    text: HTML tags removed, entities unescaped, runs of whitespace as one space, trimmed; None
    when absent or blank;
  - `rights_evidence`: F-07's `RightsEvidence(source="commons", statements=(LicenseShortName,),
    licence_url=LicenseUrl or None)`; `statements` is `()` when `LicenseShortName` is absent;
  - `verdict`: F-07's status for that evidence (`"tier1"`, `"tier2"`, `"held"`, `"refused"`) and
    `verdict_reason`: F-07's reason (None allowed for tiers 1 and 2);
  - `licence`, `licence_kind`, `licence_tier`: F-07's `licence`, `licence_kind`, `tier`
    (a held file keeps F-07's licence and kind, with tier None; a refused file has all three
    None; ruling 2026-12-09); `licence_url`: `LicenseUrl` as given, or None;
  - `credit`: for tiers 1 and 2, F-07's `original_credit` of the record (`source`, `title`,
    `creator`, `date`, `licence`, `licence_kind`, `licence_url`, `item_url`, and `teacher_name`
    from `commons_candidates`, used when the title is None); None when held or refused;
  - `matched_by`: `"wikidata_p18"` (R1) or `"commons_p180"` (R2), `"owner_link"` from
    `fetch_by_id`; `matched_to`: the teacher's Wikidata id (None from `fetch_by_id`);
    `match_evidence`: a non-empty string (None allowed from `fetch_by_id`);
  - `raw_record`: the imageinfo answer's page object for the file, as a dict.
- What comes back: every raster image file matched by R1 or R2, once each, **held and refused
  ones included** (marked by `verdict`, for F-11 to log; they are never candidates). The P18 file
  comes first, as `wikidata_p18` even when it is also tagged as depicting the teacher. Files whose
  `mime` isn't `image/jpeg`, `image/png`, `image/tiff`, `image/gif` or `image/webp` (PDF, DjVu,
  audio, video, SVG) are left out entirely.
- **Previews** (PIP-21; Wikimedia's standard thumbnail widths are 20, 40, 60, 120, 250, 330, 500,
  960, 1280, 1920, 3840: a hypothesis to recheck at the recording): when the file's long side is
  at most 1,600 px, the preview is the file itself (`preview_url == file_url`, the full size).
  Otherwise the preview width is the largest standard width whose thumbnail is at most 1,600 px
  on both sides (so 1280 for most files, 960 for one taller than 1.25 times its width), and
  `preview_url`, `preview_width`, `preview_height` are the `thumburl`, `thumbwidth` and
  `thumbheight` Commons gives for that width. Held and refused files get no preview request and
  `preview_url` None. Nothing is downloaded: no request goes to `upload.wikimedia.org` (F-11
  fetches previews).

The requests, all GETs (matched like F-06's replay: query parameters in any order, decoded);
`tests/fixtures/f09/record.json` lists every one:

1. R1, through F-08's `portraits.sources.wikidata.fetch_person(client, teacher.wikidata_qid)` (its
   requests, as F-08's tests fix them), whose `p18_file` names `File:<p18_file>`;
2. R2: `https://commons.wikimedia.org/w/api.php?action=query&format=json&list=search`
   `&srsearch=haswbstatement:P180=<Q>&srnamespace=6&srlimit=50` (Commons' own search; never the
   query service, never a category);
3. each file's details, one file per request: `https://commons.wikimedia.org/w/api.php?`
   `action=query&format=json&prop=imageinfo&iiprop=url|size|mime|extmetadata&titles=<title>`;
4. each preview needed, one per request: `https://commons.wikimedia.org/w/api.php?`
   `action=query&format=json&prop=imageinfo&iiprop=url&iiurlwidth=<width>&titles=<title>`.

`fetch_by_id(client, "File:<title>")` makes requests 3 and 4 for that file: a missing page or a
file that isn't a raster image gives None; a held or refused file comes back marked so.

The responses are hand-made (see `tests/fixtures/f09/README.md`): the workspace couldn't reach
the sources.
"""

from __future__ import annotations

import importlib.util
import inspect
import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f09"


def _load_helpers():
    name = "f09_recorded_transport"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "recorded_transport.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_helpers()
Teacher = helpers.Teacher

FILLMORE_Q = "Q9900001101"
HOPKINS_Q = "Q9900001102"
FILLMORE = Teacher("Charles Fillmore", ["Charles Sherlock Fillmore"], 1854, 1948, FILLMORE_Q)
HOPKINS = Teacher("Emma Curtis Hopkins", [], 1849, 1925, HOPKINS_Q)

P18 = "File:Charles Fillmore.jpg"
TIF = "File:Charles and Myrtle Fillmore 1890s.tif"
FARM = "File:Charles Fillmore at Unity Farm.jpg"
SMALL = "File:Charles Fillmore small.png"
PDF = "File:Charles Fillmore Christian Healing 1909.pdf"
DJVU = "File:Fillmore lecture 1930.djvu"
OGG = "File:Charles Fillmore voice 1935.ogg"
NC = "File:Charles Fillmore portrait NC.jpg"
BYSA1 = "File:Charles Fillmore 1894 BY-SA-1.jpg"
TOWER = "File:Unity Village tower.jpg"
HOPKINS_P18 = "File:Emma Curtis Hopkins.jpg"
HOPKINS_BLANK = "File:Emma Curtis Hopkins 1888.jpg"

UP = "https://upload.wikimedia.org/wikipedia/commons/"


@pytest.fixture
def commons():
    from portraits.sources import commons

    return commons


@pytest.fixture
def transport():
    return helpers.RecordedTransport(FIXTURES)


@pytest.fixture
def client(tmp_path, transport):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f09-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=transport,
        cache_dir=tmp_path / "http-cache",
    )


def _params(url: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))


def _by_id(found) -> dict:
    return {c.source_id: c for c in found}


def _preview_requests(transport, title: str) -> list[str]:
    return [
        u for u in transport.urls()
        if _params(u).get("titles") == title and "iiurlwidth" in _params(u)
    ]


def _expected_credit(c, teacher_name=None) -> str:
    from portraits.sources.credits import original_credit

    record = {
        "source": "commons",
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


# --- R1: the P18 file (the main example) ----------------------------------------------------


def test_f09_the_p18_file_becomes_a_wikidata_p18_candidate_with_its_licence_author_credit_size_and_file_link(  # noqa: E501
    commons, client, transport
):
    found = commons.commons_candidates(client, FILLMORE)
    assert found, "no candidates"
    c = found[0]  # the P18 file comes first

    assert c.source == "commons"
    assert c.source_id == P18
    assert c.matched_by == "wikidata_p18"
    assert c.matched_to == FILLMORE_Q
    assert isinstance(c.match_evidence, str) and c.match_evidence.strip()

    # licence, classified by F-07
    assert c.verdict == "tier1"
    assert c.licence == "Public domain"
    assert c.licence_kind == "public_domain"
    assert c.licence_tier == 1
    assert c.licence_url is None
    assert tuple(c.rights_evidence.statements) == ("Public domain",)

    # author, title and date as given, without the HTML
    assert c.creator == "Fred Hartsook"
    assert c.title == "Charles Fillmore"
    assert c.date == "c. 1910"

    # credit (SRC-11, through F-07)
    assert c.credit == _expected_credit(c, FILLMORE.name)
    assert c.credit.startswith("Charles Fillmore, c. 1910. Fred Hartsook. Wikimedia Commons.")

    # size and links
    assert (c.width, c.height, c.bytes) == (2400, 3000, 1234567)
    assert c.mime == "image/jpeg"
    assert c.format == "jpeg"
    assert c.file_url == UP + "a/ab/Charles_Fillmore.jpg"
    assert c.item_url == "https://commons.wikimedia.org/wiki/File:Charles_Fillmore.jpg"
    assert c.raw_record["title"] == P18
    assert transport.unmatched == []


def test_f09_a_tier_2_p18_file_carries_its_licence_link_and_credit(commons, client):
    found = commons.commons_candidates(client, HOPKINS)
    c = found[0]
    assert c.source_id == HOPKINS_P18
    assert c.matched_by == "wikidata_p18"
    assert c.matched_to == HOPKINS_Q
    assert c.verdict == "tier2"
    assert (c.licence, c.licence_kind, c.licence_tier) == ("CC BY 2.0", "cc_by", 2)
    assert c.licence_url == "https://creativecommons.org/licenses/by/2.0"
    assert c.creator == "J. W. Smith"
    assert c.credit == _expected_credit(c, HOPKINS.name)


# --- R2: depicts, and the failure example ---------------------------------------------------


def test_f09_each_depicts_tagged_file_becomes_a_commons_p180_candidate(commons, client, transport):
    found = commons.commons_candidates(client, FILLMORE)
    by_id = _by_id(found)

    for title in (TIF, FARM, SMALL):
        c = by_id[title]
        assert c.matched_by == "commons_p180", title
        assert c.matched_to == FILLMORE_Q, title
        assert isinstance(c.match_evidence, str) and c.match_evidence.strip(), title
        assert c.verdict in ("tier1", "tier2"), title
        assert c.credit == _expected_credit(c, FILLMORE.name), title

    tif = by_id[TIF]
    assert (tif.licence, tif.licence_kind, tif.licence_tier) == ("CC BY-SA 3.0", "cc_by_sa", 2)
    assert tif.licence_url == "https://creativecommons.org/licenses/by-sa/3.0"
    assert tif.creator == "Smith & Sons, Kansas City"  # entity unescaped, whitespace joined
    assert tif.date == "1895"  # the <time> element's text
    assert tif.format == "tiff"
    assert (tif.width, tif.height, tif.bytes) == (4000, 3000, 36000512)

    farm = by_id[FARM]
    assert (farm.licence_kind, farm.licence_tier) == ("cc0", 1)
    # no ObjectName: the title is the cleaned file name (Neon 5.13, ruling 2026-12-12), and the
    # credit is built with it
    assert farm.title == "Charles Fillmore at Unity Farm"
    assert farm.credit.startswith(
        "Charles Fillmore at Unity Farm. Unknown author. Wikimedia Commons.")

    assert by_id[SMALL].format == "png"

    # depicts was found with Commons' own search, in the file namespace
    wanted = f"haswbstatement:P180={FILLMORE_Q}"
    searches = [u for u in transport.urls() if _params(u).get("srsearch") == wanted]
    assert searches, "no haswbstatement:P180 search was made"
    assert all(urlsplit(u).netloc == "commons.wikimedia.org" for u in searches)
    assert all(_params(u).get("srnamespace") == "6" for u in searches)


def test_f09_a_file_only_in_the_teachers_category_is_not_a_candidate(commons, client, transport):
    found = commons.commons_candidates(client, FILLMORE)
    assert TOWER not in _by_id(found)
    # the category was never read (its listing is served only as a trap)
    for url in transport.urls():
        params = _params(url)
        assert params.get("list") != "categorymembers", url
        assert "Category:" not in " ".join(params.values()), url
        assert "incategory" not in params.get("srsearch", ""), url
    assert TOWER not in {_params(u).get("titles") for u in transport.urls()}


def test_f09_the_p18_file_tagged_as_depicting_too_comes_back_once_as_wikidata_p18(commons, client):
    found = commons.commons_candidates(client, FILLMORE)
    ids = [c.source_id for c in found]
    assert ids.count(P18) == 1
    assert _by_id(found)[P18].matched_by == "wikidata_p18"
    assert len(ids) == len(set(ids))

    hopkins = commons.commons_candidates(client, HOPKINS)
    assert [c.source_id for c in hopkins].count(HOPKINS_P18) == 1


def test_f09_every_image_found_is_returned_and_nothing_else(commons, client):
    found = commons.commons_candidates(client, FILLMORE)
    assert {c.source_id for c in found} == {P18, TIF, FARM, SMALL, NC, BYSA1}
    assert {c.source_id for c in commons.commons_candidates(client, HOPKINS)} == {
        HOPKINS_P18,
        HOPKINS_BLANK,
    }


# --- non-images -----------------------------------------------------------------------------


def test_f09_non_image_files_pdf_djvu_audio_are_skipped(commons, client):
    found = commons.commons_candidates(client, FILLMORE)
    ids = {c.source_id for c in found}
    for title in (PDF, DJVU, OGG):
        assert title not in ids, title
    assert all(c.mime.startswith("image/") and c.mime != "image/vnd.djvu" for c in found)


# --- previews -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("teacher", "title", "full", "preview"),
    [
        # 2400 x 3000: 1280 wide is 1600 tall
        (FILLMORE, P18, (2400, 3000), (UP + "thumb/a/ab/Charles_Fillmore.jpg/"
                                       "1280px-Charles_Fillmore.jpg", 1280, 1600)),
        # 4000 x 3000 TIFF: the thumbnail link exactly as Commons gives it
        (FILLMORE, TIF, (4000, 3000), (UP + "thumb/c/cd/Charles_and_Myrtle_Fillmore_1890s.tif/"
                                       "lossy-page1-1280px-Charles_and_Myrtle_Fillmore_1890s"
                                       ".tif.jpg", 1280, 960)),
        # 3000 x 4500: 1280 wide would be 1920 tall, so 960
        (FILLMORE, FARM, (3000, 4500), (UP + "thumb/e/ef/Charles_Fillmore_at_Unity_Farm.jpg/"
                                        "960px-Charles_Fillmore_at_Unity_Farm.jpg", 960, 1440)),
        # 1800 x 2400: 1280 wide would be 1707 tall, so 960
        (HOPKINS, HOPKINS_P18, (1800, 2400), (UP + "thumb/7/78/Emma_Curtis_Hopkins.jpg/"
                                              "960px-Emma_Curtis_Hopkins.jpg", 960, 1280)),
    ],
)
def test_f09_each_candidate_records_a_preview_link_at_the_largest_standard_thumbnail_width_not_over_1600_px(  # noqa: E501
    commons, client, transport, teacher, title, full, preview
):
    c = _by_id(commons.commons_candidates(client, teacher))[title]
    url, width, height = preview
    assert (c.preview_url, c.preview_width, c.preview_height) == (url, width, height)
    assert max(c.preview_width, c.preview_height) <= 1600
    # beside the full file link and the full size from imageinfo
    assert (c.width, c.height) == full
    assert c.file_url.startswith(UP) and "/thumb/" not in c.file_url
    assert c.file_url != c.preview_url
    asked = {_params(u)["iiurlwidth"] for u in _preview_requests(transport, title)}
    assert asked == {str(width)}


def test_f09_a_file_already_under_1600_px_is_its_own_preview(commons, client, transport):
    c = _by_id(commons.commons_candidates(client, FILLMORE))[SMALL]
    assert c.preview_url == c.file_url == UP + "1/12/Charles_Fillmore_small.png"
    assert (c.preview_width, c.preview_height) == (c.width, c.height) == (1200, 1500)
    assert _preview_requests(transport, SMALL) == []


def test_f09_gathering_downloads_no_file(commons, client, transport):
    commons.commons_candidates(client, FILLMORE)
    commons.commons_candidates(client, HOPKINS)
    hosts = {urlsplit(u).netloc for u in transport.urls()}
    assert hosts <= {"www.wikidata.org", "commons.wikimedia.org"}
    assert "upload.wikimedia.org" not in hosts


# --- refused and held licences --------------------------------------------------------------


def test_f09_a_file_with_a_refused_licence_comes_back_marked_refused_with_f07s_reason(
    commons, client, transport
):
    from portraits.sources.licences import RightsEvidence, classify_licence

    cases = [
        (FILLMORE, NC, ("CC BY-NC 2.0",), "https://creativecommons.org/licenses/by-nc/2.0"),
        (HOPKINS, HOPKINS_BLANK, (), None),  # no licence given at all
    ]
    for teacher, title, statements, url in cases:
        c = _by_id(commons.commons_candidates(client, teacher))[title]
        evidence = RightsEvidence(source="commons", statements=statements, licence_url=url)
        assert c.rights_evidence == evidence, title
        expected = classify_licence(evidence)
        assert expected.status == "refused", title
        assert c.verdict == "refused", title
        assert c.verdict_reason == expected.reason, title
        # never as a candidate: no tier, no licence, no credit, no preview fetched
        assert (c.licence, c.licence_kind, c.licence_tier) == (None, None, None), title
        assert c.credit is None, title
        assert c.preview_url is None, title
        assert _preview_requests(transport, title) == [], title


def test_f09_a_cc_by_sa_1_0_file_comes_back_held_with_f07s_reason(commons, client, transport):
    from portraits.sources.licences import RightsEvidence, classify_licence

    c = _by_id(commons.commons_candidates(client, FILLMORE))[BYSA1]
    expected = classify_licence(
        RightsEvidence(
            source="commons",
            statements=("CC BY-SA 1.0",),
            licence_url="https://creativecommons.org/licenses/by-sa/1.0",
        )
    )
    assert c.verdict == "held" == expected.status
    assert c.verdict_reason == expected.reason
    assert c.licence_tier is None
    assert c.credit is None
    assert c.preview_url is None
    assert _preview_requests(transport, BYSA1) == []


def test_f09_every_licence_is_classified_by_f07(commons, client):
    from portraits.sources.licences import classify_licence

    for teacher in (FILLMORE, HOPKINS):
        for c in commons.commons_candidates(client, teacher):
            v = classify_licence(c.rights_evidence)
            assert c.verdict == v.status, c.source_id
            assert c.licence == v.licence, c.source_id
            assert c.licence_kind == v.licence_kind, c.source_id
            assert c.licence_tier == v.tier, c.source_id


# --- fetch_by_id ----------------------------------------------------------------------------


def test_f09_commons_fetch_by_id_reads_one_file_by_its_title_with_its_licence_classified(
    commons, client, transport
):
    c = commons.fetch_by_id(client, TIF)
    assert c is not None
    assert c.source == "commons"
    assert c.source_id == TIF
    assert c.matched_by == "owner_link"
    assert c.matched_to is None
    assert c.verdict == "tier2"
    assert (c.licence, c.licence_kind, c.licence_tier) == ("CC BY-SA 3.0", "cc_by_sa", 2)
    assert c.title == "Charles and Myrtle Fillmore"
    assert c.creator == "Smith & Sons, Kansas City"
    assert c.credit == _expected_credit(c)
    assert (c.width, c.height, c.bytes) == (4000, 3000, 36000512)
    assert c.file_url == UP + "c/cd/Charles_and_Myrtle_Fillmore_1890s.tif"
    assert (c.preview_width, c.preview_height) == (1280, 960)
    # one file, read by its title: no Wikidata item, no search
    hosts = {urlsplit(u).netloc for u in transport.urls()}
    assert hosts == {"commons.wikimedia.org"}
    assert {_params(u).get("titles") for u in transport.urls()} == {TIF}
    assert not any("srsearch" in _params(u) for u in transport.urls())


def test_f09_fetch_by_id_marks_a_refused_file_refused(commons, client):
    c = commons.fetch_by_id(client, NC)
    assert c is not None
    assert c.verdict == "refused"
    assert c.verdict_reason
    assert c.licence_tier is None
    assert c.credit is None


def test_f09_fetch_by_id_gives_none_for_a_missing_file_or_a_non_image(commons, client):
    assert commons.fetch_by_id(client, "File:No such portrait.jpg") is None
    assert commons.fetch_by_id(client, PDF) is None
    assert commons.fetch_by_id(client, OGG) is None


# --- no id, and the client ------------------------------------------------------------------


def test_f09_a_teacher_without_a_wikidata_id_gets_nothing_and_no_request_is_made(
    commons, client, transport
):
    teacher = Teacher("Charles Fillmore", [], 1854, 1948, None, "n80000101")
    assert commons.commons_candidates(client, teacher) == []
    assert transport.requests == []


def test_f09_every_request_goes_through_the_client(commons):
    source = inspect.getsource(commons)
    for forbidden in ("import httpx", "from httpx", "urllib.request", "import requests", "socket"):
        assert forbidden not in source, forbidden
    lowered = source.lower()
    assert "sparql" not in lowered
    assert "query.wikidata.org" not in lowered
    assert "commons-query" not in lowered
