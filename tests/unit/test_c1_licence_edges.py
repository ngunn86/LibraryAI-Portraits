"""C1 builder's unit tests: Creative Commons statements pass only in full known forms (SRC-02)."""

from __future__ import annotations

import pytest

from portraits.sources.licences import RightsEvidence, classify_licence


def status(source: str, *statements: str) -> str:
    return classify_licence(RightsEvidence(source=source, statements=statements)).status


@pytest.mark.parametrize(
    "statement",
    [
        "CC BY 4.0 \u24b8 1950 Estate",
        "CC BY 4.0 \uff08c\uff09 Smith",
        "CC BY 4.0 \u0421opyright 1950",
        "CC BY 4.0 copr. 1950",
        "CC BY 3.0 (news use only)",
        "CC BY 4.0 in Germany only",
        "CC BY",
        "CC0 1.0, from a family album",
        "CC BY 4.0. Registered at the Copyright Office",
    ],
)
@pytest.mark.parametrize("source", ["commons", "wellcome"])
def test_c1_unit_cc_with_trailing_or_disguised_text_is_refused(source, statement):
    assert status(source, statement) == "refused"


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        ("CC-BY-SA-4.0", "tier2"),
        ("cc-zero", "tier1"),
        ("CC BY 2.0 fr", "tier2"),
        ("CC BY-SA 3.0 IGO", "tier2"),
        ("CC BY 3.0 Unported", "tier2"),
        ("Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)", "tier2"),
        ("This image is licensed under CC BY 4.0.", "tier2"),
        ("CC0 1.0 Universal Public Domain Dedication", "tier1"),
        ("\uff23\uff23 BY 4.0", "tier2"),
    ],
)
def test_c1_unit_known_cc_forms_pass(statement, expected):
    assert status("commons", statement) == expected


def test_c1_unit_copyright_office_is_allowed_only_in_locs_no_renewal_note():
    nkr = "No known restrictions on publication."
    assert status("loc", nkr, "No renewal in Copyright Office.") == "tier1"
    assert status("loc", nkr, "See the Copyright Office.") == "refused"
