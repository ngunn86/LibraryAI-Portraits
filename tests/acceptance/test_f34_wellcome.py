"""F-34's checks: Wellcome Collection picture records as candidates (SRC-03, SRC-05, SRC-08, AC-06).

Shapes this file fixes (the card names the module, `wellcome_candidates` and `fetch_by_id`; the
rest is the test author's plainest choice, following F-09's tests where they fix a shape):

- `portraits.sources.wellcome.wellcome_candidates(client, teacher) -> list[FoundCandidate]` and
  `portraits.sources.wellcome.fetch_by_id(client, item_id) -> FoundCandidate | None` (the function
  `SOURCE.fetch_by_id` uses; see test_f34_registry.py). `item_id` is a Wellcome work id (the
  `<id>` of SRC-04's `wellcomecollection.org/works/<id>`).
- `client` is F-06's `HttpClient` (`make_http_client`, here in `live` mode over a transport serving
  the recorded responses; nothing reaches the network). Every request goes through it.
- `teacher` is any object with `name`, `aliases`, `born`, `died`, `wikidata_qid` and `lcnaf_id`
  (F-04's `teachers` columns). A teacher with no `lcnaf_id` and not both `born` and `died` can't
  match by SRC-05, so gets `[]`, with no request.
- `FoundCandidate` is F-09's (in `portraits.sources.registry`), with the attributes F-09's tests
  name, filled from Wellcome like this:
  - `source`: `"wellcome"`; `source_id`: the work's `id`;
  - `item_url`: `https://wellcomecollection.org/works/<id>`;
  - `title`: the work's `title`; `creator`: the first contributor's `agent.label`; `date`: the
    first `production[].dates[].label`; each as text, trimmed, None when absent or blank;
  - the picture is the work's first image (`images[0].id`); a work with no image is left out
    (from `fetch_by_id`: None). Its record, `/catalogue/v2/images/<image id>`, has `locations`;
    the one whose `locationType.id` is `iiif-image` gives the IIIF `info.json` link and the
    `license` (`label`, `url`);
  - `rights_evidence`: F-07's `RightsEvidence(source="wellcome", statements=(license.label,),
    licence_url=license.url or None)`; `statements` is `()` with no licence;
  - `verdict`, `verdict_reason`, `licence`, `licence_kind`, `licence_tier`, `licence_url`, `credit`:
    as in F-09 (F-07's classification; `credit` is F-07's `original_credit` of `source`, `title`,
    `creator`, `date`, `licence`, `licence_kind`, `licence_url`, `item_url`, plus `teacher_name`
    from `wellcome_candidates`; None, like the licence fields, when held or refused);
  - IIIF (Image API 2; the service base is the `info.json` link without `/info.json`):
    `file_url` is `<base>/full/full/0/default.jpg`; `preview_url` is
    `<base>/full/!1600,1600/0/default.jpg`; `width`, `height` are `info.json`'s; `preview_width`
    and `preview_height` are the full size scaled to fit 1,600 x 1,600, never enlarged (the short
    side rounded either way); `mime` `"image/jpeg"`, `format` `"jpeg"`; `bytes` None (nothing is
    downloaded). Held and refused works get no `info.json` request, and their `file_url`,
    `preview_url`, `width`, `height`, `preview_width` and `preview_height` are None;
  - `matched_by`: `"lcnaf_id"` or `"name_dates"` (`"owner_link"` from `fetch_by_id`);
    `matched_to`: the teacher's LoC name id, or the heading's `label` as given (trimmed; a
    trailing full stop may be dropped); None from `fetch_by_id`; `match_evidence`: a non-empty
    string (None allowed from `fetch_by_id`);
  - `raw_record`: the work object as the API gave it, as a dict.
- **Matching (SRC-05).** A work's headings are its `subjects` and each subject's `concepts`, each
  with a `label` and `identifiers`. Contributors (who made the picture) never match, by id or by
  name and dates (conductor's ruling, 2026-12-10, as on the LoC). A work matches when a heading
  has an identifier of type `lc-names` whose value is the teacher's `lcnaf_id` (`lcnaf_id`, which
  wins when both hold), or when a heading's label, as `Surname, Forenames, BBBB-DDDD` (a trailing
  full stop allowed), reordered to `Forenames Surname` and normalised (case, accents,
  punctuation), equals the teacher's name or an alias, with BBBB and DDDD equal to the teacher's
  `born` and `died` (`name_dates`). A heading without both years, a name only in the title, and
  another person's id never match.
- What comes back: every matching work once (found by several searches, still once), refused and
  held ones included, marked by `verdict`, for F-11 to log; they are never candidates. Order is
  not fixed.

The requests, all GETs (matched like F-06's replay: query parameters in any order, decoded);
`tests/fixtures/f34/record.json` lists every one, with `include=identifiers,images,subjects,`
`contributors,production` written as `<INC>`:

1. one search per name, the teacher's `name` then each alias (no repeats):
   `https://api.wellcomecollection.org/catalogue/v2/works?query=<name>&workType=k,q`
   `&include=<INC>&pageSize=100` (the first page only);
2. for each matching work, its image record: `https://api.wellcomecollection.org/catalogue/v2/`
   `images/<image id>` (none for works that don't match);
3. for each tier 1 or tier 2 work, its `info.json` link, as the image record gives it
   (`https://iiif.wellcomecollection.org/image/<iiif id>/info.json`).

`fetch_by_id(client, "<work id>")` reads `https://api.wellcomecollection.org/catalogue/v2/works/`
`<work id>?include=<INC>`, then requests 2 and 3 for it; a 404 gives None.

The responses are hand-made (see `tests/fixtures/f34/README.md`): the workspace couldn't reach
the sources.
"""

