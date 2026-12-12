"""C1's regression tests, part 1: Neon R2-1, free-text licence statements (SRC-02).

Shapes are F-07's (`portraits.sources.licences`: `RightsEvidence`, `classify_licence`,
`LicenceVerdict`); nothing new is fixed here. The accepted fix (phases-1-4-round2-triage.md, R2-1):

- **R2-1 part 1:** a statement is refused when it says `copyrighted`, `under copyright`, `\u00a9`,
  `permission`, `prohibit...`, `editorial`, `educational`, `trademark` or `patent` anywhere in it,
  in any clause (the clause split no longer hides a neighbouring notice).
- **R2-1 part 2:** free-text "public domain" passes only in known clean forms: plain ("Public
  domain"), the public domain mark ("Public Domain Mark", "Public Domain Mark 1.0"), "in the United
  States", "worldwide", and the safe `PD-*` tokens. Anything else after it (another country, an
  unrecognised trailing note) is refused (*claude*: refusing too much is the safe side).

The guards at the end keep the clean forms tier 1 or tier 2, so the fix can't refuse them.
"""

from __future__ import annotations

import pytest

from portraits.sources.licences import RightsEvidence, classify_licence

NKR = "No known restrictions on publication."
LOC_POINTER = (
    "For information, see 'Copyright and Other Restrictions...' "
    "(https://www.loc.gov/rr/print/195_copr.html)"
)
BAIN_POINTER = (
    'For information, see "Bain News Service" (http://www.loc.gov/rr/print/res/274_bain.html)'
)


def ev(source: str, *statements: str) -> RightsEvidence:
    return RightsEvidence(source=source, statements=tuple(statements), licence_url=None)


def assert_refused(verdict, statements) -> None:
    assert verdict.status == "refused", (statements, verdict.status, verdict.licence_kind)
    assert verdict.tier is None
    assert verdict.licence is None
    assert verdict.licence_kind is None
    assert isinstance(verdict.reason, str) and verdict.reason.strip()
    assert tuple(verdict.raw) == tuple(statements)


def assert_allowed(verdict, statement: str, tier: int, kind: str) -> None:
    assert verdict.status == f"tier{tier}", (statement, verdict.status, verdict.reason)
    assert verdict.tier == tier
    assert verdict.licence_kind == kind
    assert verdict.licence == statement


# --- R2-1: Neon's concrete cases ------------------------------------------------------------


@pytest.mark.parametrize("source", ["commons", "wellcome"])
@pytest.mark.parametrize(
    "statement",
    [
        "Public domain in Canada; copyrighted in the US",
        "Under copyright in the US. Public domain in Europe.",
        "Public domain. Permission required for commercial use.",
        "CC BY 4.0; \u00a9 1950 Estate of Author",
        "CC BY 3.0 (editorial use only)",
        "Public domain in France",
    ],
)
def test_c1_neons_concrete_free_text_cases_are_refused(source, statement):
    """Neon R2-1: each of these came out tier 1 (public_domain) or tier 2 (cc_by)."""
    assert_refused(classify_licence(ev(source, statement)), (statement,))


# --- R2-1 part 1: the refusal words, anywhere in the statement ------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        # beside a CC licence (no public domain allowlist can catch these)
        "CC BY 4.0; copyrighted by the photographer's estate",
        "CC BY 4.0; under copyright in some countries",
        "CC BY 4.0; \u00a9 1950 Estate of Author",
        "\u00a9 Estate of Author. CC BY-SA 3.0",
        "CC BY 4.0; permission needed for publication",
        "CC BY-SA 4.0. Commercial use prohibited.",
        "CC BY 4.0; reproduction prohibits resale",
        "CC BY 3.0 (editorial use only)",
        "CC BY 4.0; for educational use",
        "CC BY 4.0; trademark rights apply",
        "CC BY-SA 3.0; patent rights apply",
        "CC0; trademark rights apply",
        # beside a public domain statement, in a neighbouring clause
        "Public domain; copyrighted in the US",
        "Public domain. Under copyright in Europe.",
        "PD-US; \u00a9 1950 Estate of Author",
        "PD-old-70. Permission required for commercial use.",
        "Public domain; editorial use only",
        "Public domain; trademark rights apply",
    ],
)
def test_c1_copyright_permission_and_use_limits_anywhere_in_a_statement_are_refused(statement):
    """Neon R2-1 (part 1): `copyrighted`, `under copyright`, the copyright sign, `permission`,
    `prohibit...`, `editorial`, `educational`, `trademark` and `patent` refuse the statement,
    whichever clause they sit in."""
    assert_refused(classify_licence(ev("commons", statement)), (statement,))


