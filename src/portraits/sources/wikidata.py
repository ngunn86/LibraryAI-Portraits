"""Wikidata: read an item, check a given id, search for a missing one (SRC-03, SRC-06)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, replace
from typing import Any, Protocol
from urllib.parse import urlencode

API = "https://www.wikidata.org/w/api.php"
HUMAN = "Q5"
YEAR_PRECISION = 9  # Wikidata's precision for a year; finer is larger
BATCH = 50  # wbgetentities takes at most 50 ids a request
SEARCH_LIMIT = 50

_QID = re.compile(r"Q[1-9][0-9]*")
_SPACES = re.compile(r"\s+")


class WikidataError(Exception):
    """Wikidata answered with an error the module can't read past."""


class ItemNotFoundError(WikidataError):
    """Wikidata says the item doesn't exist."""


class TeacherLike(Protocol):
    name: str
    aliases: list[str]
    born: int | None
    died: int | None


@dataclass(frozen=True)
class WikidataWork:
    qid: str
    title: str | None


@dataclass(frozen=True)
class WikidataPerson:
    qid: str
    labels: dict[str, str]
    aliases: list[str]
    born: int | None
    died: int | None
    p18_file: str | None
    lcnaf_id: str | None
    is_human: bool
    works: list[WikidataWork] = field(default_factory=list)


@dataclass(frozen=True)
class IdCheck:
    accepted: bool
    reason: str | None  # None when accepted; "not_found", "not_human" or "years_disagree"
    person: WikidataPerson | None


# --- public ---------------------------------------------------------------------------------


def fetch_person(client: Any, qid: str, include_works: bool = False) -> WikidataPerson:
    """The item; with `include_works`, also its works (P800 and items whose author, P50, it
    is) with their titles. Without it, `works` is empty and no works requests are made."""
    person = _fetch_entity(client, qid)
    if include_works:
        return _with_works(client, person)
    return replace(person, works=[])


def check_id(client: Any, qid: str, teacher: TeacherLike) -> IdCheck:
    """SRC-06a: a human, and equal to every year the teacher has."""
    try:
        person = fetch_person(client, qid)
    except ItemNotFoundError:
        return IdCheck(False, "not_found", None)
    if not person.is_human:
        return IdCheck(False, "not_human", person)
    if not _years_agree(person, teacher):
        return IdCheck(False, "years_disagree", person)
    return IdCheck(True, None, person)


def search_people(client: Any, teacher: TeacherLike) -> list[WikidataPerson]:
    """SRC-06b step 1: humans named like the teacher with both years, matching any they have.

    Several people may come back; telling them apart is F-35's job."""
    names = _teacher_names(teacher)
    wanted = {normalise_name(n) for n in names} - {""}
    hits: list[str] = []
    for name in names:
        for qid in _search_ids(client, name):
            if qid not in hits:
                hits.append(qid)
    found = []
    for qid in hits:
        try:
            person = _fetch_entity(client, qid)
        except ItemNotFoundError:  # deleted between the search and the fetch
            continue
        if not person.is_human or person.born is None or person.died is None:
            continue
        names_there = {normalise_name(n) for n in [*person.labels.values(), *person.aliases]}
        if not names_there & wanted or not _years_agree(person, teacher):
            continue
        found.append(_with_works(client, person))
    return found


def normalise_name(name: str) -> str:
    """Accents dropped, case-folded, punctuation as spaces, runs of spaces as one, trimmed."""
    decomposed = unicodedata.normalize("NFKD", name)
    chars = []
    for ch in decomposed:
        category = unicodedata.category(ch)
        if category.startswith("M"):
            continue
        chars.append(" " if category.startswith("P") else ch)
    return _SPACES.sub(" ", "".join(chars).casefold()).strip()


# --- requests -------------------------------------------------------------------------------


def _get(client: Any, params: dict[str, str]) -> dict:
    data = client.get_json(f"{API}?{urlencode(params)}")
    if not isinstance(data, dict):
        raise WikidataError("Wikidata's answer isn't a JSON object")
    return data


def _check_qid(qid: str) -> str:
    if not isinstance(qid, str) or not _QID.fullmatch(qid):
        raise ValueError(f"not a Wikidata item id: {qid!r}")
    return qid


def _fetch_entity(client: Any, qid: str) -> WikidataPerson:
    qid = _check_qid(qid)
    data = _get(
        client,
        {
            "action": "wbgetentities",
            "format": "json",
            "ids": qid,
            "props": "labels|aliases|claims",
            "languages": "en|mul",
        },
    )
    error = data.get("error")
    if error:
        if error.get("code") == "no-such-entity":
            raise ItemNotFoundError(qid)
        raise WikidataError(f"Wikidata refused {qid}: {error.get('code')}")
    entity = (data.get("entities") or {}).get(qid)
    if not isinstance(entity, dict) or "missing" in entity:
        raise ItemNotFoundError(qid)
    return _person(qid, entity)


def _search_ids(client: Any, name: str) -> list[str]:
    data = _get(
        client,
        {
            "action": "wbsearchentities",
            "format": "json",
            "search": name,
            "language": "en",
            "type": "item",
            "limit": str(SEARCH_LIMIT),
        },
    )
    return [h["id"] for h in data.get("search") or [] if _QID.fullmatch(str(h.get("id", "")))]


