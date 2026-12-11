"""B2D regression tests, Wellcome part: Gemini Neon's finding 2.5 (part 3) on
`portraits.sources.wellcome`.

Shapes this file fixes (F-34's locked tests, `test_f34_wellcome.py`, fix the rest):

- **Full-size link:** `file_url` is `<IIIF base>/full/max/0/default.jpg` (`max` works in IIIF
  Image API 2.1 and 3.0; `full` as a size is deprecated in 2.1 and invalid in 3.0). The preview
  stays `<base>/full/!1600,1600/0/default.jpg`.
- **Access conditions:** the image record's `iiif-image` location carries `accessConditions`, a
  list of `{"method": {...}, "status": {"id": <status>, ...}, "type": "AccessCondition"}` (the
  Catalogue v2 shape). A status of `restricted`, `closed`, `permission-required` or
  `unavailable` refuses the work (triage *claude*: refuse): `verdict` `"refused"`, a non-empty
  `verdict_reason`, `licence_tier` and `credit` None, no `info.json` request, and `file_url`,
  `preview_url`, `width`, `height` None. A status of `open` changes nothing.
- **Gone:** `fetch_by_id` of a work answered `410 Gone` gives None, like a 404.

The responses are hand-made (`tests/fixtures/b2d/README.md`): the workspace can't reach Wellcome.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from urllib.parse import urlsplit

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

API = "https://api.wellcomecollection.org/catalogue/v2/"
IIIF = "https://iiif.wellcomecollection.org/image/"
WORK = "b2dwm01"
IMAGE_URL = API + "images/b2dim001"
GONE = "b2dgone"


@pytest.fixture
def wellcome():
    from portraits.sources import wellcome

    return wellcome


def _client(tmp_path, transport):
    return h.make_client(tmp_path, transport)


def _with_status(status: str) -> dict:
    doc = h.load(IMAGE_URL)
    for location in [doc["json"]["thumbnail"], *doc["json"]["locations"]]:
        location["accessConditions"][0]["status"] = {
            "id": status,
            "label": status,
            "type": "AccessStatus",
        }
    return {"status": doc["status"], "json": doc["json"]}


def test_b2d_wellcome_full_image_link_uses_iiif_max(wellcome, tmp_path):
    """Neon 2.5 part 3: `full/max/0/default.jpg`, not the deprecated `full/full`."""
    transport = h.Transport()
    c = wellcome.fetch_by_id(_client(tmp_path, transport), WORK)
    assert c is not None
    assert c.verdict == "tier1"
    assert c.file_url == IIIF + "V99D0001/full/max/0/default.jpg"
    assert c.preview_url == IIIF + "V99D0001/full/!1600,1600/0/default.jpg"
    assert (c.width, c.height) == (2000, 2500)
    assert transport.unexpected == []


@pytest.mark.parametrize("status", ["restricted", "closed", "permission-required", "unavailable"])
def test_b2d_wellcome_a_non_open_access_condition_refuses_the_work(wellcome, tmp_path, status):
    """Neon 2.5 part 3: a location whose `accessConditions` lists a non-open status is refused,
    and nothing more is asked of it."""
    transport = h.Transport({IMAGE_URL: _with_status(status)})
    c = wellcome.fetch_by_id(_client(tmp_path, transport), WORK)
    assert c is not None
    assert c.verdict == "refused"
    assert c.verdict_reason
    assert (c.licence_tier, c.credit) == (None, None)
    assert (c.file_url, c.preview_url, c.width, c.height) == (None, None, None, None)
    assert not any(urlsplit(u).path.endswith("/info.json") for u in transport.urls())


def test_b2d_wellcome_an_open_access_condition_changes_nothing(wellcome, tmp_path):
    """Neon 2.5 part 3: `open` is not a reason to refuse."""
    transport = h.Transport({IMAGE_URL: _with_status("open")})
    c = wellcome.fetch_by_id(_client(tmp_path, transport), WORK)
    assert c.verdict == "tier1"
    assert c.credit
    assert c.file_url is not None


def test_b2d_wellcome_fetch_by_id_of_a_gone_work_gives_none(wellcome, tmp_path):
    """Neon 2.5 part 3: Catalogue v2 answers 410 Gone for a deleted or withdrawn work."""
    transport = h.Transport()
    assert wellcome.fetch_by_id(_client(tmp_path, transport), GONE) is None
    assert [urlsplit(u).path for u in transport.urls()] == ["/catalogue/v2/works/" + GONE]
