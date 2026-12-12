"""The licence classifier: rights statements to tier 1, tier 2, held or refused (SRC-02, SRC-11)."""

from __future__ import annotations

import re
import unicodedata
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


# Ruling (2026-12-09): a public domain statement negated or hedged in its own clause is refused;
# Neon 2.3: after the words too ("status unknown", "in Canada, not in the US").
_NEGATION_OR_HEDGE = re.compile(
    r"\b(?:not|no longer|never|non|neither|cannot|outside|\w+n['\u2019 ]t"
    r"|may be|might be|possibly|probably|unlikely)\b"
)
_NEGATION_OR_HEDGE_AFTER = re.compile(
    r"\b(?:not|no longer|never|cannot|outside|except|only in|unknown|unverified|uncertain"
    r"|unclear|disputed|\w+n['\u2019 ]t|may be|might be|possibly|probably|unlikely)\b"
)
# Review B2B: a bare "PD" or "PDM" is a public domain statement too ("PD not US", "Not PD").
_PUBLIC_DOMAIN = re.compile(r"\bpublic[\s-]+domain\b|\bpdm?\b")
# A clause ends at ";" or at ". ", but not after a one-letter abbreviation ("U.S. public domain").
_CLAUSE_END = re.compile(r"(?<!\b\w)\.\s|;")

# Neon 2.3: public domain is taken only from these tokens (Commons' safe PD- templates, the
# public domain mark); any other PD-* token (PD-not-US, PD-unknown, PD-disputed) is refused.
# Review B2B: the template names are matched with spaces, hyphens or underscores between their
# parts ("PD-US-no notice"), and each is read as a bare "pd" before the negation checks, so a
# "not" inside a template's own name ("PD-US-not renewed") isn't taken as a negation.
_SAFE_PD_TOKENS = frozenset(
    {
        "pd",
        "pd-us",
        "pd-old",
        "pd-old-70",
        "pd-old-80",
        "pd-old-100",
        "pd-old-auto",
        "pd-old-auto-expired",
        "pd-1923",
        "pd-us-expired",
        "pd-us-no-notice",
        "pd-us-not-renewed",
        "pd-usgov",
        "pd-usgov-military",
        "pd-art",
        "pd-self",
        "pdm",
    }
)
_SAFE_PD_TEMPLATE = re.compile(
    r"(?<![\w-])(?:"
    + "|".join(
        r"[\s_-]+".join(re.escape(part) for part in token.split("-"))
        for token in sorted(_SAFE_PD_TOKENS, key=len, reverse=True)
    )
    + r")(?![\w-])"
)
_PD_TOKEN = re.compile(r"(?<![\w-])pdm?(?:-[a-z0-9]+)*(?![\w-])")

# Review B2B: every Unicode hyphen, dash and minus is read as "-".
_DASHES = re.compile("[\u2010-\u2015\u2212\ufe58\ufe63\uff0d\u00ad]")

# Review B2B: a CC licence negated or hedged anywhere in its own clause is refused.
_CC = re.compile(r"\bcc0\b|\bcc[\s-]*zero\b|\bcc[\s-]+by\b")

# LoC's "no renewal in Copyright office" note: the one copyright phrase allowed after its tier 1
# phrase (Review B2B: any other "copyright", "\u00a9" or "permission" there refuses the item).
_LOC_NO_RENEWAL = re.compile(
    r"\bno (?:copyright )?renewal(?: found| recorded)? in (?:the )?(?:u\.?s\.? )?copyright office\b"
)

# LoC's pointer to its general rights page: "Restrictions" in its title is not a restriction.
_LOC_BOILERPLATE = re.compile(
    r"for (?:general )?information,?\s+see,?\s+['\"\u2018\u201c]?copyright and other "
    r"restrictions(?:\.{3}|\u2026)?['\"\u2019\u201d]?\s*\(?\s*https?://(?:www\.)?loc\.gov/[^\s)]*\s*\)?"
)

# Second look on B2B: after the tier 1 phrase only these may follow (SRC-02: anything else is
# refused): LoC's pointer to a collection's rights page ("For information, see "Bain News
# Service" (http://www.loc.gov/...)"), its no-renewal note, and punctuation.
_LOC_POINTER = re.compile(
    r"for (?:general )?information,?\s+see,?\s+['\"\u2018\u201c]"
    r"[^'\"\u2018\u2019\u201c\u201d]{1,120}"
    r"['\"\u2019\u201d]\s*\(?\s*https?://(?:www\.)?loc\.gov/[^\s)]*\s*\)?"
)
_LOC_ALLOWED_REST = re.compile(r"[\s.;,]*")

