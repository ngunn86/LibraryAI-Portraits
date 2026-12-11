"""F-08 builder's unit tests: edge cases of reading Wikidata items, offline with a fake client."""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlsplit

import pytest

from portraits.sources import wikidata


@dataclass
class Teacher:
    name: str
    aliases: list[str] = field(default_factory=list)
    born: int | None = None
    died: int | None = None


def _time(year: str, precision: int = 11, rank: str = "normal") -> dict:
    return {
        "mainsnak": {
            "snaktype": "value",
            "datavalue": {"value": {"time": f"{year}-01-01T00:00:00Z", "precision": precision}},
        },
        "rank": rank,
    }


def _item(qid: str, rank: str = "normal") -> dict:
    return {"mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": qid}}}, "rank": rank}


class FakeClient:
    """Answers wbgetentities and the P50 search from dicts; records every request's params."""

    def __init__(self, entities: dict, p50: dict | None = None, error: dict | None = None):
        self.entities = entities
        self.p50 = p50 or {}
        self.error = error
        self.calls: list[dict[str, str]] = []

    def get_json(self, url: str):
        params = dict(parse_qsl(urlsplit(url).query))
        self.calls.append(params)
        if params["action"] == "query":
            qid = params["srsearch"].split("=", 1)[1]
            return {"query": {"search": [{"title": t} for t in self.p50.get(qid, [])]}}
        if self.error:
            return {"error": self.error}
        ids = params["ids"].split("|")
        return {"entities": {q: self.entities.get(q, {"id": q, "missing": ""}) for q in ids}}


def test_f08_unit_normalise_name():
    assert wikidata.normalise_name("  \u00c9mile   COU\u00c9 ") == "emile coue"
    assert wikidata.normalise_name("Zebulon Q. Nonesuch") == "zebulon q nonesuch"
    assert wikidata.normalise_name("O'Brien-Smith") == "o brien smith"


def test_f08_unit_years_prefer_preferred_skip_coarse_and_unknown_values():
    claims = {
        "P31": [_item("Q5")],
        "P569": [
            {"mainsnak": {"snaktype": "somevalue"}, "rank": "normal"},
            _time("+1850", precision=8),  # a decade: too coarse
            _time("+1851"),
            _time("+1852", rank="preferred"),
        ],
        "P570": [_time("-0044", precision=9)],
    }
    client = FakeClient({"Q1": {"id": "Q1", "claims": claims}})
    person = wikidata.fetch_person(client, "Q1")
    assert (person.born, person.died) == (1852, -44)
    assert person.is_human


def test_f08_unit_deprecated_human_claim_doesnt_count():
    client = FakeClient({"Q1": {"id": "Q1", "claims": {"P31": [_item("Q5", "deprecated")]}}})
    assert wikidata.check_id(client, "Q1", Teacher("X")).reason == "not_human"


def test_f08_unit_no_such_entity_error_is_not_found():
    client = FakeClient({}, error={"code": "no-such-entity"})
    assert wikidata.check_id(client, "Q1", Teacher("X")).reason == "not_found"


def test_f08_unit_other_api_errors_raise():
    client = FakeClient({}, error={"code": "maxlag"})
    with pytest.raises(wikidata.WikidataError):
        wikidata.fetch_person(client, "Q1")


def test_f08_unit_a_malformed_id_is_refused_before_any_request():
    client = FakeClient({})
    for bad in ("", "q12", "Q", "Q0", "Q12|Q13", "P31"):
        with pytest.raises(ValueError):
            wikidata.fetch_person(client, bad)
    assert client.calls == []


def test_f08_unit_work_titles_are_fetched_fifty_at_a_time_in_numeric_order():
    works = [f"Q{n}" for n in range(100, 175)]
    entities = {"Q1": {"id": "Q1", "claims": {"P31": [_item("Q5")], "P800": [_item("Q9")]}}}
    entities.update({q: {"labels": {"en": {"value": f"Book {q}"}}} for q in works})
    client = FakeClient(entities, p50={"Q1": works})
    person = wikidata.fetch_person(client, "Q1", include_works=True)
    assert [w.qid for w in person.works] == ["Q9", *works]
    assert person.works[0].title is None  # Q9 has no label
    assert person.works[1].title == "Book Q100"
    batches = [c["ids"].split("|") for c in client.calls if c.get("props") == "labels"]
    assert [len(b) for b in batches] == [50, 26]


def test_f08_unit_aliases_are_kept_once_across_languages():
    entity = {
        "id": "Q1",
        "aliases": {"en": [{"value": "A"}, {"value": "B"}], "de": [{"value": "A"}, {"value": "C"}]},
        "claims": {},
    }
    person = wikidata.fetch_person(FakeClient({"Q1": entity}), "Q1")
    assert person.aliases == ["A", "B", "C"]
    assert person.works == []
