"""F-10's checks, part 2: the LoC joins F-09's source registry (SRC-03, AC-06).

Shapes this file fixes (the card names `src/portraits/sources/registered/loc.py`; F-09's tests fix
the registry):

- `portraits.sources.registered.loc.SOURCE`: F-09's `RegisteredSource` with `name` `"loc"`,
  `hosts` exactly `www.loc.gov` (searches and item records) and `tile.loc.gov` (IIIF `info.json`
  and, later, previews and files), `find` giving what `portraits.sources.loc.loc_candidates`
  gives, and `fetch_by_id` reading one item by its LoC item id, as in test_f10_loc.py.
- `portraits.sources.registry.load_sources()` (F-09) returns it, with no other file edited.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f10"


def _load_helpers():
    name = "f10_recorded_transport"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "recorded_transport.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_helpers()

FILLMORE = helpers.Teacher(
    "Charles Fillmore", ["Charles Sherlock Fillmore"], 1854, 1948, "Q9900001101", "n99900101"
)


@pytest.fixture
def transport():
    return helpers.RecordedTransport(FIXTURES, None)


@pytest.fixture
def client(tmp_path, transport):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f10-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=transport,
        clock=helpers.FakeClock(),
        cache_dir=tmp_path / "http-cache",
    )


def test_f10_load_sources_includes_the_loc():
    from portraits.sources.registry import RegisteredSource, load_sources

    sources = {s.name: s for s in load_sources()}
    assert "loc" in sources
    source = sources["loc"]
    assert isinstance(source, RegisteredSource)
    assert set(source.hosts) == {"www.loc.gov", "tile.loc.gov"}
    assert callable(source.find) and callable(source.fetch_by_id)


def test_f10_the_loc_source_finds_what_loc_candidates_finds(client):
    from portraits.sources import loc
    from portraits.sources.registered import loc as registered_loc

    source = registered_loc.SOURCE
    assert source.name == "loc"
    found = source.find(client, FILLMORE)
    direct = loc.loc_candidates(client, FILLMORE)
    assert [(c.source_id, c.matched_by, c.verdict) for c in found] == [
        (c.source_id, c.matched_by, c.verdict) for c in direct
    ]
    assert [c.source_id for c in found] == ["9990001001", "9990001005", "9990001006"]


def test_f10_loc_fetch_by_id_through_the_registry_reads_one_item_with_its_rights_classified(
    client, transport
):
    from portraits.sources.registry import load_sources

    source = next(s for s in load_sources() if s.name == "loc")
    c = source.fetch_by_id(client, "9990001006")
    assert c is not None
    assert c.source == "loc"
    assert c.source_id == "9990001006"
    assert c.matched_by == "owner_link"
    assert (c.verdict, c.licence_kind, c.licence_tier) == ("tier1", "no_known_restrictions", 1)
    assert (c.width, c.height) == (3000, 2400)
    assert (c.preview_width, c.preview_height) == (1600, 1280)
    assert source.fetch_by_id(client, "9990009999") is None
    assert transport.unmatched == []
