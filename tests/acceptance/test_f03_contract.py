"""F-03 acceptance tests: the delivery contracts in code (OUT-10, AC-02).

Shapes fixed here (from the card, and where the card is silent, the plainest choice):

- `portraits.delivery.contract.check_against_contract(kind: str, doc: dict) -> list[str]`
  - `kind` is one of "manifest", "answer", "outbox", "error"; any other kind raises
    `ValueError` whose message names the kind (chosen here: the card is silent).
  - Returns a list of problem strings; `[]` means valid. Each problem is a non-empty `str`
    that names the field (its path, e.g. "contract", "files/2/licence", "refused_reason")
    or the cross-field rule broken.
  - Its verdict (valid or not) is the same as `brain/contracts/check_contracts.py`'s
    `problems(kind, doc)` for every sample and every payload in that file's `REFUSED`,
    which these tests load from the file itself (`tests/fixtures/f03/cases.py`).
  - It never changes the document it is given.
  - Each schema is compiled once: across many calls, `jsonschema.Draft202012Validator` is
    constructed afresh (not as one of jsonschema's own descents into a sub-schema, which
    pass a resolver) at most once per kind, and not at all once every kind was checked.
- `src/portraits/contracts/` holds byte-for-byte copies of the four files in
  `brain/contracts/` (`portraits-package.schema.json`, `portraits-package.sample.json`,
  `portraits-outbox.schema.json`, `portraits-outbox.sample.json`), readable as package data
  via `importlib.resources.files("portraits.contracts")`.
"""

from __future__ import annotations

import copy
import importlib.resources
import importlib.util
from pathlib import Path

import jsonschema
import pytest

_CASES_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "f03" / "cases.py"
_spec = importlib.util.spec_from_file_location("f03_cases", _CASES_PATH)
cases = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cases)

CC = cases.load_check_contracts()
REFUSED = CC["REFUSED"]
SAMPLES = cases.contract_samples(CC)


def _check():
    from portraits.delivery.contract import check_against_contract

    return check_against_contract


# ---- blocking: every sample validates ------------------------------------------------------------


def test_f03_every_sample_validates_with_check_against_contract():
    check = _check()
    samples_counted, refused_counted, fails = cases.reported_counts()
    assert fails == 0, "check_contracts.py itself fails: a contract error, not the build's"
    assert len(SAMPLES) == samples_counted
    assert len(REFUSED) == refused_counted
    for kind, name, doc in SAMPLES:
        assert CC["problems"](kind, doc) == [], f"the oracle refuses its own sample {name}"
        assert check(kind, copy.deepcopy(doc)) == [], f"sample {name} ({kind}) was refused"


def test_f03_every_outbox_item_kind_validates_on_its_own_page():
    check = _check()
    outbox = CC["OUTBOX_SAMPLE"]
    kinds_enum = set(CC["OUTBOX_SCHEMA"]["$defs"]["item"]["properties"]["kind"]["enum"])
    assert {i["kind"] for i in outbox["items"]} == kinds_enum
    for item in outbox["items"]:
        one = CC["page"](copy.deepcopy(item))
        assert CC["problems"]("outbox", one) == []
        assert check("outbox", one) == [], f"a page of one {item['kind']} item was refused"


# ---- blocking: every refused payload is refused --------------------------------------------------


@pytest.mark.parametrize("name", list(REFUSED))
def test_f03_every_refused_payload_is_refused_under_its_own_kind(name):
    check = _check()
    kind, doc = REFUSED[name]
    before = copy.deepcopy(doc)
    found = check(kind, doc)
    assert doc == before, "check_against_contract changed the document it was given"
    assert isinstance(found, list) and found, f"{name!r} should be refused as a {kind}"
    assert all(isinstance(p, str) and p.strip() for p in found)


# The card's named refusals, each with a word its problems must contain (the field or the rule).
NAMED = {
    "wrong contract string": ("contract",),
    "manifest with an unknown field": ("email",),
    "package name of another portrait": ("package",),
    "supersedes another portrait's package": ("supersedes",),
    "a v1 that supersedes": ("supersedes",),
    "an adaptation credit that drops the original's": ("credit", "white-1000.png", "adapted from"),
    "refused without a reason": ("refused_reason",),
    "a file without its licence": ("licence",),
    "source without a credit": ("credit",),
}


@pytest.mark.parametrize("name", list(NAMED))
def test_f03_refused_problems_name_the_field_or_the_rule(name):
    check = _check()
    kind, doc = REFUSED[name]
    found = check(kind, copy.deepcopy(doc))
    words = NAMED[name]
    assert any(any(w in p for w in words) for p in found), (
        f"{name!r}: no problem names {words}: {found}"
    )


def test_f03_unknown_kind_raises_value_error():
    check = _check()
    with pytest.raises(ValueError, match="record"):
        check("record", {"contract": "nexus portraits package 1"})


# ---- blocking: the copies are byte for byte ------------------------------------------------------


def test_f03_the_copies_in_src_contracts_are_byte_for_byte_the_same_as_their_originals():
    src = cases.REPO / "src" / "portraits" / "contracts"
    packaged = importlib.resources.files("portraits.contracts")
    for name in cases.CONTRACT_FILES:
        original = (cases.CONTRACTS / name).read_bytes()
        assert (src / name).is_file(), f"src/portraits/contracts/{name} is missing"
        assert (src / name).read_bytes() == original, f"{name} differs from brain/contracts/{name}"
        assert packaged.joinpath(name).read_bytes() == original


# ---- blocking: each schema compiled once ---------------------------------------------------------


def test_f03_each_schema_is_compiled_once_however_many_documents_are_checked(monkeypatch):
    check = _check()
    validator_cls = jsonschema.Draft202012Validator
    real_init = validator_cls.__init__
    fresh: list[object] = []

    def counting_init(self, *args, **kwargs):
        # jsonschema's own descents into $ref targets pass a resolver; a fresh compile doesn't.
        if kwargs.get("_resolver") is None:
            fresh.append(kwargs.get("schema", args[0] if args else None))
        real_init(self, *args, **kwargs)

    monkeypatch.setattr(validator_cls, "__init__", counting_init)

    by_kind = {}
    for kind, _name, doc in SAMPLES:
        by_kind.setdefault(kind, doc)
    assert set(by_kind) == {"manifest", "answer", "outbox", "error"}

    # first round: a cold cache may compile, once per kind at most
    for kind, doc in by_kind.items():
        assert check(kind, doc) == []
    first_round = len(fresh)
    assert first_round <= 4, f"{first_round} schema compiles for 4 kinds"

    for _ in range(10):
        for kind, _name, doc in SAMPLES:
            assert check(kind, doc) == []
        for name, (kind, doc) in list(REFUSED.items())[:10]:
            assert check(kind, doc), name
    assert len(fresh) == first_round, (
        f"{len(fresh) - first_round} more schema compiles after every kind was already checked"
    )