# Neon R2-1: words that refuse a statement wherever they stand in it, in any clause. A bare
# "copyright" is refused too (claude: the safe side), except in LoC's no-renewal note (removed
# before this is matched) and in "copyright not renewed" (a reason for US public domain).
_REFUSAL_WORDS = re.compile(
    r"\bcopyrighted\b|\bunder copyright\b|\bcopyright\b(?! not renewed\b)"
    r"|\bpermissions?\b|\bprohibit\w*|\beditorial\b|\beducational\b|\btrademarks?\b"
    r"|\bpatents?\b"
)
_COPYRIGHT_SIGN = re.compile(r"\u00a9|\(c\)")

# Neon R2-1: free-text public domain passes only in these known clean forms (claude: refusing
# too much is the safe side). `text` is normalised and each safe PD- template already reads "pd".
_VERSION = r"(?: \d+(?:\.\d+)?)?"
_US = r"(?:united states(?: of america)?|u\.? ?s\.?(?: ?a\.?)?)"
_CLEAN_PUBLIC_DOMAIN = re.compile(
    r"(?:pd" + _VERSION
    + r"|public domain(?: mark" + _VERSION + r"(?: universal)?)?"
    + r"|public domain (?:in the )?" + _US
    + r"|" + _US + r" public domain"
    + r"|public domain worldwide"
    + r")(?:\.? (?:copyright )?not renewed)?\.?"
)

# Review of C1: a Creative Commons statement passes only as a short known form, in full: CC0, or
# CC BY or CC BY-SA with a version and an optional port (a two-letter code, "igo", "international",
# "generic" or "unported"), or the long name with the short one after it; optionally after
# "(this image is) licensed under".
_LEAD_IN = r"(?:(?:this (?:image|work|file) is )?licensed under (?:the |a )?)?"
_CC_PORT = r"(?: (?:[a-z]{2}|igo|international|generic|unported))?"
_CC_SHORT = r"cc by(?: sa)? \d(?:\.\d)?" + _CC_PORT
_CC_LONG = r"attribution(?: sharealike| share alike)? \d(?:\.\d)?" + _CC_PORT + " " + _CC_SHORT
_CLEAN_CC = re.compile(_LEAD_IN + r"(?:" + _CC_SHORT + "|" + _CC_LONG + r")\.?")
_CLEAN_CC0 = re.compile(
    _LEAD_IN + r"cc(?:0| zero)(?: 1\.0)?(?: universal)?(?: public domain dedication)?\.?"
)


def _negated(lowered: str, pattern: re.Pattern[str]) -> bool:
    """True when a clause negates or hedges what `pattern` finds, or answers it with ": no"."""
    for clause in _CLAUSE_END.split(lowered):
        found_any = False
        for found in pattern.finditer(clause):
            found_any = True
            if _NEGATION_OR_HEDGE.search(clause[: found.start()]):
                return True
            if _NEGATION_OR_HEDGE_AFTER.search(clause[found.end() :]):
                return True
            if re.match(r"\s*:\s*no\b", clause[found.end() :]):
                return True
        # Second look on B2B: a question mark in the clause is a hedge ("PD?").
        if found_any and "?" in clause:
            return True
    return False


def _negated_public_domain(lowered: str) -> bool:
    """True when a clause negates or hedges "public domain" or "PD", or says "public domain: no"."""
    return _negated(lowered, _PUBLIC_DOMAIN)


def _refused(reason: str) -> _One:
    return _One(_REFUSED_RANK, None, reason)


def _refusal(text: str, lowered: str) -> str | None:
    """Why a statement is refused outright, or None (run on the whole statement, and on whatever
    follows LoC's tier 1 phrase)."""
    if re.search(r"\b(?:privacy|publicity|personality)\b", text):
        return "names privacy, publicity or personality rights"
    if re.search(r"\bnc\b|non ?commercial", text):
        return "a NonCommercial (NC) licence"
    if re.search(r"\bnd\b|no ?deriv", text):
        return "a NoDerivatives (ND) licence"
    if "fair use" in text:
        return "fair use"
    if re.search(r"\bnon free\b", text):
        return "non-free"
    if "rights status not evaluated" in text:
        return "the LoC's rights status not evaluated"
    if "restrict" in text:
        return "the rights statement carries a restriction"
    # "No renewal in Copyright office" (an LoC note) is not "in copyright".
    text = _LOC_NO_RENEWAL.sub(" ", text)
    if "all rights reserved" in text or re.search(r"\bin copyright\b", text):
        return "in copyright"
    if _COPYRIGHT_SIGN.search(lowered):
        return "carries a copyright notice"
    found = _REFUSAL_WORDS.search(text)
    if found:
        return f"names {found.group(0)!r}: a copyright notice, permission or use limit"
    if re.search(r"\bgfdl\b|gnu free documentation", text):
        return "GFDL alone"
    if _negated_public_domain(lowered):
        return "negates or hedges its public domain statement"
    if _negated(lowered, _CC):
        return "negates or hedges its Creative Commons licence"
    return None


