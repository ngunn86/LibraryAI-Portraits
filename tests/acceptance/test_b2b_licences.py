"""B2b's regression tests, part 1: Neon 2.3, the licence classifier and LoC advisories (SRC-02).

Shapes are F-07's (`portraits.sources.licences`: `RightsEvidence`, `classify_licence`,
`LicenceVerdict`) and F-10's (`portraits.sources.loc.fetch_by_id`, `FoundCandidate`); nothing new
is fixed here. The accepted fix (phases-1-4-gemini-triage.md, 2.3):

- **2.3 part 1:** public domain is taken only from an explicit list of safe tokens (`pd`, `pd-us`,
  `pd-old`, `pd-old-70`, `pd-old-100`, `pd-1923`, `pd-us-expired`, `pd-usgov`, `pd-art`,
  `pd-self`, `pdm`, plus the words "public domain" not negated or hedged); any other `PD-*`
  token, a public domain statement hedged or negated after the words in its own clause
  (`not in the US`, `status unknown`), "outside the public domain", and any statement naming
  privacy, publicity or personality rights are refused.
- **2.3 part 2:** LoC's "No known restrictions on publication" followed by LoC's boilerplate link
  ("For information, see 'Copyright and Other Restrictions...' (<url>)") stays tier 1: the word
  "Restrictions" in the link's title is not a restriction. Whatever else follows the phrase still
  goes through the refusal checks ("all rights reserved", privacy or publicity rights).
- **2.3 part 3:** an LoC item's `rights_advisory` entries are conjunctive: if any entry is refused,
  the file is refused (Commons' several `LicenseShortName`s stay alternatives: F-07's dual-licence
  tests still hold).

The LoC item answers in `tests/fixtures/b2b/recorded/` are hand-made (see its README), served by
F-10's `recorded_transport.py`, imported read-only.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

from portraits.sources.licences import RightsEvidence, classify_licence

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
B2B = FIXTURES / "b2b"

NKR = "No known restrictions on publication."
LOC_BOILERPLATE = (
    "No known restrictions on publication. For information, see 'Copyright and Other "
    "Restrictions...' (https://www.loc.gov/rr/print/195_copr.html)"
)
LOC_MAY_BE_RESTRICTED = (
    "May be restricted: Information on reproduction rights available in LC P&P Restrictions "
    "Notebook."
)

BOILERPLATE_ITEM = "9990002001"
CONJUNCTIVE_ITEM = "9990002002"
RESERVED_ITEM = "9990002003"


def ev(source: str, *statements: str) -> RightsEvidence:
    return RightsEvidence(source=source, statements=tuple(statements), licence_url=None)


def assert_refused(verdict, statements) -> None:
    assert verdict.status == "refused", (statements, verdict.status, verdict.licence_kind)
    assert verdict.tier is None
    assert verdict.licence is None
    assert verdict.licence_kind is None
    assert isinstance(verdict.reason, str) and verdict.reason.strip()
    assert tuple(verdict.raw) == tuple(statements)


# --- 2.3 part 1: PD tokens, post-negated and hedged public domain, personality rights ----------


@pytest.mark.parametrize(
    "statement",
    [
        "PD-not-US",
        "PD-unknown",
        "PD-disputed",
        "Public domain status unknown",
        "Public domain in Canada, not in the US",
        "Outside the public domain",
    ],
)
def test_b2b_pd_not_us_unknown_disputed_and_post_negated_public_domain_are_refused(statement):
    """Neon 2.3 (part 1): these all came out tier 1 public domain."""
    assert_refused(classify_licence(ev("commons", statement)), (statement,))


@pytest.mark.parametrize(
    "statement",
    [
        "Public domain; personality rights apply",
        "PD-US, publicity rights may apply",
        "Public domain, subject to privacy rights",
        "Personality rights",
    ],
)
def test_b2b_privacy_publicity_and_personality_rights_are_refused(statement):
    """Neon 2.3 (part 1): a statement naming privacy, publicity or personality rights is refused."""
    assert_refused(classify_licence(ev("commons", statement)), (statement,))


@pytest.mark.parametrize(
    "statement",
    [
        "PD",
        "PD-US",
        "PD-old",
        "PD-old-70",
        "PD-old-100",
        "PD-1923",
        "PD-US-expired",
        "PD-USGov",
        "PD-Art",
        "PD-self",
        "PDM",
        "pd-us",
        "Public domain",
    ],
)
def test_b2b_the_safe_public_domain_tokens_stay_tier_1(statement):
    """Neon 2.3 (part 1): the explicit allowlist of safe PD tokens keeps them tier 1 (a guard for
    the fix, which replaces the broad `^pd` match)."""
    v = classify_licence(ev("commons", statement))
    assert v.status == "tier1", (statement, v.status, v.reason)
    assert v.tier == 1
    assert v.licence_kind == "public_domain"
    assert v.licence == statement


# --- 2.3 part 2: LoC's boilerplate link, and what follows "No known restrictions" -------------


@pytest.mark.parametrize(
    "statement",
    [
        LOC_BOILERPLATE,
        "No known restrictions on publication. For information, see \"Copyright and Other "
        "Restrictions...\" (http://www.loc.gov/rr/print/195_copr.html)",
        "No known restrictions on publication. For information, see \"Copyright and Other "
        "Restrictions...\" http://www.loc.gov/rr/print/195_copr.html",
    ],
)
def test_b2b_loc_no_known_restrictions_with_its_boilerplate_link_is_tier_1(statement):
    """Neon 2.3 (part 2): "Restrictions" in the link's title refused valid tier 1 LoC photos."""
    v = classify_licence(ev("loc", statement))
    assert v.status == "tier1", (v.status, v.reason)
    assert v.tier == 1
    assert v.licence_kind == "no_known_restrictions"
    assert v.licence == statement


