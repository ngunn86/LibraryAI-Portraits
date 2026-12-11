"""F-08's checks: read a Wikidata item, check a given id, search for a missing one (SRC-03, SRC-06).

Shapes this file fixes (the card names the module and the three functions; the rest is fixed here):

- Module `portraits.sources.wikidata` (`src/portraits/sources/wikidata.py`), with:
  - `fetch_person(client, qid) -> WikidataPerson`; raises `ItemNotFoundError` (defined in the
    module) when Wikidata answers that the item is missing.
  - `check_id(client, qid, teacher) -> IdCheck`, with `accepted: bool`, `reason: str | None` and
    `person: WikidataPerson | None`. Refusal reasons, checked in this order: `"not_found"` (missing
    item; `person` is None), `"not_human"` (P31 has no Q5), `"years_disagree"` (a year the teacher
    has differs from the item's, or the item lacks it). Accepted: `reason` is None, `person` is set.
  - `search_people(client, teacher) -> list[WikidataPerson]`, in any order, each person once.
  - `WikidataPerson` with `qid: str`, `labels: dict[str, str]` (language -> label), `aliases:
    list[str]` (every alias fetched, any language), `born: int | None`, `died: int | None`,
    `p18_file: str | None` (the file name as Wikidata stores it, without `File:`), `lcnaf_id: str |
    None` (P244), `is_human: bool` and `works: list[WikidataWork]`, each work with `qid: str` and
    `title: str | None` (its `en` label, else its `mul` label), once each.
- `client` is F-06's `HttpClient` from `make_http_client` (here in `live` mode over a transport
  serving the recorded responses; nothing reaches the network). The module makes every request
  through it (`get_json`/`get`) and nowhere else.
- `teacher` is any object with `name: str`, `aliases: list[str]`, `born: int | None`, `died: int |
  None` (F-02's rows and F-31's teachers carry these); the tests pass a small dataclass.

The requests, all GETs to `https://www.wikidata.org/w/api.php` (matched like F-06's replay: query
parameters in any order, decoded); `tests/fixtures/f08/record.json` lists every one:

1. one item: `action=wbgetentities&format=json&ids=<Q>&props=labels|aliases|claims&languages=en|mul`
   (one id per request);
2. works by P50: `action=query&format=json&list=search&srsearch=haswbstatement:P50=<Q>`
   `&srnamespace=0&srlimit=50` (Wikidata's own search; never the query service);
3. work titles: `action=wbgetentities&format=json&ids=<W1|W2|...>&props=labels&languages=en|mul`,
   the person's P800 values and P50 search results together, deduplicated, in ascending numeric
   order, at most 50 per request; not made when the person has no works;
4. a name search: `action=wbsearchentities&format=json&search=<name>&language=en&type=item`
   `&limit=50`, once for the teacher's name and once for each alias, each exactly as the teacher
   has it.

`fetch_person` makes request 1, then 2 and 3 (so every person comes with works). `search_people`
makes request 4 for each name, then fetches every hit (any hit may be fetched; all are recorded)
and keeps the humans whose label or alias, normalised, equals the teacher's name or an alias, with
both years on Wikidata and equal to any years the teacher has. Normalised: Unicode-decomposed with
accents dropped, case-folded, punctuation as spaces, runs of spaces as one, trimmed.

Years: from P569 and P570 values of year precision (9) or finer; a deprecated statement is ignored;
with several, the preferred one, else the first.

The responses are hand-made (see `tests/fixtures/f08/README.md`): the workspace couldn't reach
www.wikidata.org.
"""

from __future__ import annotations

import importlib.util
import inspect
import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f08"


def _load_helpers():
    name = "f08_recorded_transport"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "recorded_transport.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_helpers()
Teacher = helpers.Teacher

FILLMORE = "Q9900000101"
LINGUIST = "Q9900000102"
HOPKINS = "Q9900000103"
HOLMES = "Q9900000104"
COUE = "Q9900000105"
TROWARD = "Q9900000106"
EVANS = "Q9900000107"
EVANS_BIRTH_ONLY = "Q9900000108"
UNITY_SCHOOL = "Q9900000201"
FILLMORE_BOOK = "Q9900000202"
MISSING = "Q9900000999"


@pytest.fixture
def wikidata():
    from portraits.sources import wikidata

    return wikidata


@pytest.fixture
def transport():
    return helpers.RecordedTransport(FIXTURES)


@pytest.fixture
def client(tmp_path, transport):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f08-tests@example.invalid\n", encoding="utf-8")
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


