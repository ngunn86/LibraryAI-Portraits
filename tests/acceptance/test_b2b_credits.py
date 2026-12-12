"""B2b regression tests, part 2: Neon 2.4, CC BY and BY-SA credits need both links (SRC-11, D-48).

Shapes are F-07's (`portraits.sources.credits.original_credit(record)` and
`adaptation_credit(record, file_kind)`); nothing new is fixed here. The accepted fix
(phases-1-4-gemini-triage.md, 2.4): for `licence_kind` `cc_by` or `cc_by_sa`, a record whose
`item_url` or `licence_url` is missing, None or blank raises `ValueError` (the message is the
builder's), instead of a credit line without the link. The sources already catch that
`ValueError` and leave the candidate's credit None, which F-32 refuses. Other licence kinds need
neither link.
"""

from __future__ import annotations

import pytest

from portraits.sources.credits import adaptation_credit, original_credit


def cc_record(**changes) -> dict:
    record = {
        "source": "commons",
        "title": "Emma Curtis Hopkins",
        "creator": "J. W. Smith",
        "date": "1890",
        "licence": "CC BY-SA 3.0",
        "licence_kind": "cc_by_sa",
        "licence_url": "https://creativecommons.org/licenses/by-sa/3.0",
        "item_url": "https://commons.wikimedia.org/wiki/File:Emma_Curtis_Hopkins.jpg",
    }
    record.update(changes)
    return record


KINDS = [
    {"licence": "CC BY-SA 3.0", "licence_kind": "cc_by_sa"},
    {"licence": "CC BY 2.0", "licence_kind": "cc_by",
     "licence_url": "https://creativecommons.org/licenses/by/2.0"},
]


@pytest.mark.parametrize("kind", KINDS, ids=["cc_by_sa", "cc_by"])
@pytest.mark.parametrize(
    "missing",
    [
        {"item_url": None},
        {"item_url": ""},
        {"item_url": "   "},
        {"licence_url": None},
        {"licence_url": ""},
        {"item_url": None, "licence_url": None},
    ],
    ids=["item_none", "item_empty", "item_blank", "licence_none", "licence_empty", "both"],
)
def test_b2b_a_cc_credit_missing_its_source_or_licence_link_raises(kind, missing):
    """Neon 2.4: a CC BY / CC BY-SA credit without `item_url` or `licence_url` came out as an
    incomplete attribution; it raises ValueError."""
    record = cc_record(**kind)
    record.update(missing)
    with pytest.raises(ValueError):
        original_credit(record)


@pytest.mark.parametrize("key", ["item_url", "licence_url"])
def test_b2b_a_cc_credit_missing_a_key_entirely_raises(key):
    """Neon 2.4: a key left out of the record counts as missing."""
    record = cc_record()
    del record[key]
    with pytest.raises(ValueError):
        original_credit(record)


@pytest.mark.parametrize("file_kind", ["original", "white-1000", "enhanced"])
def test_b2b_an_adaptation_credit_of_an_incomplete_cc_record_raises(file_kind):
    """Neon 2.4: with no stored `credit`, an adaptation's credit is built from the record, so it
    raises too."""
    with pytest.raises(ValueError):
        adaptation_credit(cc_record(licence_url=None), file_kind)


def test_b2b_complete_cc_credits_and_link_free_public_domain_credits_still_work():
    """Neon 2.4 (guard): both links present still gives the full line, and a public domain
    credit needs neither link."""
    record = cc_record()
    line = original_credit(record)
    assert record["item_url"] in line and record["licence_url"] in line
    pd = {
        "source": "loc",
        "title": "Charles Fillmore",
        "creator": None,
        "date": "c. 1895",
        "licence": "No known restrictions on publication",
        "licence_kind": "no_known_restrictions",
        "licence_url": None,
        "item_url": None,
    }
    assert original_credit(pd) == (
        "Charles Fillmore, c. 1895. Photographer unknown. Library of Congress, Prints & "
        "Photographs Division. No known restrictions on publication."
    )
