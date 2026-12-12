"""Wellcome Collection: picture records naming the teacher by LoC name id or name and dates (R3)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from typing import Any
from urllib.parse import quote, urlencode

from portraits.net.client import HttpStatusError
from portraits.sources.credits import original_credit
from portraits.sources.licences import RightsEvidence, classify_licence
from portraits.sources.registry import FoundCandidate

SOURCE = "wellcome"
API = "https://api.wellcomecollection.org/catalogue/v2"
WORK_URL = "https://wellcomecollection.org/works/"
INCLUDE = "identifiers,images,subjects,contributors,production"
WORK_TYPES = "k,q"  # Pictures and Digital Images (a hypothesis to recheck at the recording)
PAGE_SIZE = 100
PREVIEW_MAX = 1600  # PIP-21: previews at most 1,600 px on both sides
LC_NAMES = "lc-names"
# Catalogue v2 access statuses that keep the picture from the public (Neon 2.5)
CLOSED_ACCESS = {"restricted", "closed", "permission-required", "unavailable"}

# "Surname, Forenames, 1802-1866" with an optional trailing full stop
_HEADING = re.compile(r"^\s*([^,]+),\s*(.+?),\s*(\d{4})\s*-\s*(\d{4})\s*\.?\s*$")
_PUNCTUATION = re.compile(r"[^\w\s]")
_SPACES = re.compile(r"\s+")


# --- public ---------------------------------------------------------------------------------


def wellcome_candidates(client: Any, teacher: Any) -> list[FoundCandidate]:
    """Every work found by a name search whose subject heading matches the teacher (SRC-05),
    once each; refused and held ones included, marked by `verdict`. No id and no dates: no
    request."""
    lcnaf_id = _clean(getattr(teacher, "lcnaf_id", None))
    born, died = _int(getattr(teacher, "born", None)), _int(getattr(teacher, "died", None))
    if not lcnaf_id and (born is None or died is None):
        return []
    name = _clean(getattr(teacher, "name", None))
    names = [n for n in [name, *(_clean(a) for a in getattr(teacher, "aliases", None) or [])] if n]
    wanted = {_normalise(n) for n in names}
    dates = (born, died) if born is not None and died is not None else None

    found: list[FoundCandidate] = []
    seen: set[str] = set()
    searched: set[str] = set()
    for query in names:
        if _normalise(query) in searched:
            continue
        searched.add(_normalise(query))
        for work in _search(client, query):
            work_id = _clean(work.get("id"))
            if not work_id or work_id in seen:
                continue
            match = _match(work, lcnaf_id, wanted, dates)
            if match is None:
                continue
            seen.add(work_id)
            c = _candidate(client, work, *match, teacher_name=name)
            if c is not None:
                found.append(c)
    return found


def fetch_by_id(client: Any, item_id: str) -> FoundCandidate | None:
    """One work by its Wellcome work id (SRC-04), as the owner's match; None when it's missing
    or has no image."""
    work_id = item_id.strip()
    resp = client.get(f"{API}/works/{quote(work_id, safe='')}?{urlencode({'include': INCLUDE})}")
    if resp.status in (404, 410):  # 410 Gone: a deleted or withdrawn work
        return None
    if not resp.ok:  # a 429 or 5xx is a failure, not "no such work"
        raise HttpStatusError(resp.url, resp.status)
    work = _as_dict(resp.json())
    if not work.get("id"):
        return None
    return _candidate(client, work, "owner_link", None, None, teacher_name=None)


def preview_size(width: int, height: int) -> tuple[int, int]:
    """The full size scaled to fit 1,600 x 1,600, never enlarged (IIIF's `!1600,1600`)."""
    scale = min(1.0, PREVIEW_MAX / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


# --- requests -------------------------------------------------------------------------------


def _as_dict(data: Any) -> dict:
    return data if isinstance(data, dict) else {}


def _search(client: Any, query: str) -> list[dict]:
    params = {"query": query, "workType": WORK_TYPES, "include": INCLUDE, "pageSize": PAGE_SIZE}
    data = _as_dict(client.get_json(f"{API}/works?{urlencode(params)}"))
    return [w for w in data.get("results") or [] if isinstance(w, dict)]


def _iiif_location(client: Any, image_id: str) -> dict:
    """The image record's `iiif-image` location (its info.json link and licence), or {}; a
    failed answer raises (F-06's `HttpStatusError`)."""
    data = _as_dict(client.get_json(f"{API}/images/{quote(image_id, safe='')}"))
    for location in data.get("locations") or []:
        if (
            isinstance(location, dict)
            and (location.get("locationType") or {}).get("id") == "iiif-image"
        ):
            return location
    return {}


def _info_size(client: Any, info_url: str) -> tuple[int | None, int | None]:
    """info.json's width and height; a failed answer, or one that isn't JSON (an HTML error or
    CAPTCHA page answered 200), leaves them None (the links still hold; Neon R2-13)."""
    resp = client.get(info_url)
    if not resp.ok:
        return None, None
    try:
        data = _as_dict(resp.json())
    except ValueError:  # JSONDecodeError and UnicodeDecodeError are both ValueErrors
        return None, None
    return _int(data.get("width")), _int(data.get("height"))


# --- matching (SRC-05) ----------------------------------------------------------------------


def _headings(work: dict) -> list[tuple[str, dict]]:
    """Each subject heading and its concepts. Contributors (who made the picture) never count
    (ruling 2026-12-10)."""
    out: list[tuple[str, dict]] = []
    for subject in work.get("subjects") or []:
        if not isinstance(subject, dict):
            continue
        out.append(("subject", subject))
        for concept in subject.get("concepts") or []:
            if isinstance(concept, dict):
                out.append(("subject", concept))
    return out


def _lc_ids(heading: dict) -> set[str]:
    ids = set()
    for ident in heading.get("identifiers") or []:
        if not isinstance(ident, dict):
            continue
        if (ident.get("identifierType") or {}).get("id") == LC_NAMES:
            value = _clean(ident.get("value"))
            if value:
                ids.add(value)
    return ids


def _match(
    work: dict, lcnaf_id: str | None, wanted: set[str], dates: tuple[int, int] | None
) -> tuple[str, str, str] | None:
    """(matched_by, matched_to, evidence), the id winning over the name and dates; or None."""
    work_id = work.get("id")
    headings = _headings(work)
    if lcnaf_id:
        for role, heading in headings:
            if lcnaf_id in _lc_ids(heading):
                label = _clean(heading.get("label")) or "(no label)"
                evidence = (
                    f"Wellcome work {work_id}: {role} {label!r} carries LoC name id {lcnaf_id}"
                )
                return "lcnaf_id", lcnaf_id, evidence
    if dates:
        for role, heading in headings:
            ids = _lc_ids(heading)
            if lcnaf_id and ids and lcnaf_id not in ids:
                continue  # another person's LoC name id: the same name and dates are someone else
            label = _clean(heading.get("label"))
            parsed = _HEADING.match(label or "")
            if not parsed:
                continue
            surname, forenames, birth, death = parsed.groups()
            if (int(birth), int(death)) != dates:
                continue
            if _normalise(f"{forenames} {surname}") in wanted:
                heading_text = label.rstrip(".").rstrip()
                evidence = (
                    f"Wellcome work {work_id}: {role} {heading_text!r} has the teacher's name "
                    f"and life dates {birth}-{death}"
                )
                return "name_dates", heading_text, evidence
    return None


def _normalise(name: str) -> str:
    """Case, accents and punctuation ignored, spaces joined."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    return _SPACES.sub(" ", _PUNCTUATION.sub(" ", text)).strip()


# --- building a candidate -------------------------------------------------------------------


def _candidate(
    client: Any,
    work: dict,
    matched_by: str,
    matched_to: str | None,
    evidence: str | None,
    *,
    teacher_name: str | None,
) -> FoundCandidate | None:
    images = [i for i in work.get("images") or [] if isinstance(i, dict) and _clean(i.get("id"))]
    if not images:
        return None
    location = _iiif_location(client, _clean(images[0]["id"]) or "")
    licence = location.get("license") or {}
    label, licence_url = _clean(licence.get("label")), _clean(licence.get("url"))
    rights = RightsEvidence(
        source=SOURCE, statements=(label,) if label else (), licence_url=licence_url
    )
    verdict = classify_licence(rights)
    closed = _closed_access(location)
    if closed:
        verdict = replace(
            verdict,
            status="refused",
            tier=None,
            licence=None,
            licence_kind=None,
            reason=f"Wellcome access condition {closed!r}: not open to the public",
        )
    work_id = _clean(work.get("id")) or ""
    fields: dict[str, Any] = {
        "title": _clean(work.get("title")),
        "creator": _first_contributor(work),
        "date": _first_date(work),
        "item_url": WORK_URL + work_id,
    }

    credit = None
    if verdict.status in ("tier1", "tier2"):
        # the credit first (Neon R2-10): a work that can't be credited is refused, and its
        # info.json is never read
        record = {
            "source": SOURCE,
            **fields,
            "licence": verdict.licence,
            "licence_kind": verdict.licence_kind,
            "licence_url": licence_url,
        }
        if teacher_name:
            record["teacher_name"] = teacher_name
        try:
            credit = original_credit(record)
        except ValueError as e:  # a CC licence without its link; no title and no teacher's name
            verdict = replace(verdict, status="refused", tier=None, licence=None,
                              licence_kind=None, reason=f"no credit line: {e}")
    allowed = verdict.status in ("tier1", "tier2")

    links: dict[str, Any] = {}
    info_url = _clean(location.get("url"))
    if allowed and info_url:
        base = info_url.removesuffix("/info.json")
        width, height = _info_size(client, info_url)
        links = {
            "file_url": f"{base}/full/max/0/default.jpg",  # `max`: IIIF Image API 2.1 and 3.0
            "preview_url": f"{base}/full/!{PREVIEW_MAX},{PREVIEW_MAX}/0/default.jpg",
            "width": width,
            "height": height,
        }
        if width and height:
            links["preview_width"], links["preview_height"] = preview_size(width, height)

    return FoundCandidate(
        source=SOURCE,
        source_id=work_id,
        mime="image/jpeg",
        format="jpeg",
        rights_evidence=rights,
        verdict=verdict.status,
        verdict_reason=verdict.reason,
        licence=verdict.licence,  # F-07's: None when refused, kept when held
        licence_kind=verdict.licence_kind,
        licence_tier=verdict.tier,
        licence_url=licence_url,
        credit=credit,
        matched_by=matched_by,
        matched_to=matched_to,
        match_evidence=evidence,
        raw_record=work,
        **fields,
        **links,
    )


def _closed_access(location: dict) -> str | None:
    """The first non-open status among the location's `accessConditions`, or None."""
    for condition in location.get("accessConditions") or []:
        status = condition.get("status") if isinstance(condition, dict) else None
        status_id = _clean(status.get("id")) if isinstance(status, dict) else None
        if status_id in CLOSED_ACCESS:
            return status_id
    return None


def _first_contributor(work: dict) -> str | None:
    for contributor in work.get("contributors") or []:
        agent = contributor.get("agent") if isinstance(contributor, dict) else None
        if isinstance(agent, dict):
            return _clean(agent.get("label"))
    return None


def _first_date(work: dict) -> str | None:
    for event in work.get("production") or []:
        for date in (event.get("dates") if isinstance(event, dict) else None) or []:
            label = _clean(date.get("label")) if isinstance(date, dict) else None
            if label:
                return label
    return None


def _clean(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