def _qids(people) -> set[str]:
    return {p.qid for p in people}


# --- a good id ------------------------------------------------------------------------------


def test_f08_a_good_id_returns_its_p18_file_years_labels_aliases_and_loc_name_id(
    wikidata, client, transport
):
    person = wikidata.fetch_person(client, FILLMORE)

    assert person.qid == FILLMORE
    assert person.is_human is True
    assert person.p18_file == "Charles Fillmore.jpg"
    assert (person.born, person.died) == (1854, 1948)  # the deprecated 1855 is ignored
    assert "Charles Fillmore" in set(person.labels.values())
    assert "Charles Sherlock Fillmore" in person.aliases
    assert person.lcnaf_id == "n80000101"

    # the main example through check_id: accepted, with the person
    result = wikidata.check_id(
        client, FILLMORE, Teacher("Charles Fillmore", ["Charles Sherlock Fillmore"], 1854, 1948)
    )
    assert result.accepted is True
    assert result.reason is None
    assert result.person.qid == FILLMORE
    assert transport.unmatched == []


def test_f08_the_loc_name_id_and_p18_file_are_none_when_absent(wikidata, client):
    hopkins = wikidata.fetch_person(client, HOPKINS)
    assert hopkins.p18_file == "Emma Curtis Hopkins.jpg"
    assert hopkins.lcnaf_id is None
    assert hopkins.works == []

    holmes = wikidata.fetch_person(client, HOLMES)
    assert holmes.p18_file is None
    assert holmes.lcnaf_id == "n80000104"
    assert (holmes.born, holmes.died) == (1887, 1960)


def test_f08_year_precision_dates_and_mul_labels_are_read(wikidata, client):
    coue = wikidata.fetch_person(client, COUE, include_works=True)
    assert (coue.born, coue.died) == (1857, 1926)
    assert coue.labels.get("mul") == "Émile Coué"
    assert coue.p18_file == "Émile Coué.jpg"
    assert [w.title for w in coue.works] == ["Self Mastery Through Conscious Autosuggestion"]


# --- refusals -------------------------------------------------------------------------------


def test_f08_an_id_that_isnt_a_human_is_refused_with_the_reason(wikidata, client):
    result = wikidata.check_id(
        client, UNITY_SCHOOL, Teacher("Charles Fillmore", born=1854, died=1948)
    )
    assert result.accepted is False
    assert result.reason == "not_human"

    result = wikidata.check_id(client, FILLMORE_BOOK, Teacher("Charles Fillmore"))
    assert result.accepted is False
    assert result.reason == "not_human"


def test_f08_an_id_whose_years_disagree_with_the_teachers_is_refused_with_the_reason(
    wikidata, client
):
    for born, died in [(1854, 1950), (1855, None), (None, 1947)]:
        teacher = Teacher("Charles Fillmore", born=born, died=died)
        result = wikidata.check_id(client, FILLMORE, teacher)
        assert result.accepted is False, (born, died)
        assert result.reason == "years_disagree", (born, died)


def test_f08_only_the_years_the_teacher_has_are_compared(wikidata, client):
    for born, died in [(None, 1948), (1854, None), (None, None)]:
        teacher = Teacher("Charles Fillmore", born=born, died=died)
        result = wikidata.check_id(client, FILLMORE, teacher)
        assert result.accepted is True, (born, died)
        assert result.reason is None


def test_f08_a_missing_id_is_refused_as_not_found(wikidata, client, transport):
    with pytest.raises(wikidata.ItemNotFoundError):
        wikidata.fetch_person(client, MISSING)

    result = wikidata.check_id(client, MISSING, Teacher("Charles Fillmore"))
    assert result.accepted is False
    assert result.reason == "not_found"
    assert result.person is None
    # a missing item stops there: no works search for it
    assert not any(MISSING in _params(u).get("srsearch", "") for u in transport.urls())


# --- the search -----------------------------------------------------------------------------


def test_f08_the_search_finds_humans_whose_label_or_alias_matches_the_teachers_name_or_an_alias(
    wikidata, client
):
    # the teacher's alias matches Wikidata's label (the teacher's own name finds no one)
    teacher = Teacher("Judge Troward", ["Thomas Troward"], 1847, 1916)
    troward = wikidata.search_people(client, teacher)
    assert _qids(troward) == {TROWARD}

    # Wikidata's alias matches the teacher's name: the linguist is known as "Charles Fillmore" too
    linguist = wikidata.search_people(client, Teacher("Charles Fillmore", died=2014))
    assert _qids(linguist) == {LINGUIST}

    # normalised: accents and case don't matter ("Emile Coue" against the label "Émile Coué")
    coue = wikidata.search_people(client, Teacher("Emile Coue", born=1857, died=1926))
    assert _qids(coue) == {COUE}


