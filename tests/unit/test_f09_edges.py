"""F-09 builder's unit tests: preview widths, titles, metadata text and the registry's errors."""

from __future__ import annotations

import sys
import textwrap

import pytest

from portraits.sources import commons
from portraits.sources.registry import FoundCandidate, load_sources


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        ((2400, 3000), 1280),  # 1280 x 1600 exactly
        ((4000, 3000), 1280),
        ((3000, 4500), 960),
        ((1800, 2400), 960),  # 1280 would be 1707 tall
        ((1200, 2400), 500),  # 960 would be 1920 tall
        ((1700, 1000), 1280),  # wide: never a width as large as the file
        ((1000, 20000), 60),  # very tall: 60 x 1200
        ((10, 5000), None),  # no standard width narrower than the file fits
        ((100, 50000), None),  # 60 wide would be 30,000 tall
    ],
)
def test_f09_preview_width(size, expected):
    assert commons.preview_width(*size) == expected


def test_f09_fits_as_preview():
    assert commons.fits_as_preview(1600, 1600)
    assert commons.fits_as_preview(1200, 1500)
    assert not commons.fits_as_preview(1601, 10)
    assert not commons.fits_as_preview(10, 5000)


def test_f09_file_title_forms():
    assert commons.file_title("Charles Fillmore.jpg") == "File:Charles Fillmore.jpg"
    assert commons.file_title("File:Charles_Fillmore.jpg") == "File:Charles Fillmore.jpg"
    assert commons.file_title(" file:Charles Fillmore.jpg ") == "File:Charles Fillmore.jpg"


def test_f09_metadata_text():
    meta = {
        "A": {"value": "<a href='x'>Fred</a> <i>Hart</i>sook"},
        "B": {"value": "Line one<br/>line two &amp; three"},
        "C": {"value": "   "},
        "D": {"value": 7},
        "E": "not a dict",
    }
    assert commons._text(meta, "A") == "Fred Hartsook"
    assert commons._text(meta, "B") == "Line one line two & three"
    assert commons._text(meta, "C") is None
    assert commons._text(meta, "D") is None
    assert commons._text(meta, "E") is None
    assert commons._text(meta, "missing") is None


def test_f09_found_candidate_marks_candidates():
    assert FoundCandidate(source="x", source_id="1", verdict="tier2").is_candidate
    assert not FoundCandidate(source="x", source_id="1", verdict="held").is_candidate


def _with_folder(monkeypatch, tmp_path, files: dict[str, str]):
    import portraits.sources.registered as registered

    for name, body in files.items():
        (tmp_path / f"{name}.py").write_text(textwrap.dedent(body), encoding="utf-8")
        sys.modules.pop(f"{registered.__name__}.{name}", None)
    monkeypatch.setattr(registered, "__path__", [str(tmp_path)])
    return [f"{registered.__name__}.{name}" for name in files]


STAND_IN = """
from portraits.sources.registry import RegisteredSource
SOURCE = RegisteredSource(name="same", hosts=("www.loc.gov",),
                          find=lambda c, t: [], fetch_by_id=lambda c, i: None)
"""


def test_f09_a_module_without_source_is_an_error(monkeypatch, tmp_path):
    names = _with_folder(monkeypatch, tmp_path, {"f09u_nosource": "X = 1\n", "_f09u_skip": ""})
    try:
        with pytest.raises(TypeError, match="f09u_nosource"):
            load_sources()
    finally:
        for name in names:
            sys.modules.pop(name, None)


def test_f09_two_sources_with_one_name_is_an_error(monkeypatch, tmp_path):
    names = _with_folder(monkeypatch, tmp_path, {"f09u_one": STAND_IN, "f09u_two": STAND_IN})
    try:
        with pytest.raises(ValueError, match="same"):
            load_sources()
    finally:
        for name in names:
            sys.modules.pop(name, None)


def test_f09_underscore_modules_are_skipped(monkeypatch, tmp_path):
    names = _with_folder(monkeypatch, tmp_path, {"_f09u_private": "raise RuntimeError\n"})
    try:
        assert load_sources() == []
    finally:
        for name in names:
            sys.modules.pop(name, None)


def _info_answer(title: str, width: int, height: int, meta: dict) -> dict:
    info = {
        "size": 1000,
        "width": width,
        "height": height,
        "url": "https://upload.wikimedia.org/wikipedia/commons/x/xx/F.jpg",
        "descriptionurl": "https://commons.wikimedia.org/wiki/F.jpg",
        "mime": "image/jpeg",
        "extmetadata": {k: {"value": v} for k, v in meta.items()},
    }
    return {"query": {"pages": {"1": {"pageid": 1, "ns": 6, "title": title, "imageinfo": [info]}}}}


class _Client:
    """Answers every imageinfo request with one canned file; keeps the URLs asked."""

    def __init__(self, answer: dict):
        self.answer = answer
        self.urls: list[str] = []

    def get_json(self, url: str):
        self.urls.append(url)
        if "iiurlwidth" in url:
            raise AssertionError(f"no preview should be asked: {url}")
        return self.answer


def test_f09_fetch_by_id_of_an_allowed_file_without_a_title_takes_it_from_the_file_name():
    # Neon 5.13 (ruling 2026-12-12): no ObjectName -> the title is the cleaned file name, so the
    # file can be credited (Neon R2-10's refusal no longer applies) and stays at tier 1
    title = "File:Untitled portrait.jpg"
    client = _Client(_info_answer(title, 800, 1000, {"LicenseShortName": "Public domain"}))
    c = commons.fetch_by_id(client, title)
    assert c is not None
    assert c.verdict == "tier1"
    assert c.title == "Untitled portrait"
    assert c.credit and c.credit.startswith("Untitled portrait")
    assert len(client.urls) == 1  # the file fits: it is its own preview, no thumbnail asked


def test_f09_a_file_no_standard_width_fits_gets_no_preview():
    title = "File:Thin strip.jpg"
    client = _Client(_info_answer(title, 10, 5000, {"LicenseShortName": "CC0", "ObjectName": "S"}))
    c = commons.fetch_by_id(client, title)
    assert c is not None and c.verdict == "tier1"
    assert (c.preview_url, c.preview_width, c.preview_height) == (None, None, None)
    assert c.file_url  # the full file is never used as an over-size preview
    assert len(client.urls) == 1
