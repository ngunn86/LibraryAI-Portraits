"""Batch C2, Gemini Neon's round 2 finding R2-13 part 3: Wellcome's `info.json` answered 200
with a page that isn't JSON (an HTML error page, a CAPTCHA page, broken JSON) gives no size
instead of raising (SRC-09).

Shapes this file fixes (F-34's and B2D's tests fix the rest): `portraits.sources.wellcome`'s
size read from `info.json` returns no width and height when the body can't be read as JSON or is
a CAPTCHA page; the work still comes back as it would with a failed `info.json` answer: its
verdict as F-07 gives it, `file_url` `<IIIF base>/full/max/0/default.jpg` and `preview_url`
`<IIIF base>/full/!1600,1600/0/default.jpg` kept, and `width`, `height`, `preview_width` and
`preview_height` None. Nothing raises, so the teacher's Wellcome search and `portraits survey`
go on.

The responses are hand-made (`tests/fixtures/c2/README.md`), with B2D's Wellcome documents
served read-only and `info.json` overridden per test.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "c2"


def _helpers():
    name = "c2_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "c2_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()

WORK = "b2dwm01"
IIIF = "https://iiif.wellcomecollection.org/image/V99D0001"
INFO_URL = IIIF + "/info.json"

PAGES = {
    "captcha": {
        "status": 200,
        "headers": {"content-type": "text/html; charset=utf-8"},
        "body": "<html><body><h1>CAPTCHA</h1><p>Prove you are human.</p></body></html>",
    },
    "html": {
        "status": 200,
        "headers": {"content-type": "text/html; charset=utf-8"},
        "body": "<html><body><h1>Service notice</h1></body></html>",
    },
    "broken-json": {
        "status": 200,
        "headers": {"content-type": "application/json; charset=utf-8"},
        "body": '{"width": 2000, "height": ',
    },
}


@pytest.mark.parametrize("page", sorted(PAGES))
def test_c2_wellcome_info_json_that_is_not_json_gives_no_size_instead_of_raising(tmp_path, page):
    """Neon R2-13 part 3: a 200 page from `iiif.wellcomecollection.org` that isn't JSON (HTML,
    CAPTCHA or broken JSON) leaves the size unknown; the work still comes back with its links."""
    from portraits.sources import wellcome

    transport = h.Transport({INFO_URL: PAGES[page]})
    c = wellcome.fetch_by_id(h.make_client(tmp_path, transport), WORK)
    assert c is not None
    assert c.verdict == "tier1"
    assert c.credit
    assert c.file_url == IIIF + "/full/max/0/default.jpg"
    assert c.preview_url == IIIF + "/full/!1600,1600/0/default.jpg"
    assert (c.width, c.height) == (None, None)
    assert (c.preview_width, c.preview_height) == (None, None)
    assert INFO_URL in transport.urls()
    assert transport.unexpected == []


def test_c2_wellcome_a_good_info_json_still_gives_its_size(tmp_path):
    """Neon R2-13 part 3 (control): a real `info.json` is still read."""
    from portraits.sources import wellcome

    transport = h.Transport()
    c = wellcome.fetch_by_id(h.make_client(tmp_path, transport), WORK)
    assert (c.width, c.height) == (2000, 2500)
    assert (c.preview_width, c.preview_height) == (1280, 1600)
