"""F-10 builder's unit tests: heading matching, preview sizes, the largest file and item ids."""

from __future__ import annotations

import pytest

from portraits.sources import loc

WANTED = {"charles fillmore"}


def _record(*headings, contributors=None):
    item = {"subject_headings": list(headings)}
    if contributors:
        item["contributor_names"] = contributors
    return {"item": item}


@pytest.mark.parametrize(
    "heading",
    [
        "Fillmore, Charles, 1854-1948",
        "Fillmore, Charles, 1854-1948.",
        "Fillmore, Charles, 1854-1948--Portraits.",
        {"title": "Fillmore, Charles, 1854-1948", "link": "https://example.invalid/x"},
    ],
)
def test_f10_name_and_dates_headings_match(heading):
    match = loc._match(_record(heading), None, WANTED, 1854, 1948)
    assert match is not None and match[0] == "name_dates"


@pytest.mark.parametrize(
    "heading",
    [
        "Fillmore, Charles, 1854-1949",
        "Fillmore, Charles",
        "Fillmore, Charles Jr., 1854-",
        "Charles Fillmore, 1854-1948",
    ],
)
def test_f10_other_headings_dont_match(heading):
    assert loc._match(_record(heading), None, WANTED, 1854, 1948) is None


def test_f10_contributors_never_match():
    record = _record("Portraits", contributors=["Fillmore, Charles, 1854-1948"])
    assert loc._match(record, None, WANTED, 1854, 1948) is None


@pytest.mark.parametrize(
    "link",
    [
        "http://id.loc.gov/authorities/names/n99900101",
        "https://id.loc.gov/authorities/names/n99900101.html",
        "https://id.loc.gov/authorities/names/n99900101.json",
    ],
)
def test_f10_id_links_match_in_each_form(link):
    record = _record({"title": "Fillmore, Charles", "link": link})
    assert loc._match(record, "n99900101", WANTED, None, None)[:2] == ("lcnaf_id", "n99900101")


def test_f10_an_id_that_only_starts_the_same_doesnt_match():
    record = _record({"title": "x", "link": "http://id.loc.gov/authorities/names/n999001010"})
    assert loc._match(record, "n99900101", WANTED, None, None) is None


@pytest.mark.parametrize(
    ("size", "expected"),
    [((4000, 5000), (1280, 1600)), ((3000, 2400), (1600, 1280)), ((800, 600), (800, 600))],
)
def test_f10_preview_size(size, expected):
    assert loc.preview_size(*size) == expected


def test_f10_unsized_files_without_info_go_by_bytes():
    files = [
        {"url": "a", "mime": "image/jpeg", "width": 1024, "height": 1280, "size": 160000},
        {"url": "b", "mime": "image/tiff", "width": None, "height": None, "size": 40000000},
    ]
    assert loc._largest(files, (None, None))["url"] == "b"
    assert loc._largest(files, (3000, 4000))["url"] == "b"


def test_f10_fetch_by_id_refuses_a_link_or_path():
    for bad in ("https://www.loc.gov/item/123/", "../x", ""):
        with pytest.raises(ValueError):
            loc.fetch_by_id(None, bad)
