"""F-07's checks, part 2: credit lines (SRC-11, D-48).

Shapes fixed here (the card names the functions; the rest is the test author's plainest choice):

- Module `portraits.sources.credits` defines `original_credit(record) -> str` and
  `adaptation_credit(record, file_kind) -> str`. Both are pure.
- `record` is a mapping with the package contract's `source` field names (SRC-08): `source`
  (`commons`, `loc` or `wellcome`), `title`, `creator`, `date`, `licence`, `licence_kind`,
  `licence_url`, `item_url`, and optionally `credit`; plus two optional keys of its own:
  - `teacher_name`: used in place of the title when the title is None or blank;
  - `holder`: "<Holder and collection>". When absent, by source: `loc` gives
    "Library of Congress, Prints & Photographs Division", `commons` "Wikimedia Commons",
    `wellcome` "Wellcome Collection".
- `original_credit` builds "<title or teacher_name>, <date>. <creator, or Photographer unknown>.
  <holder>. <licence>."
  - with no date (None or blank), ", <date>" is left out;
  - a creator of None or blank reads "Photographer unknown";
  - a licence already ending in "." gets no second full stop.
  - For `licence_kind` `cc_by` or `cc_by_sa`, the line goes on after the licence with the source
    link (`item_url`) and the licence link (`licence_url`), as the licences require; their exact
    wording after the base line is the builder's.
- `adaptation_credit(record, file_kind)`, with `file_kind` one of the package contract's file roles:
  - `original` and `original-view`: the original's credit, unchanged;
  - `white-1000`, `white-500`, `bw-1000`, `bw-500`: "Portrait by New Thought Nexus, adapted from:
    <original credit>";
  - `enhanced`: "AI-assisted restoration by New Thought Nexus, adapted from: <original credit>";
  - `mask`: "Cut-out mask by New Thought Nexus, adapted from: <original credit>";
  - any other kind raises `ValueError`.
  The original credit is `record["credit"]` when present and not blank, else
  `original_credit(record)`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from portraits.sources.credits import adaptation_credit, original_credit

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "brain" / "contracts" / "portraits-package.sample.json"

EXAMPLE = (
    "Charles Fillmore, c. 1895. Photographer unknown. Library of Congress, Prints & Photographs "
    "Division. No known restrictions on publication."
)


def loc_record(**changes) -> dict:
    record = {
        "source": "loc",
        "title": "Charles Fillmore",
        "creator": None,
        "date": "c. 1895",
        "licence": "No known restrictions on publication",
        "licence_kind": "no_known_restrictions",
        "licence_url": "https://www.loc.gov/rr/print/res/rights.html",
        "item_url": "https://www.loc.gov/item/2004672143/",
        "holder": "Library of Congress, Prints & Photographs Division",
    }
    record.update(changes)
    return record


def commons_by_sa_record(**changes) -> dict:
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


def test_f07_credit_lines_match_src_11s_example():
    assert original_credit(loc_record()) == EXAMPLE


def test_f07_credit_lines_match_the_package_samples_files():
    """Every file of the contract's first sample portrait gets the credit the sample shows."""
    first = json.loads(SAMPLE.read_text(encoding="utf-8"))["packages"][0]
    source = dict(first["source"])
    assert original_credit(dict(source, credit=None)) == source["credit"]
    for f in first["files"]:
        assert adaptation_credit(source, f["role"]) == f["credit"], f["role"]


def test_f07_adaptation_credits_say_adapted_from_the_original_credit():
    record = loc_record()
    for kind in ("original", "original-view"):
        assert adaptation_credit(record, kind) == EXAMPLE
    for kind in ("white-1000", "white-500", "bw-1000", "bw-500"):
        assert adaptation_credit(record, kind) == (
            "Portrait by New Thought Nexus, adapted from: " + EXAMPLE
        )
    assert adaptation_credit(record, "enhanced") == (
        "AI-assisted restoration by New Thought Nexus, adapted from: " + EXAMPLE
    )
    assert adaptation_credit(record, "mask") == (
        "Cut-out mask by New Thought Nexus, adapted from: " + EXAMPLE
    )


def test_f07_adaptation_credit_uses_the_records_own_credit_when_it_has_one():
    corrected = "Charles Fillmore, 1896. Photographer unknown. Corrected holder. Public domain."
    assert adaptation_credit(loc_record(credit=corrected), "white-1000") == (
        "Portrait by New Thought Nexus, adapted from: " + corrected
    )


def test_f07_an_unknown_file_kind_raises():
    with pytest.raises(ValueError):
        adaptation_credit(loc_record(), "thumbnail")


def test_f07_cc_by_and_cc_by_sa_credits_carry_title_author_source_link_and_licence_link():
    record = commons_by_sa_record()
    line = original_credit(record)
    assert line.startswith(
        "Emma Curtis Hopkins, 1890. J. W. Smith. Wikimedia Commons. CC BY-SA 3.0."
    ), line
    assert record["item_url"] in line
    assert record["licence_url"] in line

    by = commons_by_sa_record(
        licence="CC BY 2.0",
        licence_kind="cc_by",
        licence_url="https://creativecommons.org/licenses/by/2.0",
    )
    by_line = original_credit(by)
    assert by_line.startswith(
        "Emma Curtis Hopkins, 1890. J. W. Smith. Wikimedia Commons. CC BY 2.0."
    ), by_line
    assert by["item_url"] in by_line and by["licence_url"] in by_line
    adapted = adaptation_credit(by, "bw-500")
    assert adapted == "Portrait by New Thought Nexus, adapted from: " + by_line


def test_f07_credit_without_date_creator_or_title_and_a_licence_ending_in_a_full_stop():
    no_date = loc_record(date=None)
    assert original_credit(no_date) == (
        "Charles Fillmore. Photographer unknown. Library of Congress, Prints & Photographs "
        "Division. No known restrictions on publication."
    )
    assert original_credit(loc_record(creator="")) == EXAMPLE
    assert original_credit(loc_record(licence="No known restrictions on publication.")) == EXAMPLE
    untitled = loc_record(title=None, teacher_name="Charles Fillmore")
    assert original_credit(untitled) == EXAMPLE


def test_f07_credit_holder_defaults_by_source():
    record = loc_record()
    del record["holder"]
    assert original_credit(record) == EXAMPLE
    wellcome = {
        "source": "wellcome",
        "title": "Phineas Parkhurst Quimby",
        "creator": None,
        "date": None,
        "licence": "Public Domain Mark",
        "licence_kind": "public_domain",
        "licence_url": "https://creativecommons.org/share-your-work/public-domain/pdm/",
        "item_url": "https://wellcomecollection.org/works/abcd1234",
    }
    assert original_credit(wellcome) == (
        "Phineas Parkhurst Quimby. Photographer unknown. Wellcome Collection. Public Domain Mark."
    )
