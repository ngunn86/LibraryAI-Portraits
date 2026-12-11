"""F-09's checks, part 2: the source registry every source joins (SRC-03, AC-06).

Shapes this file fixes (the card names `load_sources`, `RegisteredSource`'s four fields and the
folder; the rest is the test author's plainest choice):

- `portraits.sources.registry.RegisteredSource`: built with the keywords `name` (str), `hosts`
  (a collection of host names), `find` (`find(client, teacher) -> list[FoundCandidate]`) and
  `fetch_by_id` (`fetch_by_id(client, item_id) -> FoundCandidate | None`), and readable by those
  attribute names.
- `portraits.sources.registry.load_sources() -> list[RegisteredSource]`: imports every module in
  the package `portraits.sources.registered` (found with `pkgutil.iter_modules` over the package's
  `__path__`; names starting with `_` skipped) and returns each module's `SOURCE`, sorted by
  `name`. It isn't cached: each call reads the folder again.
- `portraits.sources.registered.commons.SOURCE`: `name` `"commons"`, `hosts` exactly
  `www.wikidata.org` (the P18), `commons.wikimedia.org` and `upload.wikimedia.org` (files and
  previews), `find` giving what `commons.commons_candidates` gives, and `fetch_by_id` reading one
  file by its `File:<title>` (SRC-04's form), as in test_f09_commons.py.

A new source is added by one file in the folder; here the test adds a folder holding a module to
the package's `__path__` for the length of one test, so nothing is written into the tree.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import textwrap
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f09"

# SRC-01's source hosts (the client's allowlist, less GitHub, the library and the models).
SOURCE_HOSTS = {
    "www.wikidata.org",
    "commons.wikimedia.org",
    "upload.wikimedia.org",
    "thumb.wikimedia.org",
    "www.loc.gov",
    "loc.gov",
    "tile.loc.gov",
    "id.loc.gov",
    "api.wellcomecollection.org",
    "iiif.wellcomecollection.org",
}


def _load_helpers():
    name = "f09_recorded_transport"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "recorded_transport.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_helpers()

FILLMORE = helpers.Teacher("Charles Fillmore", [], 1854, 1948, "Q9900001101")
FAKE = "f09_stand_in_source"


@pytest.fixture
def transport():
    return helpers.RecordedTransport(FIXTURES)


@pytest.fixture
def client(tmp_path, transport):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f09-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=transport,
        cache_dir=tmp_path / "http-cache",
    )


def test_f09_load_sources_returns_every_source_in_registered():
    from portraits.sources.registry import RegisteredSource, load_sources

    sources = load_sources()
    names = [s.name for s in sources]
    assert "commons" in names
    assert names == sorted(names)
    assert len(names) == len(set(names))
    for s in sources:
        assert isinstance(s, RegisteredSource), s
        assert callable(s.find) and callable(s.fetch_by_id), s.name
        assert set(s.hosts) and set(s.hosts) <= SOURCE_HOSTS, (s.name, s.hosts)

    commons = next(s for s in sources if s.name == "commons")
    assert set(commons.hosts) == {
        "www.wikidata.org",
        "commons.wikimedia.org",
        "upload.wikimedia.org",
        "thumb.wikimedia.org",
    }


def test_f09_a_new_module_in_registered_is_picked_up_without_editing_any_other_file(
    tmp_path, monkeypatch
):
    import portraits.sources.registered as registered
    from portraits.sources.registry import load_sources

    folder = tmp_path / "more_sources"
    folder.mkdir()
    (folder / f"{FAKE}.py").write_text(
        textwrap.dedent(
            """
            from portraits.sources.registry import RegisteredSource


            def _find(client, teacher):
                return []


            def _fetch_by_id(client, item_id):
                return None


            SOURCE = RegisteredSource(
                name="aaa-stand-in",
                hosts=("www.loc.gov",),
                find=_find,
                fetch_by_id=_fetch_by_id,
            )
            """
        ),
        encoding="utf-8",
    )
    before = [s.name for s in load_sources()]
    module_name = f"{registered.__name__}.{FAKE}"
    try:
        with monkeypatch.context() as m:
            m.setattr(registered, "__path__", [*registered.__path__, str(folder)])
            names = [s.name for s in load_sources()]
            assert "aaa-stand-in" in names
            assert "commons" in names
            assert names == sorted(names)
            assert names[0] == "aaa-stand-in"
        # the folder gone again: the next call doesn't remember it
        assert [s.name for s in load_sources()] == before
    finally:
        sys.modules.pop(module_name, None)


def test_f09_the_commons_source_finds_what_commons_candidates_finds(client):
    from portraits.sources import commons
    from portraits.sources.registered import commons as registered_commons

    source = registered_commons.SOURCE
    assert source.name == "commons"
    found = source.find(client, FILLMORE)
    direct = commons.commons_candidates(client, FILLMORE)
    assert [(c.source_id, c.matched_by, c.verdict) for c in found] == [
        (c.source_id, c.matched_by, c.verdict) for c in direct
    ]
    assert found[0].matched_by == "wikidata_p18"


def test_f09_commons_fetch_by_id_through_the_registry_reads_one_file_with_its_licence_classified(
    client, transport
):
    from portraits.sources.registry import load_sources

    source = next(s for s in load_sources() if s.name == "commons")
    c = source.fetch_by_id(client, "File:Charles Fillmore.jpg")
    assert c is not None
    assert c.source_id == "File:Charles Fillmore.jpg"
    assert c.matched_by == "owner_link"
    assert (c.verdict, c.licence, c.licence_kind, c.licence_tier) == (
        "tier1",
        "Public domain",
        "public_domain",
        1,
    )
    assert (c.preview_width, c.preview_height) == (1280, 1600)
    assert source.fetch_by_id(client, "File:No such portrait.jpg") is None
    assert transport.unmatched == []