from __future__ import annotations

import importlib.util
import inspect
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f34"


def _load_helpers():
    name = "f34_recorded_transport"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "recorded_transport.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_helpers()
Teacher = helpers.Teacher

QUIMBY_ID = "n99034001"
COUE_ID = "n99034002"
QUIMBY = Teacher("Phineas Quimby", ["Phineas Parkhurst Quimby"], 1802, 1866, None, QUIMBY_ID)
COUE = Teacher("Émile Coué", [], 1857, 1926, None, COUE_ID)

Q_ID_SUBJECT = "f34qmb01"  # subject with Quimby's LoC id, PDM
Q_CONTRIB_NAME = "f34qmb02"  # contributor "Quimby, Phineas Parkhurst, 1802-1866.": no match
Q_ALIAS_SUBJECT = "f34qmb09"  # subject "Quimby, Phineas Parkhurst, 1802-1866.", CC BY 4.0
Q_NC = "f34qmb03"  # subject "Quimby, Phineas, 1802-1866", CC BY-NC 4.0
Q_NEAR_MISS = "f34qmb04"  # "Quimby, Phineas, 1835-1901", another person's id
Q_UNDATED = "f34qmb05"  # "Quimby, Phineas Parkhurst"
Q_TITLE_ONLY = "f34qmb06"  # the name only in the title
Q_BIRTH_ONLY = "f34qmb07"  # "Quimby, Phineas Parkhurst, 1802-"
Q_ALIAS_ONLY = "f34qmb08"  # found only by the alias search; CC0; 1200 x 1500
C_CONTRIB_ID = "f34coe01"  # contributor with Coué's LoC id: no match
C_ID_SUBJECT = "f34coe03"  # subject "Coué, Émile, 1857-1926" with Coué's LoC id, CC0
C_NO_ACCENTS = "f34coe02"  # subject "Coue, Emile, 1857-1926", PDM
NO_IMAGE = "f34noimg"
GONE = "f34gone1"

NOT_MATCHING_IMAGES = ("f34im002", "f34im004", "f34im005", "f34im006", "f34im007", "f34im011")

API = "https://api.wellcomecollection.org/catalogue/v2/"
IIIF = "https://iiif.wellcomecollection.org/image/"
HOSTS = {"api.wellcomecollection.org", "iiif.wellcomecollection.org"}

