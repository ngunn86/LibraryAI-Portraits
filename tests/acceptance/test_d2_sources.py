"""Review batch D2, part 1: the sources' side of Neon 5.8 (LoC) and 5.13 (Commons).

Regression tests for Gemini Neon's Phase 5 audit (`brain/reviews/phase-5-gemini.md`), with the
fixes accepted in `brain/reviews/phase-5-gemini-triage.md`:

- **Neon 5.8, LoC part** (*claude*): the Library of Congress's JPEG 2000 masters aren't used as
  originals (the package contract has no `jp2`, and the LoC offers JPEG or TIFF beside them). An
  item whose files include a JP2 master and smaller JPEGs gives the largest **non-JP2** file
  (`format` `jpeg`, `mime` `image/jpeg`); an item whose only image file is a JP2 is skipped as
  having no usable file: `fetch_by_id` gives None and `loc_candidates` leaves it out.
- **Neon 5.13, Commons part:** a Commons file without an `ObjectName` (or with one that is empty
  once its tags are removed) gets a title from its file name: the Commons title without its
  `File:` namespace and without its extension (underscores, if any, as spaces)
  (`File:Charles Fillmore at Unity Farm.jpg` -> `Charles Fillmore at Unity Farm`). A file with an
  `ObjectName` keeps it. (Today such a file reached by `fetch_by_id`, with no teacher name to
  credit, is even refused for want of a credit line; with the title it gets one.)

Shapes are F-09's and F-10's (`portraits.sources.commons.fetch_by_id`,
`portraits.sources.loc.fetch_by_id` and `loc_candidates`, each giving `FoundCandidate`s), over
F-06's client in `live` mode on a recorded transport; nothing reaches the network.

Fixtures: F-09's hand-made Commons responses (`tests/fixtures/f09/`, read only; the Unity Farm
file has no `ObjectName`) and F-10's transport (`tests/fixtures/f10/recorded_transport.py`, read
only), plus this batch's hand-made responses in `tests/fixtures/d2/`: `loc/recorded/` (items
`9990002001`, JPEGs beside a JP2 master, and `9990002002`, a JP2 only, both of
`Cady, Harriet Emilie, 1848-1941`; made-up ids) and `commons/recorded/` (a public-domain file
whose `ObjectName` is only an empty tag and spaces).
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
D2 = FIXTURES / "d2"
F09 = FIXTURES / "f09"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load("d2_f10_recorded_transport", FIXTURES / "f10" / "recorded_transport.py")

CADY = helpers.Teacher("Harriet Emilie Cady", [], 1848, 1941, None, None)
MIXED = "9990002001"  # JPEGs (largest 1024 x 1280) beside a 4000 x 5000 JP2 master
JP2_ONLY = "9990002002"  # one JP2 master, nothing else
ST = "https://tile.loc.gov/storage-services/service/pnp/cph/3x99200/"

FARM = "File:Charles Fillmore at Unity Farm.jpg"  # F-09's file without ObjectName
P18 = "File:Charles Fillmore.jpg"  # F-09's file with ObjectName "Charles Fillmore"
HOPKINS_1890 = "File:Emma Curtis Hopkins in 1890.jpeg"  # ObjectName only an empty tag


def _client(tmp_path: Path, folder: Path):
    from portraits.config import load_settings, read_env
    from portraits.net.client import make_http_client

    clock = helpers.FakeClock()
    transport = helpers.RecordedTransport(folder, clock)
    env_file = tmp_path / f"env-{folder.name}"
    env_file.write_text("USER_AGENT_CONTACT=d2-tests@example.invalid\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    client = make_http_client(
        load_settings(),
        read_env(env_file),
        mode="live",
        transport=transport,
        clock=clock,
        cache_dir=tmp_path / f"http-cache-{folder.name}",
    )
    return client, transport


# --- Neon 5.8: LoC's JPEG 2000 masters aren't originals -----------------------------------------


def test_d2_loc_item_with_a_jp2_master_gives_its_largest_jpeg_not_the_jp2(tmp_path):
    """Neon 5.8 (LoC): a JP2 master beside JPEGs is never the original; the largest JPEG is."""
    from portraits.sources import loc

    client, transport = _client(tmp_path, D2 / "loc")
    c = loc.fetch_by_id(client, MIXED)
    assert c is not None
    assert c.file_url == ST + "3x99201/3x99201v.jpg"
    assert (c.width, c.height, c.bytes) == (1024, 1280, 310000)
    assert (c.mime, c.format) == ("image/jpeg", "jpeg")
    assert not str(c.file_url).endswith(".jp2")
    assert transport.unmatched == []


def test_d2_loc_jp2_only_item_is_skipped_as_no_usable_file(tmp_path):
    """Neon 5.8 (LoC): an item whose only image file is a JP2 master gives no candidate."""
    from portraits.sources import loc

    client, transport = _client(tmp_path, D2 / "loc")
    assert loc.fetch_by_id(client, JP2_ONLY) is None
    assert transport.unmatched == []


def test_d2_loc_search_leaves_out_the_jp2_only_item_and_no_candidate_is_jp2(tmp_path):
    """Neon 5.8 (LoC): by search, the JP2-only item is left out; the other comes as a JPEG."""
    from portraits.sources import loc

    client, transport = _client(tmp_path, D2 / "loc")
    found = loc.loc_candidates(client, CADY)
    assert [c.source_id for c in found] == [MIXED]
    assert all(c.format != "jp2" and c.mime != "image/jp2" for c in found)
    # both items were read once each; nothing else was asked for
    items = [u for u in transport.urls() if urlsplit(u).path.startswith("/item/")]
    assert sorted(urlsplit(u).path for u in items) == [f"/item/{JP2_ONLY}/", f"/item/{MIXED}/"]
    assert transport.unmatched == []


# --- Neon 5.13: a Commons file without ObjectName gets a title from its file name -------------


def test_d2_commons_file_without_objectname_gets_its_title_from_the_file_name(tmp_path):
    """Neon 5.13 (Commons): no `ObjectName` -> the file name without `File:` and extension."""
    from portraits.sources import commons

    client, transport = _client(tmp_path, F09)
    c = commons.fetch_by_id(client, FARM)
    assert c is not None
    assert c.verdict == "tier1"
    assert c.title == "Charles Fillmore at Unity Farm"
    assert isinstance(c.credit, str) and c.credit.strip()

    # a file with an ObjectName keeps it
    p18 = commons.fetch_by_id(client, P18)
    assert p18.title == "Charles Fillmore"
    assert transport.unmatched == []


def test_d2_commons_objectname_empty_once_cleaned_falls_back_to_the_file_name(tmp_path):
    """Neon 5.13 (Commons): an `ObjectName` that is only tags and spaces counts as missing."""
    from portraits.sources import commons

    client, transport = _client(tmp_path, D2 / "commons")
    c = commons.fetch_by_id(client, HOPKINS_1890)
    assert c is not None
    assert c.verdict == "tier1"
    assert c.title == "Emma Curtis Hopkins in 1890"
    assert transport.unmatched == []
