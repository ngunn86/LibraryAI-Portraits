"""F-54 (Phase 2 gate), check 2: every request in every Phase 2 recording went to a host on
SRC-01's list.

"Every Phase 2 recording" is every `tests/fixtures/<card>/record.json` (its `urls`, and its
`traps` when it has any) and every `tests/fixtures/<card>/recorded/*.json` (its `url`, and its
`final_url` when it has one), for the Phase 2 cards in `PHASE_2_CARDS_WITH_RECORDINGS` (ruling
2026-12-12). Each URL is put to **the client's own allowlist check**: F-06's client in replay mode
over an empty folder checks the host before it looks for a recording, so an allowed URL raises
`NoRecordingError` and a refused one `HostNotAllowedError`, and nothing is sent either way. The
hosts are also compared with SRC-01's list as the spec writes it.

The registered sources' own `hosts` (F-09's `RegisteredSource.hosts`) are checked the same way.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PHASE_2_CARDS_WITH_RECORDINGS = {"f08", "f09", "f10", "f31", "f34", "f35", "f38", "f54"}

# SRC-01's hosts as `brain/spec/requirements.md` lists them (the library's host and loopback
# aside, which no Phase 2 recording uses).
SRC_01_HOSTS = {
    "www.wikidata.org", "commons.wikimedia.org", "upload.wikimedia.org", "thumb.wikimedia.org",
    "www.loc.gov", "loc.gov", "tile.loc.gov", "id.loc.gov",
    "api.wellcomecollection.org", "iiif.wellcomecollection.org",
    "api.github.com",
}


def _recorded_urls() -> dict[str, list[str]]:
    """file (relative to tests/fixtures) -> the request URLs it holds."""
    out: dict[str, list[str]] = {}
    for path in sorted(FIXTURES.glob("*/record.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        traps = doc.get("traps") if isinstance(doc.get("traps"), list) else []
        out[str(path.relative_to(FIXTURES))] = [*doc.get("urls", []), *traps]
    for path in sorted(FIXTURES.glob("*/recorded/*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        urls = [doc["url"]]
        if doc.get("final_url"):
            urls.append(doc["final_url"])
        out[str(path.relative_to(FIXTURES))] = urls
    return out


@pytest.fixture
def check(tmp_path):
    """`check(url)`: True when the client's allowlist lets it through, False when it refuses."""
    from portraits.config import load_settings, read_env
    from portraits.net.client import HostNotAllowedError, NoRecordingError, make_http_client

    env_file = tmp_path / "env"
    env_file.write_text("USER_AGENT_CONTACT=f54-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    empty = tmp_path / "no-recordings"
    empty.mkdir()
    client = make_http_client(load_settings(), read_env(env_file), mode="replay",
                              fixture_dir=empty, cache_dir=tmp_path / "http-cache")

    def allowed(url: str) -> bool:
        try:
            client.get(url)
        except NoRecordingError:
            return True
        except HostNotAllowedError:
            return False
        raise AssertionError(f"replay over an empty folder answered {url}")

    return allowed


def test_f54_every_request_in_every_phase_2_recording_went_to_a_host_on_src_01s_list(check):
    # the Phase 2 cards' recordings only (ruling 2026-12-12): later cards record hosts that are
    # on the allowlist only when configured (the library's host, openrouter.ai)
    recordings = {name: urls for name, urls in _recorded_urls().items()
                  if name.split("/", 1)[0] in PHASE_2_CARDS_WITH_RECORDINGS}
    cards = {name.split("/", 1)[0] for name in recordings}
    assert PHASE_2_CARDS_WITH_RECORDINGS <= cards, "a card's recordings weren't found"
    total = sum(len(urls) for urls in recordings.values())
    assert total > 200

    refused = [(name, url) for name, urls in recordings.items() for url in urls
               if not check(url)]
    assert refused == []
    off_list = sorted({urlsplit(u).hostname for urls in recordings.values() for u in urls}
                      - SRC_01_HOSTS)
    assert off_list == []


def test_f54_the_allowlist_check_refuses_a_host_off_the_list(check):
    # The check above isn't vacuous: the same check refuses what SRC-01 leaves out.
    assert not check("https://archive.org/advancedsearch.php?q=fillmore")
    assert not check("https://api.dp.la/v2/items?q=fillmore")
    assert not check("http://www.loc.gov/photos/?q=fillmore")  # https only
    assert check("https://www.loc.gov/photos/?q=fillmore")


def test_f54_every_registered_sources_hosts_are_on_the_allowlist(check):
    from portraits.sources.registry import load_sources

    for source in load_sources():
        for host in source.hosts:
            assert host in SRC_01_HOSTS, (source.name, host)
            assert check(f"https://{host}/"), (source.name, host)
