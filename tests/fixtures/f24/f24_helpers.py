"""F-24's test helpers: a fixture world (teachers, photographs, rights-log rows), drafts built from
F-41's `render_portrait` on the examples' fixtures, and the stand-ins the atomicity tests use.

Nothing here is product code. Loaded by F-24's acceptance tests by file path. The examples'
inputs (`prototype/parity/inputs/<tid>.rgb.png`, `prototype/fixtures/<tid>.cutout.png` and
`<tid>.json`) are only read, never copied or changed; the rendered images live only in memory and
in each test's temporary store. Nothing reaches the network.
"""

from __future__ import annotations

import functools
import hashlib
import io
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
PARITY = REPO / "prototype" / "parity"
FIXTURES = REPO / "prototype" / "fixtures"

TID = "charles-fillmore"
OTHER_TID = "emma-curtis-hopkins"
NAMES = {TID: "Charles Fillmore", OTHER_TID: "Emma Curtis Hopkins"}
EXAMPLE = "charles-fillmore"  # the example whose fixture every draft is rendered from

VERSIONS = ("white-1000", "white-500", "bw-1000", "bw-500")
ORIGINAL_ROLES = ("original", "original-view")
ADAPTATION_ROLES = ("white-1000", "white-500", "bw-1000", "bw-500", "enhanced", "mask")
ALL_ROLES = ORIGINAL_ROLES + ADAPTATION_ROLES
SOURCE_FIELDS = (
    "source", "source_id", "item_url", "file_url", "title", "creator", "date", "licence",
    "licence_kind", "licence_url", "licence_tier", "credit", "matched_by", "matched_to",
    "match_evidence", "medium",
)
FILE_FIELDS = (
    "name", "role", "sha256", "bytes", "format", "width", "height", "licence", "licence_kind",
    "licence_url", "credit",
)
PORTRAIT_FIELDS = (
    "portrait_id", "photograph_id", "replaces", "replaces_waiting", "approx_date", "best_known",
    "created", "recipe_version", "recipe_hash", "attempt", "enhanced_used", "made_with", "check",
)
RECORD_KEYS = (
    "teacher_id", "portrait_id", "status", "main", "replaced_by", "request_id", "portrait",
    "source", "files",
)

SEEN = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
NO_COPY_REASON = "no enhanced copy: the local chain's matte failed and the edit fallback was off"
CHECK_NOTES = "Face and shoulders whole; outline even; dots read well at 500 px."
MODELS = {"check": "qwen3.8-27b", "upscale": "realesrgan-x4plus", "cutout": "birefnet-hr-matting"}

# The originals' records, one per SRC-11 row the tests use (hand-made, in SRC-08's field names).
LICENCES = {
    "no_known_restrictions": dict(
        source="loc",
        source_id="2004672143",
        item_url="https://www.loc.gov/item/2004672143/",
        file_url="https://tile.loc.gov/storage-services/service/pnp/example/2004672143.jpg",
        title="Charles Fillmore",
        creator=None,
        date="c. 1895",
        licence="No known restrictions on publication",
        licence_kind="no_known_restrictions",
        licence_url="https://www.loc.gov/rr/print/res/rights.html",
        licence_tier=1,
        matched_by="name_dates",
        matched_to="Fillmore, Charles, 1854-1948",
        match_evidence="The catalogue's name heading and life dates match the teacher.",
        medium="photograph",
    ),
    "public_domain": dict(
        source="commons",
        source_id="Charles_Fillmore_c1910.jpg",
        item_url="https://commons.wikimedia.org/wiki/File:Charles_Fillmore_c1910.jpg",
        file_url="https://upload.wikimedia.org/wikipedia/commons/a/ab/Charles_Fillmore_c1910.jpg",
        title="Charles Fillmore",
        creator=None,
        date="c. 1910",
        licence="Public domain",
        licence_kind="public_domain",
        licence_url=None,  # the source gives no link: the original's files carry null
        licence_tier=1,
        matched_by="wikidata_p18",
        matched_to="Q5076387",
        match_evidence="Wikidata's P18 image of the teacher.",
        medium="photograph",
    ),
    "cc_by": dict(
        source="commons",
        source_id="Charles_Fillmore_1920.jpg",
        item_url="https://commons.wikimedia.org/wiki/File:Charles_Fillmore_1920.jpg",
        file_url="https://upload.wikimedia.org/wikipedia/commons/c/cd/Charles_Fillmore_1920.jpg",
        title="Charles Fillmore at Unity Farm",
        creator="J. W. Smith",
        date="1920",
        licence="CC BY 2.0",
        licence_kind="cc_by",
        licence_url="https://creativecommons.org/licenses/by/2.0",
        licence_tier=2,
        matched_by="commons_p180",
        matched_to="Q5076387",
        match_evidence="The file's structured data depicts (P180) the teacher.",
        medium="photograph",
    ),
    "cc_by_sa": dict(
        source="commons",
        source_id="Charles_Fillmore_1930.jpg",
        item_url="https://commons.wikimedia.org/wiki/File:Charles_Fillmore_1930.jpg",
        file_url="https://upload.wikimedia.org/wikipedia/commons/e/ef/Charles_Fillmore_1930.jpg",
        title="Charles Fillmore in 1930",
        creator="A. Brown",
        date="1930",
        licence="CC BY-SA 3.0",
        licence_kind="cc_by_sa",
        licence_url="https://creativecommons.org/licenses/by-sa/3.0",
        licence_tier=2,
        matched_by="commons_p180",
        matched_to="Q5076387",
        match_evidence="The file's structured data depicts (P180) the teacher.",
        medium="photograph",
    ),
}


