"""Wikimedia Commons: the teacher's P18 file (R1) and files tagged as depicting them (R2)."""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import urlencode

from portraits.sources.credits import original_credit
from portraits.sources.licences import LicenceVerdict, RightsEvidence, classify_licence
from portraits.sources.registry import FoundCandidate
from portraits.sources.wikidata import ItemNotFoundError, fetch_person

API = "https://commons.wikimedia.org/w/api.php"
SOURCE = "commons"
SEARCH_LIMIT = 50  # the first page only: far more files than any teacher has tagged
FILE_NAMESPACE = "6"
PREVIEW_MAX = 1600  # PIP-21: previews at most 1,600 px on both sides
# Wikimedia's standard thumbnail widths (a hypothesis to recheck at the recording).
STANDARD_WIDTHS = (20, 40, 60, 120, 250, 330, 500, 960, 1280, 1920, 3840)
FORMATS = {
    "image/jpeg": "jpeg",
    "image/png": "png",
    "image/tiff": "tiff",
    "image/gif": "gif",
    "image/webp": "webp",
}

_BREAK_TAG = re.compile(r"<\s*/?\s*(?:br|p|div|li|tr|td)\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")
_SPACES = re.compile(r"\s+")


# --- public ---------------------------------------------------------------------------------


def commons_candidates(client: Any, teacher: Any) -> list[FoundCandidate]:
    """Every raster file found by R1 or R2, once each, the P18 file first; held and refused
    files included, marked by `verdict`. No Wikidata id, no request."""
    qid = getattr(teacher, "wikidata_qid", None)
    if not qid:
        return []
    name = getattr(teacher, "name", None)
    found: list[FoundCandidate] = []
    seen: set[str] = set()

    try:
        person = fetch_person(client, qid)
    except ItemNotFoundError:
        return []
    if person.p18_file:
        title = file_title(person.p18_file)
        evidence = f"Wikidata {qid} image (P18): {title}"
        c = _candidate(client, title, "wikidata_p18", qid, evidence, name)
        if c is not None:
            found.append(c)
            seen.add(c.source_id)
        seen.add(title)

    for title in _depicts_titles(client, qid):
        if title in seen:
            continue
        seen.add(title)
        evidence = f"Commons structured data: depicts (P180) {qid}"
        c = _candidate(client, title, "commons_p180", qid, evidence, name)
        # a redirected title can name a file already found under its own title
        if c is not None and c.source_id not in {f.source_id for f in found}:
            found.append(c)
    return found


def fetch_by_id(client: Any, item_id: str) -> FoundCandidate | None:
    """One file by its `File:<title>` (SRC-04), as the owner's match; None when it's missing or
    isn't a raster image."""
    title = file_title(item_id)
    return _candidate(client, title, "owner_link", None, f"owner's link: {title}", None)


def file_title(name: str) -> str:
    """`File:<title>` with spaces, from a P18 value or a title with or without its namespace."""
    title = name.strip().replace("_", " ")
    if title.lower().startswith("file:"):
        title = title[5:].strip()
    return f"File:{title}"


def title_from_file_name(name: str) -> str | None:
    """A title from a file's name: without its `File:` namespace and its extension, underscores
    as spaces (`File:Charles_Fillmore.jpg` -> `Charles Fillmore`); None when nothing is left."""
    stem = file_title(name).removeprefix("File:")
    base, dot, ext = stem.rpartition(".")
    if dot and base.strip() and ext.isalnum() and len(ext) <= 5:
        stem = base
    return _SPACES.sub(" ", stem).strip() or None


def fits_as_preview(width: int, height: int) -> bool:
    """A file within 1,600 x 1,600 is its own preview."""
    return max(width, height) <= PREVIEW_MAX


def preview_width(width: int, height: int) -> int | None:
    """The largest standard width, narrower than the file, whose thumbnail fits 1,600 x 1,600;
    None when none does (a very thin file), which then gets no preview."""
    best = None
    for w in STANDARD_WIDTHS:
        if w >= width or w > PREVIEW_MAX:
            break
        if round(height * w / width) <= PREVIEW_MAX:
            best = w
    return best


# --- requests -------------------------------------------------------------------------------


def _get(client: Any, params: dict[str, str]) -> dict:
    data = client.get_json(f"{API}?{urlencode(params)}")
    return data if isinstance(data, dict) else {}


def _depicts_titles(client: Any, qid: str) -> list[str]:
    data = _get(
        client,
        {
            "action": "query",
            "format": "json",
            "list": "search",
            "srsearch": f"haswbstatement:P180={qid}",
            "srnamespace": FILE_NAMESPACE,
            "srlimit": str(SEARCH_LIMIT),
        },
    )
    hits = (data.get("query") or {}).get("search") or []
    titles = []
    for hit in hits:
        title = hit.get("title") if isinstance(hit, dict) else None
        if isinstance(title, str) and title.startswith("File:") and title not in titles:
            titles.append(title)
    return titles


