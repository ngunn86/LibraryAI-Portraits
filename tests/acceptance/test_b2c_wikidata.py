"""Batch B2C, Neon 2.8: Wikidata works are fetched only when they're used (SRC-09, SRC-06b).

Shapes this file fixes (the rest stays as F-08's tests fix it):

- `portraits.sources.wikidata.fetch_person(client, qid, include_works=False)`: `include_works`
  is a keyword parameter defaulting to False. With False it makes only F-08's request 1 (the
  item, `wbgetentities` with `props=labels|aliases|claims`): no P50 search
  (`list=search&srsearch=haswbstatement:P50=<Q>`) and no work-titles request (`wbgetentities`
  with `props=labels`). What `works` holds then is the builder's choice (`[]`, or the P800 ids
  with no titles). With True it makes F-08's requests 1, 2 and 3 and returns the works with
  their titles, as F-08 fixes them.
- `check_id(client, qid, teacher)` and `portraits.sources.commons.commons_candidates(client,
  teacher)` make no works requests (they never read `works`).
- `search_people(client, teacher)` still returns each person with their works and titles (F-35's
  enrichment tells people apart by them).

"A works request" here is any request whose `srsearch` starts `haswbstatement:P50=`, or a
`wbgetentities` request whose `props` is `labels`.

The responses are hand-made (`tests/fixtures/b2c/README.md`), served by F-09's
`RecordedTransport`, imported read-only.
"""

from __future__ import annotations

import importlib.util
import inspect
import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
B2C = FIXTURES / "b2c"


def _load_helpers():
    name = "f09_recorded_transport"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "f09" / "recorded_transport.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_helpers()
Teacher = helpers.Teacher

BROOKS = "Q9900002201"
FILLMORE_Q = "Q9900002101"


@pytest.fixture
def wikidata():
    from portraits.sources import wikidata

    return wikidata


@pytest.fixture
def transport():
    return helpers.RecordedTransport(B2C)


@pytest.fixture
def client(tmp_path, transport):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=b2c-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=transport,
        cache_dir=tmp_path / "http-cache",
    )


def _params(url: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))


def _works_requests(transport) -> list[str]:
    out = []
    for url in transport.urls():
        p = _params(url)
        if p.get("srsearch", "").startswith("haswbstatement:P50="):
            out.append(url)
        elif p.get("action") == "wbgetentities" and p.get("props") == "labels":
            out.append(url)
    return out


def test_b2c_fetch_person_takes_include_works_false_by_default(wikidata):
    """Neon 2.8: fetch_person's include_works keyword defaults to False."""
    param = inspect.signature(wikidata.fetch_person).parameters.get("include_works")
    assert param is not None, "fetch_person has no include_works parameter"
    assert param.default is False


def test_b2c_fetch_person_makes_no_works_requests_by_default(wikidata, client, transport):
    """Neon 2.8: by default fetch_person asks only for the item."""
    person = wikidata.fetch_person(client, BROOKS)
    assert person.qid == BROOKS
    assert (person.born, person.died) == (1861, 1945)
    assert person.p18_file == "Nona Brooks.jpg"
    assert person.lcnaf_id == "n99002201"
    assert _works_requests(transport) == []
    assert len(transport.requests) == 1
    assert _params(transport.urls()[0])["props"] == "labels|aliases|claims"


def test_b2c_fetch_person_gets_the_works_when_asked(wikidata, client, transport):
    """Neon 2.8: include_works=True still brings the works, P800 and P50, with their titles."""
    person = wikidata.fetch_person(client, BROOKS, include_works=True)
    assert sorted((w.qid, w.title) for w in person.works) == [
        ("Q9900002901", "Short Talks on Truth"),
        ("Q9900002902", "Mysteries"),
    ]
    assert _works_requests(transport), "no works request was made"
    assert transport.unmatched == []


def test_b2c_check_id_makes_no_works_requests(wikidata, client, transport):
    """Neon 2.8: check_id (every teacher with an id, every sync) never asks for works."""
    result = wikidata.check_id(client, BROOKS, Teacher("Nona Brooks", [], 1861, 1945))
    assert result.accepted is True
    assert result.person.qid == BROOKS
    assert _works_requests(transport) == []
    assert len(transport.requests) == 1


def test_b2c_commons_candidates_make_no_works_requests(client, transport):
    """Neon 2.8: commons_candidates (every survey and search) never asks for works."""
    from portraits.sources import commons

    found = commons.commons_candidates(
        client, Teacher("Charles Fillmore", [], 1854, 1948, FILLMORE_Q)
    )
    assert found, "no candidates"
    assert _works_requests(transport) == []
    assert not any(urlsplit(u).netloc == "www.wikidata.org"
                   and _params(u).get("list") == "search" for u in transport.urls())


def test_b2c_search_people_still_gets_the_works(wikidata, client, transport):
    """Neon 2.8: enrichment's search still brings each person's works and titles."""
    found = wikidata.search_people(client, Teacher("Nona Brooks", [], 1861, 1945))
    assert [p.qid for p in found] == [BROOKS]
    assert sorted(w.title for w in found[0].works) == ["Mysteries", "Short Talks on Truth"]
    assert _works_requests(transport)
