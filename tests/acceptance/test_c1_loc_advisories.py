"""C1's regression tests, part 2: Neon R2-2, multi-entry LoC `rights_advisory` arrays.

Requirements: SRC-02, SRC-03.

Shapes are F-07's (`portraits.sources.licences`: `RightsEvidence`, `classify_licence`,
`LicenceVerdict`) and F-10's (`portraits.sources.loc.fetch_by_id`, `FoundCandidate`); nothing new
is fixed here. The accepted fix (phases-1-4-round2-triage.md, R2-2): for LoC, when one entry
starts with "No known restrictions on publication", that entry is put first and the entries are
judged joined; the other entries pass only as LoC's allowed pointer (its general rights page, or
a collection's) or its no-renewal note. Boilerplate alone (no phrase) stays refused, and B2b's
conjunctive rule stands: any restricted or unknown entry refuses the file.

`verdict.licence` for a joined record is left open beyond starting with LoC's phrase (the phrase
entry, or the joined string); `verdict.raw` keeps the entries as given, in their order.

The LoC item answers in `tests/fixtures/c1/recorded/` are hand-made in the shape Neon describes
(see its README), served by F-10's `recorded_transport.py`, imported read-only.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

from portraits.sources.licences import RightsEvidence, classify_licence

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
C1 = FIXTURES / "c1"

NKR = "No known restrictions on publication."
LOC_POINTER = (
    "For information, see 'Copyright and Other Restrictions...' "
    "(https://www.loc.gov/rr/print/195_copr.html)"
)
BAIN_POINTER = (
    'For information, see "Bain News Service" (http://www.loc.gov/rr/print/res/274_bain.html)'
)
NO_RENEWAL = "No renewal in Copyright Office."


def ev(*statements: str) -> RightsEvidence:
    return RightsEvidence(source="loc", statements=tuple(statements), licence_url=None)


def assert_tier_1(verdict, statements) -> None:
    assert verdict.status == "tier1", (statements, verdict.status, verdict.reason)
    assert verdict.tier == 1
    assert verdict.licence_kind == "no_known_restrictions"
    assert isinstance(verdict.licence, str)
    assert verdict.licence.startswith("No known restrictions on publication"), verdict.licence
    assert tuple(verdict.raw) == tuple(statements)


def assert_refused(verdict, statements) -> None:
    assert verdict.status == "refused", (statements, verdict.status, verdict.licence_kind)
    assert verdict.tier is None
    assert verdict.licence is None
    assert verdict.licence_kind is None
    assert isinstance(verdict.reason, str) and verdict.reason.strip()
    assert tuple(verdict.raw) == tuple(statements)


# --- R2-2: the phrase and its companions as separate entries --------------------------------


@pytest.mark.parametrize(
    "statements",
    [
        (NKR, LOC_POINTER),
        (NKR, BAIN_POINTER),
        (NKR, NO_RENEWAL),
        (NKR, "No renewal in Copyright office."),
        ("No known restrictions on publication", LOC_POINTER),
        (NKR, LOC_POINTER, NO_RENEWAL),
        (NKR, BAIN_POINTER, NO_RENEWAL),
    ],
)
def test_c1_loc_phrase_with_its_pointer_or_no_renewal_note_as_separate_entries_is_tier_1(
    statements,
):
    """Neon R2-2: each entry was judged alone, so the pointer or the note (no phrase of its own)
    was "a rights statement the classifier can't map" and refused the whole tier 1 photograph."""
    assert_tier_1(classify_licence(ev(*statements)), statements)


@pytest.mark.parametrize(
    "statements",
    [
        (LOC_POINTER, NKR),
        (NO_RENEWAL, NKR),
        (BAIN_POINTER, NO_RENEWAL, NKR),
    ],
)
def test_c1_loc_phrase_after_its_companions_is_put_first_and_stays_tier_1(statements):
    """Neon R2-2: the phrase entry is put first before the entries are joined, whatever order
    LoC gives them in."""
    assert_tier_1(classify_licence(ev(*statements)), statements)


@pytest.mark.parametrize(
    "statements",
    [
        (LOC_POINTER,),
        (BAIN_POINTER,),
        (NO_RENEWAL,),
        (LOC_POINTER, NO_RENEWAL),
        (BAIN_POINTER, LOC_POINTER),
    ],
)
def test_c1_loc_pointer_or_no_renewal_note_without_the_phrase_stays_refused(statements):
    """Neon R2-2 (guard): companions pass only beside the phrase; alone they are refused."""
    assert_refused(classify_licence(ev(*statements)), statements)


@pytest.mark.parametrize(
    "companion",
    [
        "All rights reserved.",
        "In copyright.",
        "Copyrighted by the photographer.",
        "Permission required for commercial use.",
        "Privacy and publicity rights may apply.",
        "Some other note the tool doesn't know.",
        "Publication may be restricted. For information see the collection's rights page.",
    ],
)
def test_c1_loc_joined_entries_with_a_restricting_or_unknown_companion_are_refused(companion):
    """Neon R2-2 (guard): joining the entries lets only the allowed pointer and note through; a
    companion carrying a restriction, or text the tool doesn't know, still refuses the file, in
    either order and beside an allowed companion."""
    for statements in [
        (NKR, companion),
        (companion, NKR),
        (NKR, LOC_POINTER, companion),
        (companion, NO_RENEWAL, NKR),
    ]:
        assert_refused(classify_licence(ev(*statements)), statements)


def test_c1_blank_loc_entries_beside_the_phrase_are_ignored():
    """Neon R2-2: a blank entry is no statement; the phrase and its pointer stay tier 1."""
    statements = (NKR, "", LOC_POINTER)
    assert_tier_1(classify_licence(ev(*statements)), statements)


def test_c1_commons_entries_are_still_alternatives_not_joined():
    """Neon R2-2 (guard): the join is for LoC only; a Commons file's several licences stay
    alternatives (F-07's dual-licence rule), so a pointer-like entry there changes nothing."""
    statements = ("CC BY-NC 2.0", "CC BY 2.0")
    v = classify_licence(RightsEvidence(source="commons", statements=statements))
    assert v.status == "tier2", (v.status, v.reason)
    assert v.licence == "CC BY 2.0"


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
    env_file.write_text("USER_AGENT_CONTACT=c1-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=helpers.RecordedTransport(C1, clock),
        clock=clock,
        cache_dir=tmp_path / "http-cache",
    )


@pytest.mark.parametrize("item_id", ["9990003001", "9990003002", "9990003003", "9990003004"])
def test_c1_loc_item_with_a_multi_entry_rights_advisory_is_a_tier_1_candidate(client, item_id):
    """Neon R2-2, through `loc.fetch_by_id`: real-shaped `rights_advisory` arrays (the phrase,
    then LoC's pointer, a collection pointer or the no-renewal note; or the pointer first) make a
    tier 1 candidate with a credit."""
    from portraits.sources import loc

    c = loc.fetch_by_id(client, item_id)
    assert c is not None
    assert c.verdict == "tier1", (c.verdict, c.verdict_reason)
    assert c.licence_kind == "no_known_restrictions"
    assert c.licence_tier == 1
    assert isinstance(c.licence, str)
    assert c.licence.startswith("No known restrictions on publication"), c.licence
    assert c.credit


def test_c1_loc_item_with_only_the_pointer_is_refused(client):
    """Neon R2-2 (guard), through `loc.fetch_by_id`: the pointer alone stays refused: no tier,
    no credit, no preview."""
    from portraits.sources import loc

    c = loc.fetch_by_id(client, "9990003005")
    assert c is not None
    assert c.verdict == "refused", (c.verdict, c.licence_kind)
    assert c.verdict_reason
    assert (c.licence_tier, c.licence_kind, c.credit, c.preview_url) == (None, None, None, None)