def test_f08_the_search_keeps_only_people_with_both_years_on_wikidata(wikidata, client):
    found = wikidata.search_people(client, Teacher("Warren Felt Evans"))
    assert _qids(found) == {EVANS}
    assert EVANS_BIRTH_ONLY not in _qids(found)


def test_f08_any_years_the_teacher_already_has_must_match(wikidata, client):
    found = wikidata.search_people(
        client, Teacher("Charles Fillmore", ["Charles Sherlock Fillmore"], 1854, 1948)
    )
    assert _qids(found) == {FILLMORE}


def test_f08_each_person_found_comes_with_their_id_years_loc_name_id_and_works(
    wikidata, client, transport
):
    found = wikidata.search_people(client, Teacher("Charles Fillmore", born=1854, died=1948))
    assert len(found) == 1
    person = found[0]
    assert person.qid == FILLMORE
    assert (person.born, person.died) == (1854, 1948)
    assert person.lcnaf_id == "n80000101"
    # P800 (Christian Healing) and the items whose author (P50) is him; Christian Healing is in
    # both and appears once; "Talks on Truth" has only a `mul` label
    titles = sorted(w.title for w in person.works)
    assert titles == ["Christian Healing", "Prosperity", "Talks on Truth"]
    assert sorted(w.qid for w in person.works) == ["Q9900000901", "Q9900000902", "Q9900000903"]

    # the P50 works came from Wikidata's own search on www.wikidata.org
    wanted = f"haswbstatement:P50={FILLMORE}"
    p50 = [u for u in transport.urls() if _params(u).get("srsearch") == wanted]
    assert p50, "no haswbstatement:P50 search was made"
    assert all(urlsplit(u).netloc == "www.wikidata.org" for u in p50)
    assert all(_params(u).get("list") == "search" for u in p50)


def test_f08_works_are_never_looked_up_through_the_query_service(wikidata, client, transport):
    wikidata.search_people(client, Teacher("Charles Fillmore"))
    assert transport.requests
    assert {urlsplit(u).netloc for u in transport.urls()} == {"www.wikidata.org"}
    assert all(urlsplit(u).path == "/w/api.php" for u in transport.urls())

    source = inspect.getsource(wikidata).lower()
    assert "query.wikidata.org" not in source
    assert "sparql" not in source


def test_f08_no_match_returns_nothing(wikidata, client, transport):
    assert wikidata.search_people(client, Teacher("Zebulon Q. Nonesuch")) == []
    # the only request was the name search: no hit, nothing fetched
    assert [_params(u).get("action") for u in transport.urls()] == ["wbsearchentities"]


def test_f08_a_year_mismatch_returns_nothing(wikidata, client):
    # Wikidata has Emma Curtis Hopkins as 1849-1925; the teacher says 1850
    teacher = Teacher("Emma Curtis Hopkins", born=1850, died=1925)
    assert wikidata.search_people(client, teacher) == []


def test_f08_several_people_are_all_returned_for_f35_to_tell_apart(wikidata, client):
    found = wikidata.search_people(client, Teacher("Charles Fillmore"))
    # the theologian and the linguist; not the 1950 book or the hall that share the name
    assert _qids(found) == {FILLMORE, LINGUIST}
    assert len(found) == 2
    by_id = {p.qid: p for p in found}
    assert (by_id[LINGUIST].born, by_id[LINGUIST].died) == (1929, 2014)
    titles = sorted(w.title for w in by_id[LINGUIST].works)
    assert titles == ["Frame semantics", "The Case for Case"]


def test_f08_a_person_found_under_two_names_is_returned_once(wikidata, client, transport):
    found = wikidata.search_people(
        client, Teacher("Charles Fillmore", ["Charles Sherlock Fillmore"], 1854, 1948)
    )
    assert [p.qid for p in found] == [FILLMORE]
    searched = {_params(u)["search"] for u in transport.urls() if "search" in _params(u)}
    assert searched == {"Charles Fillmore", "Charles Sherlock Fillmore"}


def test_f08_every_request_goes_through_the_client(wikidata):
    source = inspect.getsource(wikidata)
    for forbidden in ("import httpx", "from httpx", "urllib.request", "import requests", "socket"):
        assert forbidden not in source, forbidden
