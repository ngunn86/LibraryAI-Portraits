"""F-07's checks, part 1: the licence classifier (SRC-02) and the adaptations' licences (SRC-11).

Shapes fixed here (the card names the functions; the rest is the test author's plainest choice):

- Module `portraits.sources.licences` defines:
  - `RightsEvidence(source, statements, licence_url=None)`: a frozen dataclass.
    - `source`: `"commons"`, `"loc"` or `"wellcome"`;
    - `statements`: a tuple of the rights statements exactly as the source gives them (Commons:
      each `extmetadata.LicenseShortName`, several for a dual-licensed file; LoC: the item's
      `rights_advisory` text; Wellcome: the `license` object's `label`). Empty, or a blank
      string, means no rights were given;
    - `licence_url`: the licence link as given, or None.
  - `classify_licence(evidence: RightsEvidence) -> LicenceVerdict`. Pure: no network, no I/O.
  - `LicenceVerdict` with the attributes:
    - `status`: `"tier1"`, `"tier2"`, `"held"` or `"refused"`;
    - `tier`: `1`, `2`, or None when held or refused;
    - `licence`: the statement it was taken under, exactly as given (stripped of surrounding
      whitespace); for a dual-licensed file, the most open allowed one; None when refused;
    - `licence_kind`: the package contract's word for tier 1 and 2 (`public_domain`, `cc0`,
      `no_known_restrictions`, `cc_by`, `cc_by_sa`); None when refused;
    - `reason`: a non-empty string when held or refused (may be None otherwise);
    - `raw`: a tuple of every statement as given, kept for the rights log, refusals included.
  - Most open first: tier 1, then CC BY, then CC BY-SA 2.0 and later, then held (CC BY-SA 1.0),
    then refused. GFDL with CC BY-SA becomes CC BY-SA.
  - `adaptation_licence(verdict) -> AdaptationLicence`, with the attributes `licence`,
    `licence_kind` and `licence_url` (the contract's `files[]` field names). A held or refused
    verdict raises `ValueError`: nothing is adapted from it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from portraits.sources.licences import RightsEvidence, adaptation_licence, classify_licence

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f07"
TABLE = json.loads((FIXTURES / "rights_strings.json").read_text(encoding="utf-8"))["entries"]


def ev(source: str, *statements: str, url: str | None = None) -> RightsEvidence:
    return RightsEvidence(source=source, statements=tuple(statements), licence_url=url)


def assert_allowed(verdict, tier: int, kind: str) -> None:
    assert verdict.status == f"tier{tier}", (verdict.status, verdict.reason)
    assert verdict.tier == tier
    assert verdict.licence_kind == kind


def assert_refused(verdict, statements) -> None:
    assert verdict.status == "refused", (statements, verdict.status)
    assert verdict.tier is None
    assert verdict.licence is None
    assert verdict.licence_kind is None
    assert isinstance(verdict.reason, str) and verdict.reason.strip()
    assert tuple(verdict.raw) == tuple(statements)


# --- the card's examples ------------------------------------------------------------------


def test_f07_main_example_no_known_restrictions_is_tier_1():
    v = classify_licence(ev("loc", "No known restrictions on publication"))
    assert_allowed(v, 1, "no_known_restrictions")
    assert v.licence == "No known restrictions on publication"


def test_f07_failure_example_cc_by_nc_refused_and_cc_by_sa_1_0_held():
    assert_refused(classify_licence(ev("commons", "CC BY-NC 2.0")), ("CC BY-NC 2.0",))
    held = classify_licence(ev("commons", "CC BY-SA 1.0"))
    assert held.status == "held"
    assert held.tier is None
    assert isinstance(held.reason, str) and held.reason.strip()


# --- one test per check -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "statement", "url", "kind"),
    [
        ("commons", "Public domain", None, "public_domain"),
        ("commons", "PD-US", None, "public_domain"),
        ("commons", "PD-old-70", None, "public_domain"),
        ("commons", "CC0", "https://creativecommons.org/publicdomain/zero/1.0/deed.en", "cc0"),
        ("loc", "No known restrictions on publication.", None, "no_known_restrictions"),
        (
            "wellcome",
            "Public Domain Mark",
            "https://creativecommons.org/share-your-work/public-domain/pdm/",
            "public_domain",
        ),
    ],
)
def test_f07_public_domain_marks_cc0_no_known_restrictions_and_wellcome_pdm_are_tier_1(
    source, statement, url, kind
):
    assert_allowed(classify_licence(ev(source, statement, url=url)), 1, kind)


@pytest.mark.parametrize(
    ("statement", "kind"),
    [
        ("CC BY 1.0", "cc_by"),
        ("CC BY 2.0", "cc_by"),
        ("CC BY 2.5", "cc_by"),
        ("CC BY 3.0", "cc_by"),
        ("CC BY 4.0", "cc_by"),
        ("CC BY-SA 2.0", "cc_by_sa"),
        ("CC BY-SA 2.5", "cc_by_sa"),
        ("CC BY-SA 3.0", "cc_by_sa"),
        ("CC BY-SA 4.0", "cc_by_sa"),
    ],
)
def test_f07_cc_by_in_several_versions_and_cc_by_sa_2_0_and_later_are_tier_2(statement, kind):
    v = classify_licence(ev("commons", statement))
    assert_allowed(v, 2, kind)
    assert v.licence == statement


def test_f07_cc_by_sa_1_0_is_held_with_its_reason_and_never_adapted():
    v = classify_licence(
        ev("commons", "CC BY-SA 1.0", url="https://creativecommons.org/licenses/by-sa/1.0")
    )
    assert v.status == "held"
    assert v.tier is None
    assert isinstance(v.reason, str) and v.reason.strip()
    assert tuple(v.raw) == ("CC BY-SA 1.0",)
    # Held before anything is spent: no adaptation licence can be had for it (SRC-11).
    with pytest.raises(ValueError):
        adaptation_licence(v)
    # GFDL beside it doesn't help: GFDL alone is refused, so the file stays held.
    assert classify_licence(ev("commons", "CC BY-SA 1.0", "GFDL")).status == "held"


@pytest.mark.parametrize(
    ("source", "statements"),
    [
        ("commons", ("CC BY-NC 2.0",)),
        ("commons", ("CC BY-NC-SA 2.0",)),
        ("commons", ("CC BY-NC-ND 3.0",)),
        ("commons", ("CC BY-ND 4.0",)),
        ("wellcome", ("Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)",)),
        ("commons", ("Fair use",)),
        ("commons", ("GFDL",)),
        ("commons", ("GFDL 1.2",)),
        (
            "loc",
            (
                "Rights status not evaluated. For general information see \"Copyright and Other "
                "Restrictions...\" (http://www.loc.gov/rr/print/195_copr.html)",
            ),
        ),
        ("commons", ("",)),
        ("loc", ()),
    ],
)
def test_f07_nc_nd_fair_use_gfdl_alone_rights_not_evaluated_and_blank_are_refused(
    source, statements
):
    assert_refused(classify_licence(ev(source, *statements)), statements)


def test_f07_the_40_or_more_recorded_strings_each_get_their_expected_class():
    assert len(TABLE) >= 40
    wrong = []
    for entry in TABLE:
        evidence = ev(entry["source"], *entry["statements"], url=entry["licence_url"])
        v = classify_licence(evidence)
        got = (v.status, v.licence_kind if v.status in ("tier1", "tier2") else None)
        want = (entry["expected"], entry["licence_kind"])
        if got != want:
            wrong.append((entry["id"], entry["statements"], got, want))
            continue
        assert tuple(v.raw) == tuple(entry["statements"]), entry["id"]
        if v.status in ("tier1", "tier2"):
            assert v.tier == int(v.status[-1]), entry["id"]
            assert v.licence in entry["statements"], entry["id"]
        else:
            assert v.tier is None, entry["id"]
            assert isinstance(v.reason, str) and v.reason.strip(), entry["id"]
    assert not wrong, wrong


@pytest.mark.parametrize(
    ("statements", "licence", "tier", "kind"),
    [
        (("GFDL", "CC BY-SA 3.0"), "CC BY-SA 3.0", 2, "cc_by_sa"),
        (("CC BY-NC 2.0", "CC BY 2.0"), "CC BY 2.0", 2, "cc_by"),
        (("CC BY-SA 4.0", "CC BY 4.0"), "CC BY 4.0", 2, "cc_by"),
        (("CC BY-SA 3.0", "Public domain"), "Public domain", 1, "public_domain"),
        (("CC BY-SA 1.0", "CC BY-SA 2.5"), "CC BY-SA 2.5", 2, "cc_by_sa"),
        (("Some custom licence text", "CC BY 3.0"), "CC BY 3.0", 2, "cc_by"),
    ],
)
def test_f07_a_dual_licensed_file_takes_its_most_open_allowed_licence(
    statements, licence, tier, kind
):
    v = classify_licence(ev("commons", *statements))
    assert_allowed(v, tier, kind)
    assert v.licence == licence
    assert tuple(v.raw) == statements


def test_f07_an_unknown_string_is_refused_and_its_raw_text_kept():
    raw = "Licensed under the uploader's own terms; ask before reuse"
    v = classify_licence(ev("commons", raw))
    assert_refused(v, (raw,))
    assert raw in v.raw
    # Starts like tier 1, but carries a restriction: refused, not tier 1.
    restricted = (
        "No known restrictions on images made by the U.S. Government; "
        "images copied from other sources may be restricted."
    )
    assert_refused(classify_licence(ev("loc", restricted)), (restricted,))
    # Says "Attribution" and "CC BY", but is NC.
    nc = "Attribution-NonCommercial-NoDerivatives 4.0 International (CC BY-NC-ND 4.0)"
    assert_refused(classify_licence(ev("wellcome", nc)), (nc,))


@pytest.mark.parametrize(
    ("source", "statement", "licence", "kind", "url"),
    [
        ("loc", "No known restrictions on publication", "CC0 1.0", "cc0",
         "https://creativecommons.org/publicdomain/zero/1.0/"),
        ("commons", "Public domain", "CC0 1.0", "cc0",
         "https://creativecommons.org/publicdomain/zero/1.0/"),
        ("wellcome", "CC0 1.0 Universal", "CC0 1.0", "cc0",
         "https://creativecommons.org/publicdomain/zero/1.0/"),
        ("commons", "CC BY 2.0", "CC BY 4.0", "cc_by",
         "https://creativecommons.org/licenses/by/4.0/"),
        ("commons", "CC BY-SA 2.0", "CC BY-SA 4.0", "cc_by_sa",
         "https://creativecommons.org/licenses/by-sa/4.0/"),
        ("commons", "CC BY-SA 3.0", "CC BY-SA 4.0", "cc_by_sa",
         "https://creativecommons.org/licenses/by-sa/4.0/"),
    ],
)
def test_f07_adaptation_licences_follow_src_11s_table(source, statement, licence, kind, url):
    a = adaptation_licence(classify_licence(ev(source, statement)))
    assert a.licence == licence
    assert a.licence_kind == kind
    assert a.licence_url == url


def test_f07_a_refused_verdict_has_no_adaptation_licence():
    with pytest.raises(ValueError):
        adaptation_licence(classify_licence(ev("commons", "CC BY-NC 2.0")))
