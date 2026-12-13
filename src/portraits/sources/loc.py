"""Library of Congress Prints & Photographs: records naming the teacher by LoC name id or by name
and dates (R3), as candidates (loc.gov JSON, `fo=json`)."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any
from urllib.parse import urlencode

from portraits.net.client import HttpStatusError
from portraits.sources.credits import original_credit
from portraits.sources.licences import RightsEvidence, classify_licence
from portraits.sources.registry import FoundCandidate
from portraits.sources.wikidata import normalise_name

SOURCE = "loc"
SEARCH_URL = "https://www.loc.gov/photos/"
ITEM_URL = "https://www.loc.gov/item/{id}/"
SEARCH_PAGE_SIZE = "25"
PARTOF = "partof:prints and photographs division"
PREVIEW_MAX = 1600  # PIP-21: previews at most 1,600 px on both sides
PREVIEW_PATH = "/full/!1600,1600/0/default.jpg"
# JPEG 2000 masters (`image/jp2`) are never the original (Neon 5.8): the package contract has no
# `jp2`, and the LoC serves JPEG or TIFF files beside them.
FORMATS = {
    "image/jpeg": "jpeg",
    "image/tiff": "tiff",
    "image/png": "png",
    "image/gif": "gif",
}

_ITEM_LINK = re.compile(r"^https?://(?:www\.)?loc\.gov/item/([^/?#]+)/?$")
_ITEM_ID = re.compile(r"^[A-Za-z0-9._-]+$")
_NAME_LINK = re.compile(
    r"^https?://id\.loc\.gov/authorities/names/([A-Za-z0-9]+?)(?:\.html|\.json)?/?$"
)
_NAME_DATES = re.compile(
    r"^(?P<surname>[^,]+),(?P<forenames>[^,]+),\s*(?P<born>\d{4})-(?P<died>\d{4})$"
)


# --- public ---------------------------------------------------------------------------------


def loc_candidates(client: Any, teacher: Any) -> list[FoundCandidate]:
    """Every item record that names the teacher (SRC-05), once each, in the order first found;
    held and refused ones included, marked by `verdict`. A teacher with no LoC name id and not
    both years can match nothing: no request."""
    lcnaf_id = getattr(teacher, "lcnaf_id", None) or None
    born, died = getattr(teacher, "born", None), getattr(teacher, "died", None)
    has_dates = born is not None and died is not None
    if not lcnaf_id and not has_dates:
        return []
    name = getattr(teacher, "name", None)
    names = [n for n in [name, *(getattr(teacher, "aliases", None) or [])] if n]
    wanted = {normalise_name(n) for n in names}

    found: list[FoundCandidate] = []
    seen: set[str] = set()
    for query in names:
        for item_id in _search(client, query):
            if item_id in seen:
                continue
            seen.add(item_id)
            data = _item(client, item_id)
            if data is None:
                continue
            match = _match(data, lcnaf_id, wanted, born, died if has_dates else None)
            if match is None:
                continue
            c = _candidate(client, item_id, data, *match, teacher_name=name)
            if c is not None:
                found.append(c)
    return found


def fetch_by_id(client: Any, item_id: str) -> FoundCandidate | None:
    """One item by its LoC item id (SRC-04), as the owner's match; None when it's missing or has
    no image file."""
    item_id = str(item_id).strip()
    if not _ITEM_ID.match(item_id):
        raise ValueError(f"not a Library of Congress item id: {item_id!r}")
    data = _item(client, item_id)
    if data is None:
        return None
    evidence = f"owner's link: {ITEM_URL.format(id=item_id)}"
    return _candidate(client, item_id, data, "owner_link", None, evidence, teacher_name=None)


def preview_size(width: int, height: int) -> tuple[int, int]:
    """The full size scaled to fit inside 1,600 x 1,600, never enlarged, rounded."""
    scale = min(1.0, PREVIEW_MAX / width, PREVIEW_MAX / height)
    return round(width * scale), round(height * scale)


# --- requests -------------------------------------------------------------------------------


def _search(client: Any, query: str) -> list[str]:
    """The item ids on the first page of a Prints & Photographs search, in order."""
    params = {"q": query, "fo": "json", "c": SEARCH_PAGE_SIZE, "fa": PARTOF}
    data = client.get_json(f"{SEARCH_URL}?{urlencode(params)}")
    results = data.get("results") if isinstance(data, dict) else None
    ids = []
    for result in results or []:
        link = result.get("id") if isinstance(result, dict) else None
        m = _ITEM_LINK.match(link) if isinstance(link, str) else None
        if m and m.group(1) not in ids:
            ids.append(m.group(1))
    return ids


def _item(client: Any, item_id: str) -> dict | None:
    """An item answer, or None when it's missing (404) or has no `item`."""
    try:
        data = client.get_json(f"{ITEM_URL.format(id=item_id)}?fo=json")
    except HttpStatusError as e:
        if e.status == 404:
            return None
        raise
    if not isinstance(data, dict) or not isinstance(data.get("item"), dict):
        return None
    return data


