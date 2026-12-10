"""The licence classifier: rights statements to tier 1, tier 2, held or refused (SRC-02, SRC-11)."""

from __future__ import annotations

import re
from dataclasses import dataclass

# The contract's licence words for the allowed tiers, most open first (SRC-02's order).
_RANK = {"public_domain": 0, "cc0": 0, "no_known_restrictions": 0, "cc_by": 1, "cc_by_sa": 2}
_HELD_RANK = 3
_REFUSED_RANK = 4

_NKR = "no known restrictions on publication"

CC0_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
CC_BY_4_URL = "https://creativecommons.org/licenses/by/4.0/"
CC_BY_SA_4_URL = "https://creativecommons.org/licenses/by-sa/4.0/"


@dataclass(frozen=True)
class RightsEvidence:
    """A file's rights as its source gives them: every statement verbatim, and the licence link."""

    source: str
    statements: tuple[str, ...]
    licence_url: str | None = None


@dataclass(frozen=True)
class LicenceVerdict:
    """The classifier's answer for one file; `raw` keeps every statement for the rights log."""

    status: str  # "tier1", "tier2", "held" or "refused"
    tier: int | None
    licence: str | None
    licence_kind: str | None
    reason: str | None
    raw: tuple[str, ...]


@dataclass(frozen=True)
class AdaptationLicence:
    """The licence the tool's adaptations of an original carry (SRC-11's table)."""

    licence: str
    licence_kind: str
    licence_url: str


@dataclass(frozen=True)
class _One:
    rank: int
    kind: str | None
    reason: str | None


def _normalise(text: str) -> str:
    """Lower case, with every run of punctuation or spacing (bar the dot) as one space."""
    return re.sub(r"[^a-z0-9.]+", " ", text.lower()).strip()


# Ruling (2026-12-09): a public domain statement negated or hedged in its own clause is refused.
_NEGATION_OR_HEDGE = re.compile(
    r"\b(?:not|no longer|never|non|neither|cannot|\w+n['\u2019 ]t"
    r"|may be|might be|possibly|probably|unlikely)\b"
)
_PUBLIC_DOMAIN = re.compile(r"\bpublic[\s-]+domain\b")
# A clause ends at ";" or at ". ", but not after a one-letter abbreviation ("U.S. public domain").
_CLAUSE_END = re.compile(r"(?<!\b\w)\.\s|;")


def _negated_public_domain(lowered: str) -> bool:
    """True when a clause negates or hedges "public domain", or says "public domain: no"."""
    for clause in _CLAUSE_END.split(lowered):
        found = _PUBLIC_DOMAIN.search(clause)
        if not found:
            continue
        if _NEGATION_OR_HEDGE.search(clause[: found.start()]):
            return True
        if re.search(r"\bpublic[\s-]+domain\s*:\s*no\b", clause):
            return True
    return False


def _refused(reason: str) -> _One:
    return _One(_REFUSED_RANK, None, reason)


def _classify_one(statement: str) -> _One:
    """Classify a single rights statement."""
    text = _normalise(statement)
    if not text:
        return _refused("no rights given")

    # The LoC's tier 1 phrase, as long as nothing after it adds a restriction.
    lowered = statement.strip().lower()
    if lowered.startswith(_NKR):
        if "restrict" in lowered[len(_NKR):]:
            return _refused("the rights advisory carries a restriction")
        return _One(0, "no_known_restrictions", None)

    if re.search(r"\bnc\b|non ?commercial", text):
        return _refused("a NonCommercial (NC) licence")
    if re.search(r"\bnd\b|no ?deriv", text):
        return _refused("a NoDerivatives (ND) licence")
    if "fair use" in text:
        return _refused("fair use")
    if re.search(r"\bnon free\b", text):
        return _refused("non-free")
    if "rights status not evaluated" in text:
        return _refused("the LoC's rights status not evaluated")
    if "restrict" in text:
        return _refused("the rights statement carries a restriction")
    if "all rights reserved" in text or re.search(r"\bin copyright\b", text):
        return _refused("in copyright")
    if re.search(r"\bgfdl\b|gnu free documentation", text):
        return _refused("GFDL alone")

    if _negated_public_domain(lowered):
        return _refused("negates or hedges its public domain statement")

    if re.search(r"\bcc0\b|\bcc zero\b", text):
        return _One(0, "cc0", None)
    if re.search(r"\bpublic domain\b|^pd\b|\bpdm\b", text):
        return _One(0, "public_domain", None)

    sa = re.search(r"\bcc by sa(?: (\d+(?:\.\d+)?))?", text)
    if sa:
        if not sa.group(1):
            return _refused("CC BY-SA without a version")
        if float(sa.group(1)) < 2.0:
            return _One(
                _HELD_RANK,
                "cc_by_sa",
                "CC BY-SA 1.0: its adaptations can't be relicensed under a later version "
                "(SRC-11), so it is held for the owner (SRC-02)",
            )
        return _One(_RANK["cc_by_sa"], "cc_by_sa", None)
    if re.search(r"\bcc by\b", text):
        return _One(_RANK["cc_by"], "cc_by", None)

    if "attribution" in text:
        return _refused("custom attribution terms that aren't CC BY")
    return _refused("a rights statement the classifier can't map")


def classify_licence(evidence: RightsEvidence) -> LicenceVerdict:
    """Classify a file's rights; a file under several licences takes the most open allowed one."""
    raw = tuple(evidence.statements)
    if not raw:
        return LicenceVerdict("refused", None, None, None, "no rights given", raw)

    results = [(_classify_one(s), s) for s in raw]
    best, statement = min(results, key=lambda pair: pair[0].rank)  # min keeps the first of a tie

    if best.rank == _REFUSED_RANK:
        reasons = "; ".join(
            f"{s.strip()!r}: {one.reason}" if s.strip() else str(one.reason) for one, s in results
        )
        return LicenceVerdict("refused", None, None, None, f"refused: {reasons}", raw)
    if best.rank == _HELD_RANK:
        return LicenceVerdict("held", None, statement.strip(), best.kind, best.reason, raw)
    tier = 1 if best.rank == 0 else 2
    return LicenceVerdict(f"tier{tier}", tier, statement.strip(), best.kind, None, raw)


def adaptation_licence(verdict: LicenceVerdict) -> AdaptationLicence:
    """The licence of the white, black-and-white, enhanced and mask files made from an original."""
    if verdict.status == "tier1":
        return AdaptationLicence("CC0 1.0", "cc0", CC0_URL)
    if verdict.status == "tier2" and verdict.licence_kind == "cc_by":
        return AdaptationLicence("CC BY 4.0", "cc_by", CC_BY_4_URL)
    if verdict.status == "tier2" and verdict.licence_kind == "cc_by_sa":
        return AdaptationLicence("CC BY-SA 4.0", "cc_by_sa", CC_BY_SA_4_URL)
    raise ValueError(f"nothing is adapted from a {verdict.status} original: {verdict.reason}")