def adaptation_licence_of(kind: str) -> tuple[str, str, str]:
    """SRC-11's table: (licence, licence_kind, licence_url) of every adaptation of an original."""
    from portraits.sources.licences import CC0_URL, CC_BY_4_URL, CC_BY_SA_4_URL

    if kind in ("public_domain", "cc0", "no_known_restrictions"):
        return ("CC0 1.0", "cc0", CC0_URL)
    if kind == "cc_by":
        return ("CC BY 4.0", "cc_by", CC_BY_4_URL)
    if kind == "cc_by_sa":
        return ("CC BY-SA 4.0", "cc_by_sa", CC_BY_SA_4_URL)
    raise ValueError(kind)


# ---------- the examples, rendered once per session ----------


@functools.cache
def _example(tid: str):
    with Image.open(PARITY / "inputs" / f"{tid}.rgb.png") as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.uint8).copy()
    with Image.open(FIXTURES / f"{tid}.cutout.png") as im:
        mask = np.asarray(im).astype(np.float32) / 255
    if mask.ndim == 3:
        mask = mask[..., -1]
    fx = json.loads((FIXTURES / f"{tid}.json").read_text())
    box = [float(v) for v in fx["face"]["box"]]
    kps = np.asarray(fx["face"]["kps"], np.float64)
    return rgb, mask, box, kps


def example(tid: str = EXAMPLE) -> dict:
    """Fresh copies of one example's inputs: `rgb` (H x W x 3 uint8), `mask` (H x W float32 0..1)
    and `face` (a SimpleNamespace with `box` and `landmarks`)."""
    rgb, mask, box, kps = _example(tid)
    return dict(
        rgb=rgb.copy(), mask=mask.copy(), face=SimpleNamespace(box=list(box), landmarks=kps.copy())
    )


@functools.cache
def _rendered(tid: str) -> dict:
    from portraits.config import SETTINGS
    from portraits.imaging.recipe import PortraitInput, render_portrait

    e = example(tid)
    result = render_portrait(PortraitInput(original=e["rgb"], face=e["face"], mask=e["mask"]),
                             SETTINGS)
    return {k: np.asarray(v).copy() for k, v in dict(result.images).items()}


def rendered(tid: str = EXAMPLE) -> dict:
    """Fresh copies of F-41's four versions of one example (rendered once per session)."""
    return {k: v.copy() for k, v in _rendered(tid).items()}


@functools.cache
def original_bytes(tid: str = EXAMPLE) -> bytes:
    """The example's original as a JPEG, standing for the file as downloaded."""
    buf = io.BytesIO()
    Image.fromarray(_example(tid)[0], "RGB").save(buf, "JPEG", quality=92)
    return buf.getvalue()