def _p50_ids(client: Any, qid: str) -> list[str]:
    """Items whose author (P50) is `qid`, from Wikidata's own search (SRC-06b)."""
    data = _get(
        client,
        {
            "action": "query",
            "format": "json",
            "list": "search",
            "srsearch": f"haswbstatement:P50={qid}",
            "srnamespace": "0",
            "srlimit": str(SEARCH_LIMIT),
        },
    )
    results = (data.get("query") or {}).get("search") or []
    return [r["title"] for r in results if _QID.fullmatch(str(r.get("title", "")))]


def _titles(client: Any, qids: list[str]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for start in range(0, len(qids), BATCH):
        chunk = qids[start : start + BATCH]
        data = _get(
            client,
            {
                "action": "wbgetentities",
                "format": "json",
                "ids": "|".join(chunk),
                "props": "labels",
                "languages": "en|mul",
            },
        )
        entities = data.get("entities") or {}
        for qid in chunk:
            labels = _labels((entities.get(qid) or {}).get("labels"))
            out[qid] = labels.get("en") or labels.get("mul")
    return out


def _with_works(client: Any, person: WikidataPerson) -> WikidataPerson:
    notable = person.works  # P800 values, without titles yet
    ids = {w.qid for w in notable} | set(_p50_ids(client, person.qid))
    if not ids:
        return person
    ordered = sorted(ids, key=lambda q: int(q[1:]))
    titles = _titles(client, ordered)
    works = [WikidataWork(q, titles.get(q)) for q in ordered]
    return WikidataPerson(
        qid=person.qid,
        labels=person.labels,
        aliases=person.aliases,
        born=person.born,
        died=person.died,
        p18_file=person.p18_file,
        lcnaf_id=person.lcnaf_id,
        is_human=person.is_human,
        works=works,
    )


# --- reading an entity ----------------------------------------------------------------------


def _person(qid: str, entity: dict) -> WikidataPerson:
    claims = entity.get("claims") or {}
    aliases: list[str] = []
    for values in (entity.get("aliases") or {}).values():
        for alias in values or []:
            value = alias.get("value") if isinstance(alias, dict) else None
            if value and value not in aliases:
                aliases.append(value)
    p800 = []
    for value in _values(claims, "P800"):
        target = value.get("id") if isinstance(value, dict) else None
        if isinstance(target, str) and _QID.fullmatch(target) and target not in p800:
            p800.append(target)
    p18 = _best(claims, "P18")
    lcnaf = _best(claims, "P244")
    return WikidataPerson(
        qid=qid,
        labels=_labels(entity.get("labels")),
        aliases=aliases,
        born=_year(claims, "P569"),
        died=_year(claims, "P570"),
        p18_file=p18 if isinstance(p18, str) else None,
        lcnaf_id=lcnaf if isinstance(lcnaf, str) else None,
        is_human=any(isinstance(v, dict) and v.get("id") == HUMAN for v in _values(claims, "P31")),
        works=[WikidataWork(q, None) for q in p800],
    )


def _labels(raw: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for lang, label in (raw or {}).items():
        value = label.get("value") if isinstance(label, dict) else None
        if value:
            out[lang] = value
    return out


def _statements(claims: dict, prop: str) -> list[dict]:
    """The property's statements that carry a value, deprecated ones dropped, preferred first."""
    kept = []
    for statement in claims.get(prop) or []:
        if not isinstance(statement, dict) or statement.get("rank") == "deprecated":
            continue
        snak = statement.get("mainsnak") or {}
        if snak.get("snaktype", "value") != "value" or "datavalue" not in snak:
            continue
        kept.append(statement)
    return sorted(kept, key=lambda s: s.get("rank") != "preferred")  # stable: keeps order


def _values(claims: dict, prop: str) -> list[Any]:
    return [s["mainsnak"]["datavalue"].get("value") for s in _statements(claims, prop)]


def _best(claims: dict, prop: str) -> Any:
    values = _values(claims, prop)
    return values[0] if values else None


def _year(claims: dict, prop: str) -> int | None:
    """The preferred (else first) date of year precision or finer, as a year."""
    for value in _values(claims, prop):
        if not isinstance(value, dict) or int(value.get("precision", 0)) < YEAR_PRECISION:
            continue
        match = re.match(r"([+-]?)(\d+)-", str(value.get("time", "")))
        if match:
            year = int(match.group(2))
            return -year if match.group(1) == "-" else year
    return None


# --- matching -------------------------------------------------------------------------------


def _teacher_names(teacher: TeacherLike) -> list[str]:
    names = []
    for name in [teacher.name, *(getattr(teacher, "aliases", None) or [])]:
        if name and name.strip() and name not in names:
            names.append(name)
    return names


def _years_agree(person: WikidataPerson, teacher: TeacherLike) -> bool:
    born = getattr(teacher, "born", None)
    died = getattr(teacher, "died", None)
    return (born is None or born == person.born) and (died is None or died == person.died)
