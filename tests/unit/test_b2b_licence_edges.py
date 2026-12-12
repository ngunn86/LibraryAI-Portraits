"""B2B review fixes: the licence strings the reviewer found wrongly accepted, and real Commons
public domain marks that must pass (SRC-02)."""

from __future__ import annotations

import pytest

from portraits.sources.licences import RightsEvidence, classify_licence

NKR = "No known restrictions on publication."


def commons(statement: str) -> str:
    return classify_licence(RightsEvidence(source="commons", statements=(statement,))).status


def loc(statement: str) -> str:
    return classify_licence(RightsEvidence(source="loc", statements=(statement,))).status


@pytest.mark.parametrize(
    "statement",
    [
        "PD not US",
        "PD (not US)",
        "PD‑not‑US",
        "PD–not–US",
        "CC BY 4.0. Not PD",
        "Not public‐domain",
        "Not PDM",
        "PD?",
        "Public domain?",
    ],
)
def test_B2B_unit_negated_pd_and_unicode_dashes_refused(statement):
    assert commons(statement) == "refused"


@pytest.mark.parametrize(
    "rest",
    [
        "Copyrighted 1955; renewed.",
        "Copyright © 1950.",
        "Copyright may be held by the photographer.",
        "Permission required for commercial use.",
        "Copr. 1950 by Harris & Ewing.",
        "c1950 Bain.",
        "Rights reserved.",
        "Rights held by the estate.",
        "Owner retains rights.",
        "Do not reproduce.",
        "Contact the photographer before use.",
        "Licensing fee applies.",
    ],
)
def test_B2B_unit_loc_copyright_or_permission_after_nkr_refused(rest):
    assert loc(f"{NKR} {rest}") == "refused"


def test_B2B_unit_loc_except_clause_after_nkr_refused():
    assert loc("No known restrictions on publication, except in Canada.") == "refused"


@pytest.mark.parametrize(
    "statement",
    [
        NKR,
        "No known restrictions on publication",
        f"{NKR} No renewal in Copyright office.",
        f"{NKR} For information, see 'Copyright and Other Restrictions...' "
        "(https://www.loc.gov/rr/print/195_copr.html)",
        f'{NKR} For information, see "Bain News Service" '
        "(http://www.loc.gov/rr/print/res/274_bain.html)",
    ],
)
def test_B2B_unit_loc_allowed_phrasing_still_tier1(statement):
    assert loc(statement) == "tier1"


@pytest.mark.parametrize(
    "statement",
    [
        "Not CC0",
        "CC0 (not applicable)",
        "CC BY 4.0, not for commercial use",
        "CC BY-SA 2.5 (disputed)",
    ],
)
def test_B2B_unit_hedged_cc_refused(statement):
    assert commons(statement) == "refused"


@pytest.mark.parametrize(
    "statement",
    [
        "PD-US-no notice",
        "PD-US-not renewed",
        "PD-old-80",
        "PD-old-auto-expired",
        "PD-USGov-Military",
        "PD US not renewed",
        "PD‑old‑80",
        "Public domain",
        "PD-US",
        "PDM",
    ],
)
def test_B2B_unit_real_commons_pd_marks_pass(statement):
    assert commons(statement) == "tier1"


@pytest.mark.parametrize(
    ("statement", "status"),
    [("CC0", "tier1"), ("CC BY 4.0", "tier2"), ("CC BY-SA 2.5", "tier2")],
)
def test_B2B_unit_plain_cc_still_passes(statement, status):
    assert commons(statement) == status


def test_B2B_unit_unsafe_template_beside_a_safe_one_still_refused():
    assert commons("PD-US-not renewed PD-not-US") == "refused"