def enhanced_copy(tid: str = EXAMPLE) -> np.ndarray:
    """A stand-in for the copy as its route returned it: the original, twice the size, RGB."""
    rgb = _example(tid)[0]
    h, w = rgb.shape[:2]
    return cv2.resize(rgb, (2 * w, 2 * h), interpolation=cv2.INTER_LANCZOS4)


# ---------- the fixture world ----------


def make_ctx(tmp_path: Path):
    """F-04's test context with F-37's temporary store under `tmp_path` and a fake clock."""
    from portraits.context import FakeClock, make_test_ctx
    from portraits.files import temp_archive_store

    return make_test_ctx(store=temp_archive_store(tmp_path), clock=FakeClock())


def add_teacher(db, tid: str) -> None:
    with db:
        db.execute(
            "INSERT OR IGNORE INTO teachers (teacher_id, name) VALUES (?, ?)", (tid, NAMES[tid])
        )


def expected_source(kind: str, source_id: str | None = None) -> dict:
    """The contract's `source` object for a fixture original: SRC-08's fields and its credit."""
    from portraits.sources.credits import original_credit

    rec = dict(LICENCES[kind])
    if source_id is not None:
        rec["source_id"] = source_id
    rec["credit"] = original_credit(rec)
    return {k: rec[k] for k in SOURCE_FIELDS}


def add_candidate(db, tid: str = TID, kind: str = "no_known_restrictions", *,
                  source_id: str | None = None, blank: str | None = None) -> str:
    """One rights-log row (F-32's `record_original`) for an original of `tid`, with its own
    photograph; `blank` names a column set to NULL afterwards (a broken record). Returns its id."""
    from portraits.sources.rights_log import RightsEntry, record_original

    add_teacher(db, tid)
    src = expected_source(kind, source_id)
    original = original_bytes()
    w, h = Image.open(io.BytesIO(original)).size
    row = record_original(db, RightsEntry(
        teacher_id=tid,
        verdict=f"tier{src['licence_tier']}",
        seen_at=SEEN,
        rights_evidence=src["licence"],
        raw_record={"hand_made": True, "source_id": src["source_id"]},
        format="jpeg",
        width=w,
        height=h,
        sha256=hashlib.sha256(original).hexdigest(),
        bytes=len(original),
        **src,
    ))
    photograph_id = "ph-" + re.sub(r"[^a-z0-9]+", "-", row.candidate_id.lower()).strip("-")
    with db:
        db.execute(
            "INSERT OR IGNORE INTO photographs (photograph_id, teacher_id, created) "
            "VALUES (?, ?, ?)",
            (photograph_id, tid, "2026-12-01T12:00:00.000000Z"),
        )
        db.execute(
            "UPDATE candidates SET photograph_id = ? WHERE candidate_id = ?",
            (photograph_id, row.candidate_id),
        )
        if blank is not None:
            db.execute(f"UPDATE candidates SET {blank} = NULL WHERE candidate_id = ?",
                       (row.candidate_id,))
    return row.candidate_id


def photograph_of(db, candidate_id: str) -> str:
    return db.execute(
        "SELECT photograph_id FROM candidates WHERE candidate_id = ?", (candidate_id,)
    ).fetchone()[0]


def make_draft(tid: str, candidate_id: str, *, with_copy: bool = True, **changes):
    """A passed draft of the example, as F-23's `make_draft` will hand it to `publish_portrait`."""
    from portraits.pipeline.portrait import Draft

    fields = dict(
        teacher_id=tid,
        candidate_id=candidate_id,
        original=original_bytes(),
        images=rendered(),
        mask=example()["mask"],
        enhanced=enhanced_copy() if with_copy else None,
        enhanced_used=with_copy,
        enhance_route="local_chain" if with_copy else "none",
        enhance_reason=None if with_copy else NO_COPY_REASON,
        models=dict(MODELS),
        cost_usd=0.0,
        check_notes=CHECK_NOTES,
        attempt=1,
        approx_date={"value": 1895, "precision": "circa", "from": "source"},
        best_known={"value": True, "from": "tool"},
    )
    fields.update(changes)
    return Draft(**fields)


