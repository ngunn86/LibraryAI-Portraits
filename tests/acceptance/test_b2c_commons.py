"""Batch B2C, Neon 2.2 (Commons part): `redirects=1` on Commons' imageinfo requests, and files
Commons marks `NonFree` or restricted are refused (SRC-02, SRC-03, PIP-21).

Shapes this file fixes (the rest stays as F-09's tests fix it):

- Every `prop=imageinfo` request `portraits.sources.commons` makes (a file's details and its
  preview) carries `redirects=1`, besides F-09's parameters. Nothing else changes in them.
- A P18 value naming a renamed (redirected) `File:` title yields its candidate: `source_id` is
  the title MediaWiki redirects to (the page's own title), `matched_by` `"wikidata_p18"`; the
  preview request is made for that title. The same file found again by depicts under its own
  title comes back once, as `wikidata_p18`. `fetch_by_id` follows a redirect the same way.
- A file whose `extmetadata.NonFree.value` is `"true"` (any case), or whose
  `extmetadata.Restrictions.value` is non-empty after trimming, comes back with `verdict`
  `"refused"`, a non-empty `verdict_reason` (its wording is the builder's), `licence`,
  `licence_kind`, `licence_tier` and `credit` None, `preview_url` None and no preview request,
  whatever its `LicenseShortName` says. `NonFree` `"false"` and an empty `Restrictions` refuse
  nothing.
- A preview's link is taken as Commons gives it; here it's on `thumb.wikimedia.org` (the host is
  added to the allowlist by batch B2a; this module downloads nothing).

The responses are hand-made (`tests/fixtures/b2c/README.md`), served by F-09's
`RecordedTransport`, imported read-only.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
B2C = FIXTURES / "b2c"


def _load_helpers():
    name = "f09_recorded_transport"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "f09" / "recorded_transport.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_helpers()
Teacher = helpers.Teacher

FILLMORE_Q = "Q9900002101"
FILLMORE = Teacher("Charles Fillmore", [], 1854, 1948, FILLMORE_Q)
OLD = "File:Fillmore old name.jpg"
NEW = "File:Charles Fillmore 1920.jpg"
NONFREE = "File:Fillmore NonFree.jpg"
PERSONALITY = "File:Fillmore personality.jpg"
CLEAN = "File:Fillmore clean.jpg"
THUMB = ("https://thumb.wikimedia.org/wikipedia/commons/3/3c/Charles_Fillmore_1920.jpg/"
         "1280px-Charles_Fillmore_1920.jpg")


@pytest.fixture
def commons():
    from portraits.sources import commons

    return commons


@pytest.fixture
def transport():
    return helpers.RecordedTransport(B2C)


@pytest.fixture
def client(tmp_path, transport):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=b2c-tests@example.invalid\n", encoding="utf-8")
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


def _imageinfo_requests(transport) -> list[dict[str, str]]:
    return [_params(u) for u in transport.urls() if _params(u).get("prop") == "imageinfo"]


def _by_id(found) -> dict:
    return {c.source_id: c for c in found}


# --- redirects=1 ----------------------------------------------------------------------------


def test_b2c_every_imageinfo_request_passes_redirects_1(commons, client, transport):
    """Neon 2.2 (redirects): file page and preview requests both pass redirects=1."""
    commons.commons_candidates(client, FILLMORE)
    asked = _imageinfo_requests(transport)
    details = [p for p in asked if "iiurlwidth" not in p]
    previews = [p for p in asked if "iiurlwidth" in p]
    assert details, "no file page was asked for"
    assert previews, "no preview was asked for"
    for p in asked:
        assert p.get("redirects") == "1", p
    assert transport.unmatched == []


def test_b2c_a_redirected_p18_title_still_yields_its_candidate(commons, client, transport):
    """Neon 2.2 (redirects): a P18 value naming a renamed File: title yields its candidate,
    under the title it redirects to, with its preview, once."""
    found = commons.commons_candidates(client, FILLMORE)
    by_id = _by_id(found)
    assert NEW in by_id, f"the redirected P18 file was dropped: {sorted(by_id)}"
    c = found[0]
    assert c.source_id == NEW
    assert c.matched_by == "wikidata_p18"
    assert c.matched_to == FILLMORE_Q
    assert c.verdict == "tier1"
    assert (c.width, c.height) == (2400, 3000)
    assert (c.preview_url, c.preview_width, c.preview_height) == (THUMB, 1280, 1600)
    # also tagged as depicting under its own title: still once, as the P18 file
    assert [f.source_id for f in found].count(NEW) == 1
    assert OLD not in by_id
    # the preview was asked for the file's own title
    previews = [p for p in _imageinfo_requests(transport) if "iiurlwidth" in p]
    assert [p["titles"] for p in previews] == [NEW]


def test_b2c_fetch_by_id_follows_a_redirected_title(commons, client, transport):
    """Neon 2.2 (redirects): the owner's link to a renamed file still yields the file."""
    c = commons.fetch_by_id(client, OLD)
    assert c is not None
    assert c.source_id == NEW
    assert c.matched_by == "owner_link"
    assert all(p.get("redirects") == "1" for p in _imageinfo_requests(transport))


# --- NonFree and Restrictions ---------------------------------------------------------------


def _assert_refused(c, transport, title):
    assert c.verdict == "refused", (title, c.verdict)
    assert isinstance(c.verdict_reason, str) and c.verdict_reason.strip(), title
    assert (c.licence, c.licence_kind, c.licence_tier) == (None, None, None), title
    assert c.credit is None, title
    assert c.preview_url is None, title
    previews = [p for p in _imageinfo_requests(transport)
                if "iiurlwidth" in p and p.get("titles") == title]
    assert previews == [], title


def test_b2c_a_file_commons_marks_nonfree_is_refused(commons, client, transport):
    """Neon 2.2 (NonFree): extmetadata NonFree "true" refuses the file, though its short name
    says Public domain."""
    c = _by_id(commons.commons_candidates(client, FILLMORE))[NONFREE]
    assert tuple(c.rights_evidence.statements)[:1] == ("Public domain",)
    _assert_refused(c, transport, NONFREE)


def test_b2c_a_file_with_any_restrictions_is_refused(commons, client, transport):
    """Neon 2.2 (Restrictions): a non-empty extmetadata Restrictions (here "personality") refuses
    the file, though its licence is CC BY 4.0."""
    c = _by_id(commons.commons_candidates(client, FILLMORE))[PERSONALITY]
    _assert_refused(c, transport, PERSONALITY)


def test_b2c_fetch_by_id_refuses_a_restricted_file_too(commons, client, transport):
    """Neon 2.2 (NonFree, Restrictions): the owner's link gets the same refusal."""
    for title in (NONFREE, PERSONALITY):
        c = commons.fetch_by_id(client, title)
        assert c is not None, title
        _assert_refused(c, transport, title)


def test_b2c_nonfree_false_and_empty_restrictions_refuse_nothing(commons, client):
    """Neon 2.2 (NonFree, Restrictions): the guard against over-refusal, with the redirected
    P18 file and the restricted files beside it in the same run."""
    found = _by_id(commons.commons_candidates(client, FILLMORE))
    assert {NEW, NONFREE, PERSONALITY, CLEAN} <= set(found)
    clean = found[CLEAN]
    assert clean.verdict == "tier1"
    assert (clean.licence_kind, clean.licence_tier) == ("public_domain", 1)
    assert clean.credit
    assert found[NONFREE].verdict == "refused"
    assert found[PERSONALITY].verdict == "refused"