PDM_URL = "https://creativecommons.org/share-your-work/public-domain/pdm/"
CC0_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
BY_URL = "http://creativecommons.org/licenses/by/4.0/"
NC_URL = "https://creativecommons.org/licenses/by-nc/4.0/"


@pytest.fixture
def wellcome():
    from portraits.sources import wellcome

    return wellcome


@pytest.fixture
def transport():
    return helpers.RecordedTransport(FIXTURES)


@pytest.fixture
def client(tmp_path, transport):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f34-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=transport,
        cache_dir=tmp_path / "http-cache",
    )


def _by_id(found) -> dict:
    return {c.source_id: c for c in found}


def _paths(transport) -> list[str]:
    return [urlsplit(u).path for u in transport.urls()]


def _info_requests(transport) -> list[str]:
    return [p for p in _paths(transport) if p.endswith("/info.json")]


def _expected_credit(c, teacher_name=None) -> str:
    from portraits.sources.credits import original_credit

    record = {
        "source": "wellcome",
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


# --- the main example: a subject carrying the teacher's LoC name id ---------------------------


def test_f34_a_record_whose_subject_carries_the_teachers_loc_name_id_becomes_a_tier_1_candidate(
    wellcome, client, transport
):
    c = _by_id(wellcome.wellcome_candidates(client, QUIMBY))[Q_ID_SUBJECT]

    assert c.source == "wellcome"
    assert c.source_id == Q_ID_SUBJECT
    assert c.item_url == "https://wellcomecollection.org/works/f34qmb01"
    # the heading has no dates: only the id makes it a match
    assert c.matched_by == "lcnaf_id"
    assert c.matched_to == QUIMBY_ID
    assert isinstance(c.match_evidence, str) and c.match_evidence.strip()

    # PDM is tier 1, through F-07
    assert c.verdict == "tier1"
    assert (c.licence, c.licence_kind, c.licence_tier) == (
        "Public Domain Mark",
        "public_domain",
        1,
    )
    assert c.licence_url == PDM_URL

    # the record as given, and its credit (SRC-08, SRC-11)
    assert c.title == "Phineas Parkhurst Quimby"
    assert c.creator == "Bowers, Edwin"
    assert c.date == "ca. 1860"
    assert c.credit == _expected_credit(c, QUIMBY.name)
    assert c.credit.startswith(
        "Phineas Parkhurst Quimby, ca. 1860. Bowers, Edwin. Wellcome Collection. "
        "Public Domain Mark."
    )
    assert c.raw_record["id"] == Q_ID_SUBJECT
    assert c.file_url == IIIF + "V9934001/full/full/0/default.jpg"
    assert transport.unmatched == []


# --- matching: the id, and the name with matching dates ---------------------------------------


def test_f34_a_record_whose_subject_carries_the_teachers_loc_name_id_matches_and_so_does_one_with_the_name_and_matching_dates(  # noqa: E501
    wellcome, client
):
    quimby = _by_id(wellcome.wellcome_candidates(client, QUIMBY))
    coue = _by_id(wellcome.wellcome_candidates(client, COUE))

    # the id on a subject; it wins over a matching name and dates (f34coe03 has both)
    assert (quimby[Q_ID_SUBJECT].matched_by, quimby[Q_ID_SUBJECT].matched_to) == (
        "lcnaf_id",
        QUIMBY_ID,
    )
    assert (coue[C_ID_SUBJECT].matched_by, coue[C_ID_SUBJECT].matched_to) == (
        "lcnaf_id",
        COUE_ID,
    )

    # the name (or an alias) with matching dates, on a subject
    cases = [
        (quimby, Q_ALIAS_SUBJECT, "Quimby, Phineas Parkhurst, 1802-1866"),  # the alias
        (quimby, Q_ALIAS_ONLY, "Quimby, Phineas Parkhurst, 1802-1866"),
        (quimby, Q_NC, "Quimby, Phineas, 1802-1866"),  # matched, though refused
        (coue, C_NO_ACCENTS, "Coue, Emile, 1857-1926"),  # accents normalised
    ]
    for found, work_id, heading in cases:
        c = found[work_id]
        assert c.matched_by == "name_dates", work_id
        assert c.matched_to.rstrip(".") == heading, work_id
        assert isinstance(c.match_evidence, str) and c.match_evidence.strip(), work_id


def test_f34_without_the_teachers_id_a_heading_with_the_id_still_matches_by_name_and_dates(
    wellcome, client
):
    no_id = Teacher("Émile Coué", [], 1857, 1926, None, None)
    found = _by_id(wellcome.wellcome_candidates(client, no_id))
    assert set(found) == {C_ID_SUBJECT, C_NO_ACCENTS}
    assert found[C_ID_SUBJECT].matched_by == "name_dates"
    assert found[C_ID_SUBJECT].matched_to.rstrip(".") == "Coué, Émile, 1857-1926"


def test_f34_a_teacher_with_only_an_id_matches_by_the_id_alone(wellcome, client):
    undated = Teacher("Émile Coué", [], None, None, None, COUE_ID)
    found = _by_id(wellcome.wellcome_candidates(client, undated))
    assert set(found) == {C_ID_SUBJECT}
    assert found[C_ID_SUBJECT].matched_by == "lcnaf_id"


def test_f34_a_near_miss_an_undated_heading_a_birth_year_only_and_a_name_only_in_the_title_dont_match(  # noqa: E501
    wellcome, client, transport
):
    found = _by_id(wellcome.wellcome_candidates(client, QUIMBY))
    for work_id in (Q_NEAR_MISS, Q_UNDATED, Q_BIRTH_ONLY, Q_TITLE_ONLY):
        assert work_id not in found, work_id
    # nothing was fetched for them: their image records are traps, never requested
    asked = set(_paths(transport))
    for image_id in NOT_MATCHING_IMAGES:
        assert f"/catalogue/v2/images/{image_id}" not in asked, image_id


def test_f34_a_contributor_carrying_the_teachers_id_or_name_with_dates_doesnt_match(
    wellcome, client, transport
):
    # ruling 2026-12-10: who made the picture isn't who it shows
    quimby = _by_id(wellcome.wellcome_candidates(client, QUIMBY))
    coue = _by_id(wellcome.wellcome_candidates(client, COUE))
    no_id = _by_id(
        wellcome.wellcome_candidates(client, Teacher("Émile Coué", [], 1857, 1926, None, None))
    )
    assert Q_CONTRIB_NAME not in quimby  # name with matching dates, as a contributor
    assert C_CONTRIB_ID not in coue  # the teacher's LoC id, as a contributor
    assert C_CONTRIB_ID not in no_id  # its name and dates, as a contributor
    asked = set(_paths(transport))
    for image_id in ("f34im002", "f34im011"):
        assert f"/catalogue/v2/images/{image_id}" not in asked, image_id


def test_f34_every_match_is_returned_once_and_nothing_else(wellcome, client, transport):
    quimby = wellcome.wellcome_candidates(client, QUIMBY)
    ids = [c.source_id for c in quimby]
    assert len(ids) == len(set(ids))  # f34qmb09 is found by both searches
    assert set(ids) == {Q_ID_SUBJECT, Q_ALIAS_SUBJECT, Q_NC, Q_ALIAS_ONLY}
    assert {c.source_id for c in wellcome.wellcome_candidates(client, COUE)} == {
        C_ID_SUBJECT,
        C_NO_ACCENTS,
    }
    # each name was searched (the alias found f34qmb08), and each only once
    searches = [p for p in _paths(transport) if p == "/catalogue/v2/works"]
    assert len(searches) == 3
    assert transport.unmatched == []


def test_f34_a_teacher_with_no_id_and_no_dates_gets_nothing_and_no_request_is_made(
    wellcome, client, transport
):
    for teacher in (
        Teacher("Phineas Quimby", ["Phineas Parkhurst Quimby"], None, None, None, None),
        Teacher("Phineas Quimby", [], 1802, None, None, None),  # one year isn't enough
    ):
        assert wellcome.wellcome_candidates(client, teacher) == []
    assert transport.requests == []


# --- licences ---------------------------------------------------------------------------------


def test_f34_licences_map_through_f07_pdm_and_cc0_to_tier_1_cc_by_to_tier_2_and_cc_by_nc_is_refused(  # noqa: E501
    wellcome, client
):
    from portraits.sources.licences import RightsEvidence, classify_licence

    found = {
        **_by_id(wellcome.wellcome_candidates(client, QUIMBY)),
        **_by_id(wellcome.wellcome_candidates(client, COUE)),
    }
    expected = {
        Q_ID_SUBJECT: ("Public Domain Mark", PDM_URL, "tier1", "public_domain", 1),
        C_NO_ACCENTS: ("Public Domain Mark", PDM_URL, "tier1", "public_domain", 1),
        Q_ALIAS_ONLY: ("CC0 1.0 Universal", CC0_URL, "tier1", "cc0", 1),
        C_ID_SUBJECT: ("CC0 1.0 Universal", CC0_URL, "tier1", "cc0", 1),
        Q_ALIAS_SUBJECT: (
            "Attribution 4.0 International (CC BY 4.0)",
            BY_URL,
            "tier2",
            "cc_by",
            2,
        ),
        Q_NC: (
            "Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)",
            NC_URL,
            "refused",
            None,
            None,
        ),
    }
    assert set(found) == set(expected)
    for work_id, (label, url, status, kind, tier) in expected.items():
        c = found[work_id]
        evidence = RightsEvidence(source="wellcome", statements=(label,), licence_url=url)
        assert c.rights_evidence == evidence, work_id
        v = classify_licence(evidence)
        assert v.status == status, work_id  # the fixture agrees with F-07
        assert c.verdict == v.status, work_id
        assert c.licence == v.licence, work_id
        assert c.licence_kind == v.licence_kind == kind, work_id
        assert c.licence_tier == v.tier == tier, work_id
        assert c.licence_url == url, work_id
        if tier:
            teacher = QUIMBY if work_id.startswith("f34qmb") else COUE
            assert c.credit == _expected_credit(c, teacher.name), work_id


def test_f34_a_cc_by_nc_record_comes_back_refused_with_f07s_reason(wellcome, client, transport):
    from portraits.sources.licences import RightsEvidence, classify_licence

    c = _by_id(wellcome.wellcome_candidates(client, QUIMBY))[Q_NC]
    expected = classify_licence(
        RightsEvidence(
            source="wellcome",
            statements=("Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)",),
            licence_url=NC_URL,
        )
    )
    assert expected.status == "refused"
    assert c.verdict == "refused"
    assert c.verdict_reason == expected.reason
    # never a candidate: no tier, no licence, no credit, no IIIF links, no info.json fetched
    assert (c.licence, c.licence_kind, c.licence_tier, c.credit) == (None, None, None, None)
    assert (c.file_url, c.preview_url, c.width, c.height) == (None, None, None, None)
    assert "/image/V9934003/info.json" not in _info_requests(transport)
    # its record is kept for the rights log
    assert c.raw_record["id"] == Q_NC
    assert c.item_url == "https://wellcomecollection.org/works/f34qmb03"


# --- IIIF links ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("teacher", "work_id", "iiif_id", "full", "preview"),
    [
        (QUIMBY, Q_ID_SUBJECT, "V9934001", (2400, 3000), (1280, 1600)),
        (QUIMBY, Q_ALIAS_SUBJECT, "V9934009", (4000, 3000), (1600, 1200)),
        (QUIMBY, Q_ALIAS_ONLY, "V9934008", (1200, 1500), (1200, 1500)),  # never enlarged
        (COUE, C_ID_SUBJECT, "V9934013", (3000, 4500), (1067, 1600)),
        (COUE, C_NO_ACCENTS, "V9934012", (2000, 2000), (1600, 1600)),
    ],
)
def test_f34_the_iiif_links_for_the_full_size_and_for_a_preview_at_most_1600_px_are_recorded_with_the_full_width_and_height_from_info_json(  # noqa: E501
    wellcome, client, transport, teacher, work_id, iiif_id, full, preview
):
    c = _by_id(wellcome.wellcome_candidates(client, teacher))[work_id]
    base = IIIF + iiif_id
    assert c.file_url == base + "/full/full/0/default.jpg"
    assert c.preview_url == base + "/full/!1600,1600/0/default.jpg"
    assert (c.width, c.height) == full
    pw, ph = preview
    assert max(c.preview_width, c.preview_height) <= 1600
    assert abs(c.preview_width - pw) <= 1 and abs(c.preview_height - ph) <= 1
    assert c.mime == "image/jpeg"
    assert c.format == "jpeg"
    assert f"/image/{iiif_id}/info.json" in _info_requests(transport)


