"""F-07 builder's unit tests: edge cases the acceptance tests don't pin down."""

from __future__ import annotations

import pytest

from portraits.sources.credits import adaptation_credit, original_credit
from portraits.sources.licences import RightsEvidence, classify_licence


def ev(*statements: str) -> RightsEvidence:
    return RightsEvidence(source="commons", statements=tuple(statements))


def test_f07_unit_refusal_reason_names_every_statement():
    v = classify_licence(ev("CC BY-NC 2.0", "GFDL"))
    assert v.status == "refused"
    assert "CC BY-NC 2.0" in v.reason and "GFDL" in v.reason


def test_f07_unit_held_keeps_its_licence_text_for_the_rights_log():
    v = classify_licence(ev("  CC BY-SA 1.0  "))
    assert v.status == "held"
    assert v.licence == "CC BY-SA 1.0"
    assert v.raw == ("  CC BY-SA 1.0  ",)


def test_f07_unit_wellcome_by_sa_label_and_unversioned_by_sa():
    label = "Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)"
    assert classify_licence(ev(label)).licence_kind == "cc_by_sa"
    assert classify_licence(ev("CC BY-SA")).status == "refused"


@pytest.mark.parametrize(
    "statement",
    [
        "Not public domain",
        "This work is not in the public domain",
        "NOT PD: not public-domain",
        "This work isn't in the public domain",
        "This work isn\u2019t in the public domain",
        "Non-public domain",
        "Never in the public domain",
        "No longer in the public domain",
        "Wasn't in the public domain",
        "Hasn't entered the public domain",
        "Doesn't qualify as public domain",
        "Doesn\u2019t qualify as public domain",
        "Isn t in the public domain",
        "Cannot be considered public domain",
        "Neither public domain nor CC",
        "This work is not in the U.S. public domain",
        "May be public domain",
        "Might be public domain",
        "Possibly public domain",
        "Probably public domain",
        "Unlikely to be public domain",
        "Public domain: no",
    ],
)
def test_f07_unit_a_negated_public_domain_statement_is_refused(statement):
    v = classify_licence(ev(statement))
    assert v.status == "refused"
    assert v.reason


@pytest.mark.parametrize(
    "statement",
    ["Public domain; copyright not renewed", "Public domain. Not renewed.", "Public domain"],
)
def test_f07_unit_a_negation_after_public_domain_stays_tier_1(statement):
    assert classify_licence(ev(statement)).status == "tier1"


def test_f07_unit_tie_keeps_the_first_statement():
    v = classify_licence(ev("PD-US", "CC0"))
    assert v.licence == "PD-US"


def test_f07_unit_credit_needs_a_name_and_a_licence():
    base = {"source": "loc", "title": "", "licence": "Public domain"}
    with pytest.raises(ValueError):
        original_credit(base)
    with pytest.raises(ValueError):
        original_credit({"source": "loc", "title": "X", "licence": " "})


def test_f07_unit_creator_ending_in_a_full_stop_gets_no_second_one():
    record = {
        "source": "commons",
        "title": "A",
        "creator": "Smith & Co.",
        "date": None,
        "licence": "Public domain",
        "licence_kind": "public_domain",
    }
    assert original_credit(record) == "A. Smith & Co. Wikimedia Commons. Public domain."
    assert adaptation_credit(dict(record, credit="  "), "mask").endswith(
        "adapted from: A. Smith & Co. Wikimedia Commons. Public domain."
    )