def _page(data: dict) -> dict | None:
    """The one page of an imageinfo answer, or None when it's missing or has no imageinfo."""
    pages = (data.get("query") or {}).get("pages") or {}
    for page in pages.values():
        if isinstance(page, dict) and "missing" not in page and page.get("imageinfo"):
            return page
    return None


def _file_page(client: Any, title: str) -> dict | None:
    return _page(
        _get(
            client,
            {
                "action": "query",
                "format": "json",
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "titles": title,
                "redirects": "1",  # a renamed file's old title still finds the file
            },
        )
    )


def _preview(client: Any, title: str, width: int) -> tuple[str | None, int | None, int | None]:
    page = _page(
        _get(
            client,
            {
                "action": "query",
                "format": "json",
                "prop": "imageinfo",
                "iiprop": "url",
                "iiurlwidth": str(width),
                "titles": title,
                "redirects": "1",
            },
        )
    )
    info = page["imageinfo"][0] if page else {}
    url = info.get("thumburl")
    if not url:
        return None, None, None
    return url, _int(info.get("thumbwidth")), _int(info.get("thumbheight"))


# --- building a candidate -------------------------------------------------------------------


def _candidate(
    client: Any,
    title: str,
    matched_by: str,
    matched_to: str | None,
    evidence: str,
    teacher_name: str | None,
) -> FoundCandidate | None:
    page = _file_page(client, title)
    if page is None:
        return None
    info = page["imageinfo"][0]
    mime = info.get("mime")
    if mime not in FORMATS:
        return None  # PDF, DjVu, audio, video, SVG: not a photograph's file
    meta = info.get("extmetadata") or {}
    licence_name = _text(meta, "LicenseShortName")
    licence_url = _text(meta, "LicenseUrl")
    rights = RightsEvidence(
        source=SOURCE,
        statements=(licence_name,) if licence_name else (),
        licence_url=licence_url,
    )
    verdict = classify_licence(rights)
    if (restricted := _restriction(meta)) is not None:
        # Commons' own flags outrank the short name: a non-free or restricted file is refused
        verdict = LicenceVerdict(status="refused", tier=None, licence=None, licence_kind=None,
                                 reason=restricted, raw=verdict.raw)
    source_id = page.get("title") or title
    fields: dict[str, Any] = {
        # no ObjectName (common on real files): the file name, cleaned (Neon 5.13)
        "title": _text(meta, "ObjectName") or title_from_file_name(source_id),
        "creator": _text(meta, "Artist"),
        "date": _text(meta, "DateTimeOriginal"),
        "item_url": info.get("descriptionurl"),
    }
    credit = None
    if verdict.status in ("tier1", "tier2"):
        # the credit first (Neon R2-10): a file that can't be credited is refused, and nothing
        # more (its thumbnail) is asked about it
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
            verdict = LicenceVerdict(status="refused", tier=None, licence=None,
                                     licence_kind=None, reason=f"no credit line: {e}",
                                     raw=verdict.raw)
    allowed = verdict.status in ("tier1", "tier2")

    width, height = _int(info.get("width")), _int(info.get("height"))
    file_url = info.get("url")
    preview: tuple[str | None, int | None, int | None] = (None, None, None)
    if allowed and width and height:
        if fits_as_preview(width, height):
            preview = (file_url, width, height)
        elif (thumb_width := preview_width(width, height)) is not None:
            preview = _preview(client, source_id, thumb_width)

    return FoundCandidate(
        source=SOURCE,
        source_id=source_id,
        file_url=file_url,
        width=width,
        height=height,
        bytes=_int(info.get("size")),
        mime=mime,
        format=FORMATS[mime],
        preview_url=preview[0],
        preview_width=preview[1],
        preview_height=preview[2],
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
        raw_record=page,
        **fields,
    )


def _restriction(meta: dict) -> str | None:
    """Why Commons' metadata refuses the file (`NonFree` true, or any `Restrictions`), else
    None."""
    if (_text(meta, "NonFree") or "").lower() == "true":
        return "Commons marks the file as non-free (NonFree)"
    if restrictions := _text(meta, "Restrictions"):
        return f"Commons lists restrictions on the file: {restrictions}"
    return None


def _text(meta: dict, key: str) -> str | None:
    """An extmetadata value as plain text: tags removed, entities unescaped, spaces joined."""
    entry = meta.get(key)
    value = entry.get("value") if isinstance(entry, dict) else None
    if not isinstance(value, str):
        return None
    text = _SPACES.sub(" ", html.unescape(_TAG.sub("", _BREAK_TAG.sub(" ", value)))).strip()
    return text or None


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
