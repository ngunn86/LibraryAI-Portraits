"""F-11's test helpers: fake sources, an image server and the pictures they serve.

Nothing here is recorded: see this folder's README. Loaded by the tests under the module name
`f11_world` (in `sys.modules`), so the fake source modules written by `register_fakes` can find
the one `WORLD` the test fills.

- `pictures()`: F-42's originals and doctored copies (`tests/fixtures/f42/doctored.py`, read-only;
  the originals read in place from `prototype/parity/inputs/`), as uint8 arrays.
- `jpeg(image)`, `sha(data)`: encode a picture; the hex SHA-256 of bytes.
- `ImageServer`: an `httpx.MockTransport` serving bytes by URL to F-06's client. Every request is
  kept in `.requests` (URLs as strings); an unknown URL answers 404 and is kept in `.unmatched`.
- `World`: per source name, the `FoundCandidate`s its fake `find` returns; `calls` keeps
  `(source, client, teacher)` for every `find` asked.
- `register_fakes(monkeypatch, folder, names)`: writes one module per name into `folder` (each
  defining `SOURCE`, a `RegisteredSource` with that name whose `find` reads `WORLD`) and makes
  `portraits.sources.registered.__path__` that folder alone, so only these are registered.
  `forget_fakes()` drops the modules from `sys.modules` afterwards.
"""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import io
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
F42 = ROOT / "tests" / "fixtures" / "f42" / "doctored.py"
FAKE_PREFIX = "f11_fake_"

HOSTS = {
    "commons": ("upload.wikimedia.org",),
    "loc": ("tile.loc.gov",),
    "wellcome": ("iiif.wellcomecollection.org",),
}


@functools.lru_cache(maxsize=1)
def _doctored():
    spec = importlib.util.spec_from_file_location("f42_doctored_for_f11", F42)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@functools.lru_cache(maxsize=1)
def pictures() -> dict[str, np.ndarray]:
    """`<tid>` (RGB original) and `<tid>/<variant>` (grey copies: crop 80%, half size)."""
    d = _doctored()
    out: dict[str, np.ndarray] = {}
    rng = np.random.default_rng(0)  # only the deterministic variants are used
    for tid in d.EXAMPLES:
        rgb = d.load_rgb_u8(tid)
        out[tid] = rgb
        variants = d.variants(d.gray8(rgb), rng)
        for name in ("crop 80%", "half size"):
            out[f"{tid}/{name}"] = np.ascontiguousarray(variants[name])
    return out


def jpeg(image: np.ndarray, quality: int = 95) -> bytes:
    a = np.ascontiguousarray(image)
    buf = io.BytesIO()
    Image.fromarray(a, "L" if a.ndim == 2 else "RGB").save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ImageServer(httpx.MockTransport):
    def __init__(self) -> None:
        self.files: dict[str, tuple[bytes, str]] = {}
        self.requests: list[str] = []
        self.unmatched: list[str] = []
        super().__init__(self._handle)

    def serve(self, url: str, data: bytes, content_type: str = "image/jpeg") -> None:
        self.files[url] = (data, content_type)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        hit = self.files.get(url)
        if hit is None:
            self.unmatched.append(url)
            return httpx.Response(404, headers={"content-type": "text/plain"}, content=b"no")
        data, kind = hit
        return httpx.Response(200, headers={"content-type": kind}, content=data)


@dataclass
class World:
    found: dict[str, list[Any]] = field(default_factory=dict)
    calls: list[tuple[str, Any, Any]] = field(default_factory=list)

    def find(self, source: str, client: Any, teacher: Any) -> list[Any]:
        self.calls.append((source, client, teacher))
        return list(self.found.get(source, []))

    def asked(self) -> list[str]:
        return [c[0] for c in self.calls]


WORLD = World()


def reset() -> World:
    WORLD.found.clear()
    WORLD.calls.clear()
    return WORLD


def register_fakes(monkeypatch: Any, folder: Path, names: list[str]) -> None:
    import portraits.sources.registered as registered

    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        hosts = HOSTS[name]
        (folder / f"{FAKE_PREFIX}{name}.py").write_text(
            textwrap.dedent(
                f"""
                import sys

                from portraits.sources.registry import RegisteredSource


                def _find(client, teacher):
                    return sys.modules["f11_world"].WORLD.find({name!r}, client, teacher)


                def _fetch_by_id(client, item_id):
                    return None


                SOURCE = RegisteredSource(
                    name={name!r},
                    hosts={hosts!r},
                    find=_find,
                    fetch_by_id=_fetch_by_id,
                )
                """
            ),
            encoding="utf-8",
        )
    forget_fakes()
    monkeypatch.setattr(registered, "__path__", [str(folder)])


def forget_fakes() -> None:
    for key in [k for k in sys.modules if k.rsplit(".", 1)[-1].startswith(FAKE_PREFIX)]:
        sys.modules.pop(key, None)


def candidate(
    source: str,
    source_id: str,
    *,
    verdict: str = "tier1",
    licence_kind: str = "public_domain",
    matched_by: str = "name_dates",
    width: int = 2000,
    height: int = 2800,
    preview_url: str | None = None,
    file_url: str | None = None,
    verdict_reason: str | None = None,
) -> Any:
    """One `FoundCandidate` as a source would hand it over: rights already classified."""
    from portraits.sources.registry import FoundCandidate

    tiers = {"tier1": 1, "tier2": 2}
    licences = {
        "public_domain": ("Public domain", None),
        "no_known_restrictions": (
            "No known restrictions on publication",
            "https://www.loc.gov/rr/print/res/rights.html",
        ),
        "cc_by": ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"),
        "cc_by_sa": ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/"),
    }
    licence, licence_url = licences[licence_kind]
    slug = source_id.replace(" ", "_").replace(":", "_")
    base = {
        "commons": f"https://upload.wikimedia.org/wikipedia/commons/f/f1/{slug}",
        "loc": f"https://tile.loc.gov/storage-services/service/pnp/f11/{slug}",
        "wellcome": f"https://iiif.wellcomecollection.org/image/{slug}",
    }[source]
    item = {
        "commons": f"https://commons.wikimedia.org/wiki/{source_id.replace(' ', '_')}",
        "loc": f"https://www.loc.gov/item/{source_id}/",
        "wellcome": f"https://wellcomecollection.org/works/{source_id}",
    }[source]
    refused = verdict == "refused"
    return FoundCandidate(
        source=source,
        source_id=source_id,
        item_url=item,
        file_url=file_url or f"{base}/original.jpg",
        width=width,
        height=height,
        mime="image/jpeg",
        format="jpg",
        preview_url=preview_url or f"{base}/full/!1600,1600/0/default.jpg",
        title=f"F-11 fixture {source_id}",
        creator="Unknown photographer",
        date="1900",
        verdict=verdict,
        verdict_reason=verdict_reason or ("in copyright" if refused else "fixture"),
        licence=None if refused else licence,
        licence_kind=None if refused else licence_kind,
        licence_tier=None if refused else tiers[verdict],
        licence_url=None if refused else licence_url,
        credit=None if refused else f"Unknown photographer, {source}, {licence}",
        matched_by=matched_by,
        matched_to="Q9900001101",
        match_evidence=f"fixture: {matched_by}",
        raw_record={"fixture": source_id},
    )
