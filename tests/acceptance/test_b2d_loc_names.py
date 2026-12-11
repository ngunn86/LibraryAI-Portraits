"""B2D regression tests, LoC name authority part: Gemini Neon's finding 2.5 (part 4) on
`portraits.sources.loc_names`.

Shapes this file fixes (F-35's locked tests, `test_f35_loc_names.py`, fix the rest):

- A heading ending in a MARC full stop (`"Fillmore, Charles, 1854-1948."`) still gives its
  years: `fetch_name` and `search_names` read `born` 1854 and `died` 1948 from it (the full stop
  is stripped before the dates are matched). `LocName.heading` is not fixed here (kept as LoC
  writes it, or without the full stop).
- `heading_name("Fillmore, Charles, 1854-1948.")` is `"Charles Fillmore"`.
- `fetch_name` finds the record node whether its `@id` is `http://id.loc.gov/authorities/names/<id>`
  or `https://id.loc.gov/authorities/names/<id>`. The request is unchanged.

The responses are hand-made (`tests/fixtures/b2d/README.md`): the workspace can't reach id.loc.gov.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "b2d"


def _helpers():
    name = "b2d_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "b2d_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()


@pytest.fixture
def transport():
    return h.Transport()


@pytest.fixture
def client(tmp_path, transport):
    return h.make_client(tmp_path, transport)


def test_b2d_fetch_name_reads_the_years_of_a_heading_ending_in_a_full_stop(client, transport):
    """Neon 2.5 part 4: a MARC trailing period dropped both years."""
    from portraits.sources.loc_names import fetch_name

    record = fetch_name(client, "n80009001")
    assert record.lcnaf_id == "n80009001"
    assert record.heading.removesuffix(".") == "Fillmore, Charles, 1854-1948"
    assert (record.born, record.died) == (1854, 1948)
    assert transport.urls() == ["https://id.loc.gov/authorities/names/n80009001.json"]


def test_b2d_search_names_reads_the_years_of_a_heading_ending_in_a_full_stop(client):
    """Neon 2.5 part 4: the same for suggest2's `aLabel`."""
    from portraits.sources.loc_names import search_names

    hits = search_names(client, "Charles Fillmore")
    assert [(n.lcnaf_id, n.born, n.died) for n in hits] == [("n80009001", 1854, 1948)]


@pytest.mark.parametrize(
    "heading",
    ["Fillmore, Charles, 1854-1948.", "Fillmore, Charles, 1854-1948"],
)
def test_b2d_heading_name_drops_dates_ending_in_a_full_stop(heading):
    """Neon 2.5 part 4: `heading_name` strips the full stop before matching the dates."""
    from portraits.sources.loc_names import heading_name

    assert heading_name(heading) == "Charles Fillmore"


def test_b2d_fetch_name_accepts_an_https_record_id(client):
    """Neon 2.5 part 4: the record node's `@id` may be https."""
    from portraits.sources.loc_names import fetch_name

    record = fetch_name(client, "n80009002")
    assert record.heading == "Brooks, Nona L., 1861-1945"
    assert (record.born, record.died) == (1861, 1945)