def _info_size(client: Any, info_url: str) -> tuple[int | None, int | None]:
    data = client.get_json(info_url)
    if not isinstance(data, dict):
        return None, None
    return _int(data.get("width")), _int(data.get("height"))


# --- the match (SRC-05) ---------------------------------------------------------------------


def _match(
    data: dict,
    lcnaf_id: str | None,
    wanted: set[str],
    born: int | None,
    died: int | None,
) -> tuple[str, str, str] | None:
    """(`matched_by`, `matched_to`, evidence) from the record's name headings; an id match is
    taken before a name-and-dates match. Contributors (the pictures' makers) never count."""
    headings = data["item"].get("subject_headings") or []
    if lcnaf_id:
        for entry in headings:
            if not isinstance(entry, dict):
                continue
            m = _NAME_LINK.match(str(entry.get("link") or "").strip())
            if m and m.group(1) == lcnaf_id:
                title = entry.get("title") or ""
                return "lcnaf_id", lcnaf_id, f"name heading {title!r} links to LoC name {lcnaf_id}"
    if died is None or born is None:
        return None
    for entry in headings:
        heading = entry.get("title") if isinstance(entry, dict) else entry
        if not isinstance(heading, str):
            continue
        m = _NAME_DATES.match(heading.split("--", 1)[0].strip().removesuffix(".").strip())
        if not m or int(m["born"]) != born or int(m["died"]) != died:
            continue
        if normalise_name(f"{m['forenames']} {m['surname']}") in wanted:
            return "name_dates", heading, f"name heading {heading!r}: name and life dates match"
    return None


# --- building a candidate -------------------------------------------------------------------