def test_c1_a_refused_cc_statement_isnt_rescued_by_its_own_dual_licence_rank():
    """Neon R2-1 (part 1): on Commons the most open allowed licence wins; a refused one is not
    allowed, so a file whose only licence carries a copyright notice is refused outright."""
    statements = ("CC BY 4.0; \u00a9 1950 Estate of Author", "CC BY-SA 3.0 (editorial use only)")
    assert_refused(classify_licence(ev("commons", *statements)), statements)


# --- R2-1 part 2: free-text public domain only in known clean forms -------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "Public domain in France",
        "Public domain in Canada",
        "Public domain in Europe",
        "Public domain in the EU",
        "Public domain in Germany",
        "Public domain in the United Kingdom",
        "Public domain in the country of origin",
        "Public domain in Australia",
    ],
)
def test_c1_public_domain_in_another_country_is_refused(statement):
    """Neon R2-1 (part 2): public domain only outside the United States came out tier 1."""
    assert_refused(classify_licence(ev("commons", statement)), (statement,))
    assert_refused(classify_licence(ev("wellcome", statement)), (statement,))


@pytest.mark.parametrize(
    "statement",
    [
        "Public domain (source: family archive)",
        "Public domain, courtesy of the family",
        "Public domain according to the uploader",
        "PD-US, from a family album",
        "PD-old-70 per the uploader's own research",
    ],
)
def test_c1_public_domain_with_unrecognised_trailing_text_is_refused(statement):
    """Neon R2-1 (part 2): free-text public domain passes only in known clean forms; any
    unrecognised text after it is refused (claude: refusing too much is the safe side)."""
    assert_refused(classify_licence(ev("commons", statement)), (statement,))


# --- guards: the clean forms keep passing --------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "Public domain",
        "Public Domain",
        "public domain",
        "Public Domain Mark",
        "Public Domain Mark 1.0",
        "Public domain in the United States",
        "Public domain worldwide",
    ],
)
@pytest.mark.parametrize("source", ["commons", "wellcome"])
def test_c1_clean_public_domain_forms_stay_tier_1(source, statement):
    """Neon R2-1 (guard): the known clean public domain forms stay tier 1."""
    assert_allowed(classify_licence(ev(source, statement)), statement, 1, "public_domain")


@pytest.mark.parametrize(
    "statement",
    [
        "PD",
        "PD-US",
        "PD-old",
        "PD-old-70",
        "PD-old-80",
        "PD-old-100",
        "PD-old-auto",
        "PD-old-auto-expired",
        "PD-1923",
        "PD-US-expired",
        "PD-US-no notice",
        "PD-US-not renewed",
        "PD-USGov",
        "PD-USGov-Military",
        "PD-Art",
        "PD-self",
        "PDM",
    ],
)
def test_c1_the_safe_pd_tokens_stay_tier_1(statement):
    """Neon R2-1 (guard): every safe Commons PD- template name stays tier 1."""
    assert_allowed(classify_licence(ev("commons", statement)), statement, 1, "public_domain")


@pytest.mark.parametrize(
    ("statement", "tier", "kind"),
    [
        ("CC0", 1, "cc0"),
        ("CC0 1.0", 1, "cc0"),
        ("CC0 1.0 Universal", 1, "cc0"),
        ("CC BY 2.0", 2, "cc_by"),
        ("CC BY 4.0", 2, "cc_by"),
        ("CC BY 2.0 fr", 2, "cc_by"),
        ("Attribution 4.0 International (CC BY 4.0)", 2, "cc_by"),
        ("CC BY-SA 3.0", 2, "cc_by_sa"),
        ("CC BY-SA 4.0", 2, "cc_by_sa"),
        ("CC-BY-SA-3.0", 2, "cc_by_sa"),
        ("CC BY-SA 3.0 de", 2, "cc_by_sa"),
    ],
)
def test_c1_plain_cc0_cc_by_and_cc_by_sa_keep_their_tier(statement, tier, kind):
    """Neon R2-1 (guard): the plain Creative Commons forms are untouched by the new words."""
    assert_allowed(classify_licence(ev("commons", statement)), statement, tier, kind)


@pytest.mark.parametrize(
    "statement",
    [
        NKR,
        "No known restrictions on publication",
        f"{NKR} {LOC_POINTER}",
        f"{NKR} {BAIN_POINTER}",
        f"{NKR} No renewal in Copyright Office.",
        f"{NKR} No renewal in Copyright office.",
        f"{NKR} {LOC_POINTER}. No renewal in Copyright Office.",
    ],
)
def test_c1_locs_phrase_alone_or_with_its_pointer_or_no_renewal_note_stays_tier_1(statement):
    """Neon R2-1 (guard): "Copyright" in LoC's pointer title and its no-renewal note is not a
    copyright notice; LoC's phrase in one string, with either, stays tier 1."""
    assert_allowed(classify_licence(ev("loc", statement)), statement, 1, "no_known_restrictions")