@pytest.mark.parametrize(
    "statement",
    [
        "No known restrictions on publication; all rights reserved",
        "No known restrictions on publication. All rights reserved.",
        "No known restrictions on publication; privacy and publicity rights apply.",
        "No known restrictions on publication. In copyright.",
        "No known restrictions on publication. For information, see 'Copyright and Other "
        "Restrictions...' (https://www.loc.gov/rr/print/195_copr.html). All rights reserved.",
    ],
)
def test_b2b_loc_no_known_restrictions_followed_by_a_reservation_is_refused(statement):
    """Neon 2.3 (part 2): the phrase returned tier 1 before any refusal check ran on the rest."""
    assert_refused(classify_licence(ev("loc", statement)), (statement,))


# --- 2.3 part 3: LoC advisories are conjunctive -------------------------------------------------


@pytest.mark.parametrize(
    "second",
    [
        LOC_MAY_BE_RESTRICTED,
        "Rights status not evaluated. For general information see \"Copyright and Other "
        "Restrictions...\" (http://www.loc.gov/rr/print/195_copr.html)",
        "Publication may be restricted. For information see the collection's rights page.",
    ],
)
def test_b2b_loc_advisories_are_conjunctive_any_restricted_entry_refuses(second):
    """Neon 2.3 (part 3): `min()` across LoC's entries kept the open one and dropped the
    restriction; any restricted entry refuses, in either order."""
    assert_refused(classify_licence(ev("loc", NKR, second)), (NKR, second))
    assert_refused(classify_licence(ev("loc", second, NKR)), (second, NKR))


def test_b2b_loc_advisories_all_open_stay_tier_1():
    """Neon 2.3 (part 3): joining LoC's entries doesn't refuse a record whose entries are all
    open."""
    v = classify_licence(ev("loc", NKR, LOC_BOILERPLATE))
    assert v.status == "tier1", (v.status, v.reason)
    assert v.licence_kind == "no_known_restrictions"
    assert tuple(v.raw) == (NKR, LOC_BOILERPLATE)


# --- the same through F-10's LoC source ------------------------------------------------------


def _load_f10_helpers():
    name = "f10_recorded_transport"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "f10" / "recorded_transport.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_f10_helpers()


@pytest.fixture
def client(tmp_path):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    clock = helpers.FakeClock()
    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=b2b-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=helpers.RecordedTransport(B2B, clock),
        clock=clock,
        cache_dir=tmp_path / "http-cache",
    )


def test_b2b_loc_item_with_the_boilerplate_link_is_a_tier_1_candidate_with_a_credit(client):
    """Neon 2.3 (part 2), through `loc.fetch_by_id`: a real-shaped LoC advisory is allowed."""
    from portraits.sources import loc

    c = loc.fetch_by_id(client, BOILERPLATE_ITEM)
    assert c is not None
    assert c.verdict == "tier1", (c.verdict, c.verdict_reason)
    assert (c.licence, c.licence_kind, c.licence_tier) == (
        LOC_BOILERPLATE,
        "no_known_restrictions",
        1,
    )
    assert c.credit


@pytest.mark.parametrize("item_id", [CONJUNCTIVE_ITEM, RESERVED_ITEM])
def test_b2b_loc_item_with_a_restricted_advisory_entry_is_refused(client, item_id):
    """Neon 2.3 (parts 2 and 3), through `loc.fetch_by_id`: a second, restricted advisory entry,
    or "all rights reserved" after the open phrase, refuses the item: no tier, no credit, no
    preview."""
    from portraits.sources import loc

    c = loc.fetch_by_id(client, item_id)
    assert c is not None
    assert c.verdict == "refused", (c.verdict, c.licence_kind)
    assert c.verdict_reason
    assert (c.licence_tier, c.licence_kind, c.credit, c.preview_url) == (None, None, None, None)