def _classify_one(statement: str) -> _One:
    """Classify a single rights statement."""
    if not _normalise(statement):
        return _refused("no rights given")
    # Review of C1: compatibility forms read as plain ones (a fullwidth "(c)"), and a letter
    # still outside plain ASCII (a Cyrillic "C" in "Copyright") refuses the statement.
    statement = unicodedata.normalize("NFKC", statement)
    if any(ch.isalpha() and not ch.isascii() for ch in statement):
        return _refused("letters outside plain ASCII the tool can't read")
    lowered = _DASHES.sub("-", statement.strip().lower())
    lowered = _LOC_BOILERPLATE.sub(" ", lowered)
    lowered = _SAFE_PD_TEMPLATE.sub("pd", lowered)
    text = _normalise(lowered)

    # The LoC's tier 1 phrase, followed by nothing but LoC's own pointers and notes.
    if lowered.startswith(_NKR):
        # A repeated phrase (another entry of the same record) is no restriction.
        rest = lowered[len(_NKR) :].replace(_NKR, " ")
        reason = _refusal(_normalise(rest), rest)
        leftover = _LOC_NO_RENEWAL.sub(" ", _LOC_POINTER.sub(" ", rest))
        if not reason and not _LOC_ALLOWED_REST.fullmatch(leftover):
            reason = f"text the tool doesn't accept after it ({leftover.strip(' .;,')!r})"
        if reason:
            return _refused(f"the rights advisory goes on: {reason}")
        return _One(0, "no_known_restrictions", None)

    reason = _refusal(text, lowered)
    if reason:
        return _refused(reason)

    pd_tokens = _PD_TOKEN.findall(lowered)
    unsafe = [t for t in pd_tokens if t not in _SAFE_PD_TOKENS]
    if unsafe:
        return _refused(f"a public domain mark the tool doesn't accept ({', '.join(unsafe)})")

    if re.search(r"\bcc0\b|\bcc zero\b", text):
        if not _CLEAN_CC0.fullmatch(text):
            return _refused("a CC0 statement with text the tool doesn't accept")
        return _One(0, "cc0", None)
    if pd_tokens or re.search(r"\bpublic domain\b", text):
        if not _CLEAN_PUBLIC_DOMAIN.fullmatch(text):
            return _refused(
                "a public domain statement the tool doesn't accept (only plain public domain, "
                "the public domain mark, in the United States or worldwide)"
            )
        return _One(0, "public_domain", None)

    if re.search(r"\bcc by\b", text) and not _CLEAN_CC.fullmatch(text):
        sa_bare = re.search(r"\bcc by sa\b(?! \d)", text)
        if sa_bare:
            return _refused("CC BY-SA without a version")
        return _refused(
            "a Creative Commons statement the tool doesn't accept (only CC BY or CC BY-SA with "
            "a version and an optional port)"
        )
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
    """Classify a file's rights: several Commons licences are alternatives (the most open allowed
    one wins), several LoC advisories all apply (any refused one refuses the file)."""
    raw = tuple(evidence.statements)
    if not raw:
        return LicenceVerdict("refused", None, None, None, "no rights given", raw)

    if evidence.source == "loc":
        entries = [s for s in raw if s.strip()]
        if not entries:
            return LicenceVerdict("refused", None, None, None, "no rights given", raw)
        phrase = [
            i for i, s in enumerate(entries) if _DASHES.sub("-", s.strip().lower()).startswith(_NKR)
        ]
        if phrase:
            # Neon R2-2: LoC often splits one advisory over several entries (the phrase, then its
            # pointer or no-renewal note): judge them joined, the phrase first, so only those
            # companions may follow it. The phrase entry is the licence.
            first = phrase[0]
            joined = " ".join([entries[first]] + entries[:first] + entries[first + 1 :])
            one = _classify_one(joined)
            results = [(one, joined)]
            best, statement = one, entries[first]
        else:
            # Neon 2.3: an LoC item's advisories all apply at once; the least open one decides.
            results = [(_classify_one(s), s) for s in entries]
            best, statement = max(results, key=lambda pair: pair[0].rank)  # max keeps the first
    else:
        # A file under several licences (Commons): the most open allowed one.
        results = [(_classify_one(s), s) for s in raw]
        best, statement = min(results, key=lambda pair: pair[0].rank)  # min keeps the first

    if best.rank == _REFUSED_RANK:
        reasons = "; ".join(
            f"{s.strip()!r}: {one.reason}" if s.strip() else str(one.reason)
            for one, s in results
            if one.rank == _REFUSED_RANK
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
