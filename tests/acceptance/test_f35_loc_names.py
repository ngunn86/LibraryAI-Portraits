"""F-35 acceptance tests, part 1: the LoC name authority on id.loc.gov (IN-13, SRC-06b step 2).

Shapes this file fixes (the card names the module and the two functions; the rest is the plainest
choice, fixed here; part 2, test_f35_enrich.py, fixes the enrichment and the sync step):

- Module `portraits.sources.loc_names` (`src/portraits/sources/loc_names.py`), with:
  - `fetch_name(client, lcnaf_id) -> LocName`: exactly one request, a GET of
    `https://id.loc.gov/authorities/names/<lcnaf_id>.json`. The answer is id.loc.gov's JSON-LD:
    a JSON array of nodes; the record is the node whose `@id` is
    `http://id.loc.gov/authorities/names/<lcnaf_id>`, and its heading is the first `@value` of
    that node's `http://www.loc.gov/mads/rdf/v1#authoritativeLabel`. Other nodes (the real-world
    object, its birth and death date nodes) may be ignored. A 404 raises `NameNotFoundError`
    (defined in the module).
  - `search_names(client, name) -> list[LocName]`: exactly one request, a GET of
    `https://id.loc.gov/authorities/names/suggest2` with the query parameters `q=<name>` (the
    name exactly as given), `searchtype=keyword`, `rdftype=PersonalName` and `count=50` (in any
    order; matched decoded, as F-06's replay matches). The answer is suggest2's JSON object; each
    of its `hits` gives one `LocName`: the heading from `aLabel`, the id from `token` (the last
    segment of `uri` is the same). Every hit is returned, in the answer's order, with no name
    filtering and no further request per hit; no hits gives `[]`.
  - `LocName` with `lcnaf_id: str`, `heading: str` (as LoC writes it, e.g. `"Fillmore, Charles,
    1854-1948"`), `born: int | None` and `died: int | None`, the years read from the heading's
    last part (`1854-1948`); a heading with no dates gives `None` for both.
- `client` is F-06's `HttpClient` (live mode over a mock transport; nothing reaches the network,
  and a fake clock absorbs LoC's pacing). Every request goes through it.

The responses are hand-made (see tests/fixtures/f35/README.md): the workspace couldn't reach
id.loc.gov.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f35"


def _helpers():
    name = "f35_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "f35_helpers.py")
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


def test_f35_fetch_name_reads_a_loc_name_record_with_its_heading_and_life_dates(
    client, transport
):
    from portraits.sources.loc_names import fetch_name

    record = fetch_name(client, "n80003507")

    assert record.lcnaf_id == "n80003507"
    assert record.heading == "Fillmore, Charles, 1854-1948"
    assert (record.born, record.died) == (1854, 1948)
    assert transport.urls() == ["https://id.loc.gov/authorities/names/n80003507.json"]
    assert transport.requests[0].method == "GET"


def test_f35_fetch_name_of_a_missing_record_raises_name_not_found(client, transport):
    from portraits.sources.loc_names import NameNotFoundError, fetch_name

    with pytest.raises(NameNotFoundError):
        fetch_name(client, "n80003598")
    assert transport.unexpected == []


def test_f35_search_names_returns_every_hit_with_its_id_heading_and_years(client, transport):
    from portraits.sources.loc_names import search_names

    found = search_names(client, "Charles Fillmore")

    assert [(r.lcnaf_id, r.heading, r.born, r.died) for r in found] == [
        ("n80003507", "Fillmore, Charles, 1854-1948", 1854, 1948),
        ("n80003508", "Fillmore, Charles J., 1929-2014", 1929, 2014),
        ("n80003510", "Fillmore, Charles W.", None, None),  # an undated heading
    ]
    # One request, to suggest2, with the name exactly as given.
    assert len(transport.requests) == 1
    request = transport.requests[0]
    assert request.method == "GET"
    assert request.url.host == "id.loc.gov"
    assert request.url.path == "/authorities/names/suggest2"
    assert transport.params()[0] == {
        "q": "Charles Fillmore",
        "searchtype": "keyword",
        "rdftype": "PersonalName",
        "count": "50",
    }


def test_f35_search_names_with_no_hits_returns_an_empty_list(client, transport):
    from portraits.sources.loc_names import search_names

    assert search_names(client, "Zebulon Q. Nonesuch") == []
    assert len(transport.requests) == 1
    assert transport.unexpected == []
