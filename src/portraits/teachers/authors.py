"""Reads library-pipeline's authors.csv: active rows, their dates and ids, bad rows by number."""

from __future__ import annotations

import csv
import datetime
import io
import re
from dataclasses import dataclass, field

REQUIRED_COLUMNS = ("name", "status", "dates")
MAX_LIFESPAN = 120

# [0-9], not \d, so other scripts' digits never pass.
_QID = re.compile(r"Q[1-9][0-9]*")
_LCNAF = re.compile(r"n[a-z]?[0-9]+")
_SPAN = re.compile(r"([0-9]{4})-([0-9]{4})")
_DIED = re.compile(r"d\.\s*([0-9]{4})")
_BORN = re.compile(r"b\.\s*([0-9]{4})")


class AuthorsFileError(Exception):
    """The whole file is refused; `reason`: not_utf8, no_header, missing_column, no_active_rows."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass
class AuthorRow:
    """One active row that can make a teacher. `row` is the spreadsheet row (header = 1)."""

    row: int
    name: str
    aliases: list[str] = field(default_factory=list)
    born: int | None = None
    died: int | None = None
    wikidata_qid: str | None = None
    lcnaf_id: str | None = None
    key_works: list[str] = field(default_factory=list)
    notes: str = ""


@dataclass
class RowProblem:
    """An active row left out, with its spreadsheet row number and a reason code."""

    row: int
    name: str
    reason: str


@dataclass
class AuthorsRead:
    rows: list[AuthorRow] = field(default_factory=list)
    problems: list[RowProblem] = field(default_factory=list)


def parse_dates(text: str) -> tuple[int | None, int | None] | None:
    """(born, died) from `YYYY-YYYY`, `d. YYYY`, `b. YYYY` or blank; None for any other form."""
    text = text.strip()
    if not text:
        return (None, None)
    if m := _SPAN.fullmatch(text):
        return (int(m[1]), int(m[2]))
    if m := _DIED.fullmatch(text):
        return (None, int(m[1]))
    if m := _BORN.fullmatch(text):
        return (int(m[1]), None)
    return None


def parse_authors(csv_text: str | bytes, *, current_year: int | None = None) -> AuthorsRead:
    """Read the list: active rows load, bad active rows are reported, a broken file raises."""
    if isinstance(csv_text, bytes):
        try:
            csv_text = csv_text.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AuthorsFileError("not_utf8", "authors.csv is not UTF-8") from exc
    csv_text = csv_text.removeprefix("\ufeff")
    year_now = current_year if current_year is not None else datetime.date.today().year

    records = list(enumerate(csv.reader(io.StringIO(csv_text)), start=1))
    if not records or _blank(records[0][1]):
        raise AuthorsFileError("no_header", "authors.csv has no header row")
    header = [h.strip().lower() for h in records[0][1]]
    for column in REQUIRED_COLUMNS:
        if column not in header:
            raise AuthorsFileError("missing_column", f"authors.csv has no '{column}' column")
    columns = {name: i for i, name in reversed(list(enumerate(header)))}

    def cell(record: list[str], column: str) -> str:
        i = columns.get(column)
        return record[i].strip() if i is not None and i < len(record) else ""

    read = AuthorsRead()
    seen_active = False
    for number, record in records[1:]:
        if _blank(record) or cell(record, "status").lower() != "active":
            continue
        seen_active = True
        name = cell(record, "name")
        reason, dates = _check(record, cell, year_now)
        if reason:
            read.problems.append(RowProblem(row=number, name=name, reason=reason))
            continue
        read.rows.append(
            AuthorRow(
                row=number,
                name=name,
                aliases=_split(cell(record, "aliases")),
                born=dates[0],
                died=dates[1],
                wikidata_qid=cell(record, "wikidata_qid") or None,
                lcnaf_id=cell(record, "lcnaf_id") or None,
                key_works=_key_works(cell(record, "key_works")),
                notes=_notes(cell(record, "stream"), cell(record, "tier")),
            )
        )
    if not seen_active:
        raise AuthorsFileError("no_active_rows", "authors.csv has no active rows")
    return read


def _check(record, cell, year_now: int) -> tuple[str | None, tuple[int | None, int | None]]:
    """The first problem with an active row, if any, and its dates."""
    if not cell(record, "name"):
        return "missing_name", (None, None)
    dates = parse_dates(cell(record, "dates"))
    if dates is None:
        return "unreadable_date", (None, None)
    born, died = dates
    if born is not None and died is not None:
        if died < born:
            return "death_before_birth", dates
        if died - born > MAX_LIFESPAN:
            return "lifespan_over_120", dates
    if any(y is not None and y > year_now for y in dates):
        return "future_year", dates
    qid = cell(record, "wikidata_qid")
    if qid and not _QID.fullmatch(qid):
        return "bad_wikidata_qid", dates
    lcnaf = cell(record, "lcnaf_id")
    if lcnaf and not _LCNAF.fullmatch(lcnaf):
        return "bad_lcnaf_id", dates
    return None, dates


def _blank(record: list[str]) -> bool:
    return not any(c.strip() for c in record)


def _split(text: str) -> list[str]:
    return [part.strip() for part in text.split(";") if part.strip()]


def _key_works(text: str) -> list[str]:
    """Titles split on `;` outside brackets, each without its bracketed year or edition note."""
    titles, current, depth = [], [], 0
    for ch in text + ";":
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(depth - 1, 0)
        elif ch == ";" and depth == 0:
            titles.append("".join(current))
            current = []
            continue
        elif depth == 0:
            current.append(ch)
    return [" ".join(t.split()) for t in titles if t.strip()]


def _notes(stream: str, tier: str) -> str:
    """The owner-only notes (IN-05): the row's stream and tier, never used for matching."""
    parts = [f"Stream: {stream}" if stream else "", f"Tier: {tier}" if tier else ""]
    return "; ".join(p for p in parts if p)
