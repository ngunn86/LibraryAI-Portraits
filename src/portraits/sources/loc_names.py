"""The LoC name authority on id.loc.gov: read a name record, search names (IN-13, SRC-06b)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from portraits.net.client import HttpStatusError

BASE = "https://id.loc.gov/authorities/names"
RECORD_ID = "http://id.loc.gov/authorities/names/{id}"  # id.loc.gov may also write it in https
LABEL = "http://www.loc.gov/mads/rdf/v1#authoritativeLabel"
SEARCH_COUNT = 50

_LCNAF = re.compile(r"n[a-z]?[0-9]+")
# A heading's last part: "1854-1948", also "1854-" or "-1948" (one year unknown).
_DATES = re.compile(r"([0-9]{3,4})?-([0-9]{3,4})?")


class NameNotFoundError(Exception):
    """id.loc.gov has no record with that id."""


@dataclass(frozen=True)
class LocName:
    lcnaf_id: str
    heading: str
    born: int | None
    died: int | None


def fetch_name(client: Any, lcnaf_id: str) -> LocName:
    """The name record `lcnaf_id`, from its JSON-LD; a 404 raises NameNotFoundError."""
    if not isinstance(lcnaf_id, str) or not _LCNAF.fullmatch(lcnaf_id):
        raise ValueError(f"not a LoC name id: {lcnaf_id!r}")
    try:
        data = client.get_json(f"{BASE}/{lcnaf_id}.json")
    except HttpStatusError as e:
        if e.status == 404:
            raise NameNotFoundError(lcnaf_id) from None
        raise
    wanted = RECORD_ID.format(id=lcnaf_id)
    wanted = {wanted, "https://" + wanted.removeprefix("http://")}
    for node in data if isinstance(data, list) else []:
        if isinstance(node, dict) and node.get("@id") in wanted:
            for label in node.get(LABEL) or []:
                value = label.get("@value") if isinstance(label, dict) else None
                if isinstance(value, str) and value.strip():
                    return _name(lcnaf_id, value)
    raise NameNotFoundError(lcnaf_id)


def search_names(client: Any, name: str) -> list[LocName]:
    """Every personal-name hit of id.loc.gov's suggest2 keyword search, in its order."""
    params = {"q": name, "searchtype": "keyword", "rdftype": "PersonalName",
              "count": str(SEARCH_COUNT)}
    data = client.get_json(f"{BASE}/suggest2?{urlencode(params)}")
    found = []
    for hit in (data.get("hits") if isinstance(data, dict) else None) or []:
        if not isinstance(hit, dict):
            continue
        heading = hit.get("aLabel")
        token = hit.get("token") or str(hit.get("uri") or "").rstrip("/").rsplit("/", 1)[-1]
        if isinstance(heading, str) and heading.strip() and _LCNAF.fullmatch(str(token)):
            found.append(_name(str(token), heading))
    return found


def heading_name(heading: str) -> str:
    """The heading as a plain name: dates dropped, `Surname, Forename` as `Forename Surname`."""
    parts = [p.strip() for p in heading.split(",")]
    last = parts[-1].removesuffix(".").strip()  # a MARC full stop after the dates
    if len(parts) > 1 and _DATES.fullmatch(last) and any(c.isdigit() for c in last):
        parts = parts[:-1]
    parts = [p for p in parts if p]
    if len(parts) < 2:
        return " ".join(parts)
    return " ".join([*parts[1:], parts[0]])


def _name(lcnaf_id: str, heading: str) -> LocName:
    born = died = None
    last = heading.rsplit(",", 1)[-1].strip().removesuffix(".").strip()  # MARC full stop
    match = _DATES.fullmatch(last) if "," in heading else None
    if match:
        born = int(match.group(1)) if match.group(1) else None
        died = int(match.group(2)) if match.group(2) else None
    return LocName(lcnaf_id=lcnaf_id, heading=heading, born=born, died=died)