def test_f34_gathering_downloads_no_image_and_asks_only_wellcomes_hosts(
    wellcome, client, transport
):
    wellcome.wellcome_candidates(client, QUIMBY)
    wellcome.wellcome_candidates(client, COUE)
    assert {urlsplit(u).netloc for u in transport.urls()} <= HOSTS
    assert not [p for p in _paths(transport) if p.endswith("default.jpg")]
    # info.json only for the tier 1 and tier 2 works
    assert sorted(_info_requests(transport)) == sorted(
        f"/image/{v}/info.json"
        for v in ("V9934001", "V9934009", "V9934008", "V9934013", "V9934012")
    )
    assert transport.unmatched == []


# --- fetch_by_id --------------------------------------------------------------------------------


def test_f34_fetch_by_id_reads_one_work_by_its_wellcome_id_with_its_licence_classified(
    wellcome, client, transport
):
    c = wellcome.fetch_by_id(client, C_NO_ACCENTS)
    assert c is not None
    assert c.source == "wellcome"
    assert c.source_id == C_NO_ACCENTS
    assert c.item_url == "https://wellcomecollection.org/works/f34coe02"
    assert c.matched_by == "owner_link"
    assert c.matched_to is None
    assert c.verdict == "tier1"
    assert (c.licence, c.licence_kind, c.licence_tier) == (
        "Public Domain Mark",
        "public_domain",
        1,
    )
    assert c.title == "Émile Coué"
    assert c.creator == "Henri Manuel (Firm)"
    assert c.date == "1925"
    assert c.credit == _expected_credit(c)
    assert c.file_url == IIIF + "V9934012/full/full/0/default.jpg"
    assert (c.width, c.height) == (2000, 2000)
    assert c.raw_record["id"] == C_NO_ACCENTS
    # one work, read by its id: no search
    assert _paths(transport) == [
        "/catalogue/v2/works/f34coe02",
        "/catalogue/v2/images/f34im012",
        "/image/V9934012/info.json",
    ]


def test_f34_fetch_by_id_marks_a_refused_work_refused(wellcome, client, transport):
    c = wellcome.fetch_by_id(client, Q_NC)
    assert c is not None
    assert c.verdict == "refused"
    assert c.verdict_reason
    assert (c.licence_tier, c.credit, c.preview_url) == (None, None, None)
    assert _info_requests(transport) == []


def test_f34_fetch_by_id_gives_none_for_a_missing_work_or_one_with_no_image(
    wellcome, client, transport
):
    assert wellcome.fetch_by_id(client, GONE) is None
    assert wellcome.fetch_by_id(client, NO_IMAGE) is None
    assert not [p for p in _paths(transport) if p.startswith("/catalogue/v2/images/")]
    assert transport.unmatched == []


# --- the client ---------------------------------------------------------------------------------


def test_f34_every_request_goes_through_the_client(wellcome):
    source = inspect.getsource(wellcome)
    for forbidden in ("import httpx", "from httpx", "urllib.request", "import requests", "socket"):
        assert forbidden not in source, forbidden