# ---------- reading back ----------


def folder(ctx, tid: str, pid: str) -> Path:
    return Path(ctx.store.root) / "portraits" / tid / pid


def files_on_disk(ctx) -> dict[str, str]:
    """Every file under the store's root: relative path -> SHA-256."""
    root = Path(ctx.store.root)
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*")) if p.is_file()
    }


def png(data: bytes) -> Image.Image:
    im = Image.open(io.BytesIO(data))
    assert im.format == "PNG", im.format
    im.load()
    return im


def count(db, sql: str, *args) -> int:
    return db.execute(sql, args).fetchone()[0]


def sample_manifest() -> dict:
    """The first sample package's manifest from the contract's samples (F-03), a fresh copy."""
    path = REPO / "brain" / "contracts" / "portraits-package.sample.json"
    return json.loads(path.read_text(encoding="utf-8"))["packages"][0]


def in_sample_manifest(record: dict) -> dict:
    """The record placed in a sample manifest, as F-58 will place it in a package's."""
    m = sample_manifest()
    m["package"] = f"{record['portrait_id']}-v1"
    m["supersedes"] = None
    m["request_id"] = record["request_id"]
    m["teacher"]["teacher_id"] = record["teacher_id"]
    m["portrait"] = record["portrait"]
    m["source"] = record["source"]
    m["files"] = record["files"]
    return m


# ---------- a stop part-way: the process dies before the database commit ----------


class Stopped(BaseException):
    """The process stopping: a BaseException, so no `except Exception` in the product catches it."""


_INSERT_INTO = r"\s*INSERT\s+(?:OR\s+\w+\s+)?INTO\s+[\"`\[]?{table}\b"


def _mentions(params, word: str) -> bool:
    if params is None:
        return False
    values = params.values() if isinstance(params, dict) else params
    if isinstance(values, (str, bytes)):
        values = [values]
    return any(isinstance(v, str) and v == word for v in values)


class StopAt:
    """Wraps a sqlite3 connection; raises `Stopped` when an INSERT into `table` is executed (and,
    if `param` is given, only when one of its parameters equals `param`). Everything else is
    passed to the real connection, cursors included."""

    def __init__(self, conn, table: str, param: str | None = None) -> None:
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_re", re.compile(_INSERT_INTO.format(table=table), re.I))
        object.__setattr__(self, "_param", param)
        object.__setattr__(self, "fired", False)

    def _check(self, sql, params=None, many=False) -> None:
        if not isinstance(sql, str) or not self._re.match(sql):
            return
        if self._param is not None:
            rows = list(params or []) if many else [params]
            if not any(_mentions(r, self._param) for r in rows):
                return
        object.__setattr__(self, "fired", True)
        raise Stopped(sql)

    def execute(self, sql, params=(), /):
        self._check(sql, params)
        return self._conn.execute(sql, params)

    def executemany(self, sql, seq, /):
        seq = list(seq)
        self._check(sql, seq, many=True)
        return self._conn.executemany(sql, seq)

    def executescript(self, script, /):
        for stmt in script.split(";"):
            self._check(stmt.strip() + " ")
        return self._conn.executescript(script)

    def cursor(self, *args, **kw):
        return _StopCursor(self._conn.cursor(*args, **kw), self)

    def __enter__(self):
        self._conn.__enter__()
        return self

    def __exit__(self, *exc):
        return self._conn.__exit__(*exc)

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def __setattr__(self, name, value):
        setattr(self._conn, name, value)


class _StopCursor:
    def __init__(self, cur, owner: StopAt) -> None:
        self._cur = cur
        self._owner = owner

    def execute(self, sql, params=(), /):
        self._owner._check(sql, params)
        self._cur.execute(sql, params)
        return self

    def executemany(self, sql, seq, /):
        seq = list(seq)
        self._owner._check(sql, seq, many=True)
        self._cur.executemany(sql, seq)
        return self

    def __iter__(self):
        return iter(self._cur)

    def __getattr__(self, name):
        return getattr(self._cur, name)