def _candidate(
    client: Any,
    item_id: str,
    data: dict,
    matched_by: str,
    matched_to: str | None,
    evidence: str,
    *,
    teacher_name: str | None,
) -> FoundCandidate | None:
    files, info_url = _files(data)
    if not files:
        return None  # a letter, a book, a record with no picture
    item = data["item"]
    rights = RightsEvidence(
        source=SOURCE,
        statements=tuple(s for s in item.get("rights_advisory") or [] if isinstance(s, str)),
        licence_url=None,
    )
    verdict = classify_licence(rights)

    contributors = [n for n in item.get("contributor_names") or [] if isinstance(n, str)]
    fields: dict[str, Any] = {
        "title": item.get("title"),
        "creator": "; ".join(contributors) or None,
        "date": item.get("date"),
        "item_url": ITEM_URL.format(id=item_id),
    }
    credit = None
    if verdict.status in ("tier1", "tier2"):
        # the credit first (Neon R2-10): an item that can't be credited is refused, and its
        # info.json is never read
        record = {
            "source": SOURCE,
            **fields,
            "licence": verdict.licence,
            "licence_kind": verdict.licence_kind,
            "licence_url": None,
        }
        if teacher_name:
            record["teacher_name"] = teacher_name
        try:
            credit = original_credit(record)
        except ValueError as e:  # e.g. a CC credit needs licence links the LoC doesn't give
            verdict = replace(verdict, status="refused", tier=None, licence=None,
                              licence_kind=None, reason=f"no credit line: {e}")
    allowed = verdict.status in ("tier1", "tier2")

    full: tuple[int | None, int | None] = (None, None)
    if allowed and info_url and any(not (f["width"] and f["height"]) for f in files):
        full = _info_size(client, info_url)  # PIP-21: only when the record lacks a size
    chosen = _largest(files, full)
    width = chosen["width"] or full[0]
    height = chosen["height"] or full[1]

    preview: tuple[str | None, int | None, int | None] = (None, None, None)
    if allowed and info_url and width and height:
        service = info_url.removesuffix("/info.json")
        preview = (service + PREVIEW_PATH, *preview_size(width, height))

    return FoundCandidate(
        source=SOURCE,
        source_id=item_id,
        file_url=chosen["url"],
        width=width,
        height=height,
        bytes=chosen["size"],
        mime=chosen["mime"],
        format=FORMATS.get(chosen["mime"]),
        preview_url=preview[0],
        preview_width=preview[1],
        preview_height=preview[2],
        rights_evidence=rights,
        verdict=verdict.status,
        verdict_reason=verdict.reason,
        licence=verdict.licence,
        licence_kind=verdict.licence_kind,
        licence_tier=verdict.tier,
        licence_url=None,
        credit=credit,
        matched_by=matched_by,
        matched_to=matched_to,
        match_evidence=evidence,
        raw_record=data,
        **fields,
    )


def _files(data: dict) -> tuple[list[dict], str | None]:
    """The image files of `resources[0].files[0]` and the IIIF `info` link, if any. An entry
    with an `info` link (the IIIF service) and its own size is a file like any; an unsized one
    counts only when there is no other file, so sized files never need `info.json` (Neon 2.5).
    JPEG 2000 masters are left out (Neon 5.8): an item with only a JP2 has no usable file; an
    IIIF entry naming a JP2 gives the service's full-size JPEG instead."""
    try:
        entries = data["resources"][0]["files"][0]
    except (KeyError, IndexError, TypeError):
        return [], None
    files: list[dict] = []
    iiif: list[dict] = []
    info_url = None
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        mime = str(entry.get("mimetype") or "")
        url = str(entry.get("url") or "")
        if entry.get("info"):
            info = str(entry["info"])
            info_url = info_url or info
            master = url.lower().endswith(".jp2")
            if not url or master:
                # no file named, or a JPEG 2000 master: the service's full-size JPEG instead
                url = info.removesuffix("/info.json") + "/full/max/0/default.jpg"
            # the IIIF service serves its pictures as JPEG, whatever master it reads
            f = _file(entry, url, mime if mime in FORMATS else "image/jpeg")
            if master:
                f["size"] = None  # the master's bytes, not the JPEG's
            # a sized IIIF entry competes with the plain files (they may be thumbnails)
            (files if f["width"] and f["height"] else iiif).append(f)
        elif mime in FORMATS and url:
            files.append(_file(entry, url, mime))
    return files or iiif, info_url


def _file(entry: dict, url: str, mime: str) -> dict:
    return {
        "url": url,
        "mime": mime,
        "width": _int(entry.get("width")),
        "height": _int(entry.get("height")),
        "size": _int(entry.get("size")),
    }


def _largest(files: list[dict], full: tuple[int | None, int | None]) -> dict:
    """The file with the most pixels (an unsized file takes the IIIF full size), ties by bytes,
    then the first. Unsized files whose full size wasn't read go by bytes alone."""

    def pixels(f: dict) -> int | None:
        w, h = f["width"] or full[0], f["height"] or full[1]
        return w * h if w and h else None

    if any(pixels(f) is None for f in files):
        return max(files, key=lambda f: f["size"] or 0)
    return max(files, key=lambda f: (pixels(f), f["size"] or 0))


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
