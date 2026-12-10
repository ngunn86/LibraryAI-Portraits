"""F-34's checks, part 2: Wellcome joins F-09's source registry (SRC-03, AC-06).

Shapes this file fixes (F-09's tests fix `RegisteredSource` and `load_sources`):

- `portraits.sources.registered.wellcome.SOURCE` is a `RegisteredSource` with `name`
  `"wellcome"`, `hosts` exactly `api.wellcomecollection.org` and `iiif.wellcomecollection.org`,
  `find` giving what `portraits.sources.wellcome.wellcome_candidates` gives, and `fetch_by_id`
  reading one work by its Wellcome work id, as in test_f34_wellcome.py.
- `load_sources()` includes it, with no other file edited.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f34"


def _load_helpers():
    name = "f34_recorded_transport"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "recorded_transport.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_helpers()

COUE = helpers.Teacher("Émile Coué", [], 1857, 1926, None, "n99034002")


@pytest.fixture
def transport():
    return helpers.RecordedTransport(FIXTURES)


@pytest.fixture
def client(tmp_path, transport):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f34-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    return make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=transport,
        cache_dir=tmp_path / "http-cache",
    )


def test_f34_load_sources_includes_wellcome_with_its_hosts():
    from portraits.sources.registry import RegisteredSource, load_sources

    sources = {s.name: s for s in load_sources()}
    assert "wellcome" in sources
    source = sources["wellcome"]
    assert isinstance(source, RegisteredSource)
    assert set(source.hosts) == {"api.wellcomecollection.org", "iiif.wellcomecollection.org"}
    assert callable(source.find) and callable(source.fetch_by_id)


def test_f34_the_wellcome_source_finds_what_wellcome_candidates_finds(client):
    from portraits.sources import wellcome
    from portraits.sources.registered import wellcome as registered_wellcome

    source = registered_wellcome.SOURCE
    assert source.name == "wellcome"
    found = source.find(client, COUE)
    direct = wellcome.wellcome_candidates(client, COUE)
    key = lambda c: (c.source_id, c.matched_by, c.verdict)  # noqa: E731
    assert sorted(map(key, found)) == sorted(map(key, direct))
    assert {c.source_id for c in found} == {"f34coe03", "f34coe02"}


def test_f34_fetch_by_id_through_the_registry_reads_one_work_with_its_licence_classified(
    client, transport
):
    from portraits.sources.registry import load_sources

    source = next(s for s in load_sources() if s.name == "wellcome")
    c = source.fetch_by_id(client, "f34coe03")
    assert c is not None
    assert c.source == "wellcome"
    assert c.source_id == "f34coe03"
    assert c.matched_by == "owner_link"
    assert (c.verdict, c.licence, c.licence_kind, c.licence_tier) == (
        "tier1",
        "CC0 1.0 Universal",
        "cc0",
        1,
    )
    assert source.fetch_by_id(client, "f34gone1") is None
    assert transport.unmatched == []
