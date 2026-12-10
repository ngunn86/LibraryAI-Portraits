"""F-24 acceptance, part 1: publishing a portrait locally (OUT-02, OUT-04, OUT-11, OUT-12, SRC-11).

What it covers, one test per card check (atomicity is in `test_f24_atomic.py`, ids and
`write_record_json` in `test_f24_ids_history.py`):
- a fixture portrait produces all eight files under its folder, each passing its checker, plus
  `record.json`; the record holds every OUT-02 field and passes F-03's validator when placed in a
  sample manifest from F-03's samples (the card's main example);
- a fixture whose copy wasn't made produces the other seven, with `enhanced_used` false and the
  reason in its history;
- each file's licence and credit follow SRC-11's table, for a public-domain, a CC BY and a
  CC BY-SA fixture;
- a record missing a licence (or a credit, OUT-04) isn't published: the failure names the field,
  the portrait is `failed`, and its candidate is set aside (the card's failure example).

Shapes fixed here for all of F-24's tests (the card names the functions; where it's silent, the
plainest form):

`src/portraits/pipeline/portrait.py`
- `Draft`: a dataclass (or similar) built with keywords; what F-23's `make_draft` hands over:
  - `teacher_id: str`; `candidate_id: str`: the rights-log row (`candidates`, F-32) of the copy
    used. The original's record (SRC-08's fields, the contract's `source`) and `photograph_id`
    are read from that row, never passed in the draft;
  - `original: bytes`: the original byte for byte as downloaded;
  - `images`: a Mapping with the keys `white-1000`, `white-500`, `bw-1000`, `bw-500`, each an
    RGBA uint8 array (exactly F-41's `PortraitImages.images`);
  - `mask`: H x W float32 0..1 in the original's pixels (F-41's `PortraitInput.mask`);
  - `enhanced`: H x W x 3 uint8 RGB, the copy as its route returned it, or None when no copy
    could be made at all;
  - `enhanced_used: bool`; `enhance_route: str` (`local_chain`, `edit_fallback`, `cloud_edit`,
    or `none` exactly when `enhanced` is None); `enhance_reason: str | None` (why no copy was made,
    or why it wasn't used; non-empty when `enhanced` is None);
  - `models: dict[str, str]`; `cost_usd: float`; `check_notes: str`; `attempt: int` (from 1);
  - `approx_date: dict` (`value`, `precision`, `from`) and `best_known: dict` (`value`, `from`),
    the contract's shapes;
  - optional, default None: `replaces`, `replaces_waiting`, `request_id`.
- `publish_portrait(ctx, draft) -> PortraitRecord`:
  - takes the id from `next_portrait_id`, then writes the files through `ctx.store` (F-37's
    `put`: a temporary name, then renamed) to `portraits/<teacher_id>/<portrait_id>/<name>`:
    - `original.<ext>`, the draft's bytes unchanged, `<ext>` by the decoded format: jpeg `jpg`,
      png `png`, tiff `tif`, gif `gif`, webp `webp`;
    - `original-view.png`: F-39's `viewing_copy(original)` (OUT-05);
    - `white-1000.png`, `white-500.png`, `bw-1000.png`, `bw-500.png`: the draft's images as
      lossless RGBA PNGs;
    - `enhanced.png`: the draft's copy as a lossless PNG (RGB, or RGBA fully opaque), only when
      `enhanced` isn't None;
    - `mask.png`: 8-bit grey (PIL mode `L`), `round(mask * 255)`, white the person, the
      original's size;
  - then, in ONE database transaction: the `portraits` row (status `waiting`, its
    `candidate_id` and `photograph_id`), one `files` row per file (`kind` = the role, `key` = its
    path in the store, and its `sha256`, `bytes`, `licence`, `licence_kind`, `licence_url`,
    `credit` as in the record), a `portrait_events` row with `event` = `published`, and exactly
    one `changes` row with `kind` = `published`, its `teacher_id` and `portrait_id`;
  - then `record.json` (`write_record_json`);
  - with no copy, a `portrait_events` row of the portrait has `draft.enhance_reason` in its
    `detail`;
  - a record that lacks a licence or credit (or fails the contract) raises `RecordRefused`
    (below): the portraits row is `failed`, a `portrait_events` row of it names the field in its
    `detail`, the candidate's `outcome` is `set_aside` with the field named in `outcome_reason`,
    and nothing is written under the portrait's folder, no `files` row, no `changes` row.
- `PortraitRecord`: attributes `portrait_id`, `teacher_id`, `status` (`waiting`) and `record`
  (equal to `portrait_record(ctx.db, portrait_id)`).
- `RecordRefused(Exception)`: `field` (a str containing the failing field's name, e.g.
  `licence` or `source.licence`) and `portrait_id`; `str(exc)` contains `field`.
- `portrait_record(db, portrait_id) -> dict`, JSON-safe, with exactly the keys `teacher_id`,
  `portrait_id`, `status`, `main` (bool), `replaced_by`, `request_id`, and the contract's three
  objects, each exactly as the package schema has them (`additionalProperties: false`):
  `portrait` (`$defs/portrait`: `created` from `ctx.clock`, `recipe_version` = `RECIPE_VERSION`,
  `recipe_hash` = `config.recipe_hash(settings.recipe)` or a prefix of it of at least 12
  characters, `made_with` = {`enhance_route`, `models`, `cost_usd`}, `check` = {`result`:
  `passed`, `notes`: the draft's notes}), `source` (`$defs/source`) and `files` (a list of
  `$defs/file`, one per file, in any order). F-58 puts them into a manifest unchanged.
- `write_record_json(ctx, portrait_id)`: writes `portraits/<teacher_id>/<portrait_id>/record.json`
  through `ctx.store`; its JSON equals `portrait_record(ctx.db, portrait_id)`.
- `next_portrait_id(db, teacher_id) -> str`: `<teacher_id>-<n>`, `n` one more than the highest
  any portraits row of that teacher has (whatever its status), from 1. Whether it reserves the id
  is the builder's; the tests call it once.

The checkers: F-15's `check_master` for the white versions, F-41's `check_bw` for the black-and-
white ones, F-39's `viewing_copy` for the viewing copy; the original matches byte for byte, the
copy pixel for pixel, the mask by overlap. The images come from F-41's `render_portrait` on the
Charles Fillmore example's fixture (`tests/fixtures/f24/f24_helpers.py`), the rights-log rows from
F-32's `record_original`, the credits from F-07's `original_credit`. Every test has its own store
under `tmp_path` and its own in-memory database; nothing reaches the network.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f24" / "f24_helpers.py"


def _load_helpers():
    spec = importlib.util.spec_from_file_location("f24_helpers", _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load_helpers()
TID = H.TID


def _publish(ctx, draft):
    from portraits.pipeline.portrait import publish_portrait

    return publish_portrait(ctx, draft)


def _record(ctx, pid):
    from portraits.pipeline.portrait import portrait_record

    return portrait_record(ctx.db, pid)


def _by_role(record) -> dict:
    files = record["files"]
    roles = [f["role"] for f in files]
    assert len(roles) == len(set(roles)), roles
    return {f["role"]: f for f in files}


def _assert_files_pass(ctx, record, draft, roles):
    """Each file is on disk under its folder, matches its record entry, and passes its checker."""
    from portraits.imaging.checks import check_master
    from portraits.imaging.io import viewing_copy
    from portraits.imaging.versions import check_bw

    tid, pid = record["teacher_id"], record["portrait_id"]
    files = _by_role(record)
    assert set(files) == set(roles)
    on_disk = {p.name for p in H.folder(ctx, tid, pid).iterdir() if p.is_file()}
    assert on_disk == {f["name"] for f in files.values()} | {"record.json"}

    data = {}
    for role, f in files.items():
        assert set(f) == set(H.FILE_FIELDS), (role, sorted(f))
        raw = ctx.store.get(f"portraits/{tid}/{pid}/{f['name']}")
        assert f["sha256"] == hashlib.sha256(raw).hexdigest(), role
        assert f["bytes"] == len(raw), role
        with Image.open(io.BytesIO(raw)) as im:
            assert (f["width"], f["height"]) == im.size, role
            assert f["format"] == {"JPEG": "jpeg", "PNG": "png"}[im.format], role
        data[role] = raw

    # the original, byte for byte, named by its format
    assert files["original"]["name"] == "original.jpg"
    assert data["original"] == draft.original
    # the viewing copy (OUT-05)
    assert np.array_equal(np.asarray(H.png(data["original-view"]).convert("RGB")),
                          np.asarray(H.png(viewing_copy(draft.original)).convert("RGB")))
    # the four versions, each passing its checker, and lossless
    imgs = {}
    for role in H.VERSIONS:
        imgs[role] = np.asarray(H.png(data[role]).convert("RGBA"))
        np.testing.assert_array_equal(imgs[role], draft.images[role], err_msg=role)
    assert imgs["white-1000"].shape == (1000, 1000, 4)
    assert imgs["white-500"].shape == (500, 500, 4)
    assert check_master(imgs["white-1000"]) == []
    assert check_master(imgs["white-500"], size=500) == []
    assert check_bw(imgs["bw-1000"], imgs["white-1000"]) == []
    assert check_bw(imgs["bw-500"], imgs["white-500"]) == []
    # the mask: 8-bit grey at the original's size, white the person
    mask = H.png(data["mask"])
    assert mask.mode == "L"
    with Image.open(io.BytesIO(draft.original)) as im:
        assert mask.size == im.size
    got, want = np.asarray(mask) > 127, np.asarray(draft.mask) > 0.5
    assert (got & want).sum() / max((got | want).sum(), 1) >= 0.99
    # the copy, as its route returned it
    if "enhanced" in roles:
        copy = H.png(data["enhanced"])
        if copy.mode == "RGBA":
            assert np.asarray(copy)[..., 3].min() == 255
        np.testing.assert_array_equal(np.asarray(copy.convert("RGB")), draft.enhanced)


def _assert_db_matches(ctx, record):
    """The files rows match the record and the layout (OUT-12)."""
    tid, pid = record["teacher_id"], record["portrait_id"]
    rows = {
        r["kind"]: r for r in ctx.db.execute("SELECT * FROM files WHERE portrait_id = ?", (pid,))
    }
    files = _by_role(record)
    assert set(rows) == set(files)
    for role, f in files.items():
        r = rows[role]
        assert r["key"] == f"portraits/{tid}/{pid}/{f['name']}"
        for col in ("sha256", "bytes", "licence", "licence_kind", "licence_url", "credit"):
            assert r[col] == f[col], (role, col)


# ---------- the card's main example ----------


def test_f24_a_fixture_portrait_produces_all_eight_files_each_passing_its_checker(tmp_path):
    from portraits.config import RECIPE_VERSION, recipe_hash
    from portraits.delivery.contract import check_against_contract

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID)
    draft = H.make_draft(TID, cid)

    result = _publish(ctx, draft)

    pid = result.portrait_id
    assert pid == f"{TID}-1"
    assert result.status == "waiting"
    record = _record(ctx, pid)
    assert result.record == record
    assert json.loads(json.dumps(record)) == record

    # every file, each passing its checker, plus record.json written from the database
    _assert_files_pass(ctx, record, draft, H.ALL_ROLES)
    assert json.loads(ctx.store.get(f"portraits/{TID}/{pid}/record.json")) == record
    _assert_db_matches(ctx, record)

    # every OUT-02 field
    assert set(record) == set(H.RECORD_KEYS)
    assert record["teacher_id"] == TID and record["portrait_id"] == pid
    assert record["status"] == "waiting" and record["main"] is False
    assert record["replaced_by"] is None and record["request_id"] is None
    p = record["portrait"]
    assert set(p) == set(H.PORTRAIT_FIELDS)
    assert p["portrait_id"] == pid
    assert p["photograph_id"] == H.photograph_of(ctx.db, cid)
    assert p["replaces"] is None and p["replaces_waiting"] is None
    assert p["approx_date"] == {"value": 1895, "precision": "circa", "from": "source"}
    assert p["best_known"] == {"value": True, "from": "tool"}
    assert datetime.fromisoformat(p["created"].replace("Z", "+00:00")) == ctx.clock.now()
    assert p["recipe_version"] == RECIPE_VERSION
    full = recipe_hash(ctx.settings.recipe)
    assert len(p["recipe_hash"]) >= 12 and full.startswith(p["recipe_hash"])
    assert p["attempt"] == 1 and p["enhanced_used"] is True
    assert p["made_with"] == {"enhance_route": "local_chain", "models": H.MODELS, "cost_usd": 0}
    assert p["check"] == {"result": "passed", "notes": H.CHECK_NOTES}
    assert record["source"] == H.expected_source("no_known_restrictions")

    # the database: one row in `waiting`, with its candidate and photograph
    row = ctx.db.execute("SELECT * FROM portraits WHERE portrait_id = ?", (pid,)).fetchone()
    assert row["status"] == "waiting" and row["teacher_id"] == TID
    assert row["candidate_id"] == cid and row["photograph_id"] == p["photograph_id"]

    # placed in a sample manifest from F-03's samples, it passes F-03's validator
    assert check_against_contract("manifest", H.in_sample_manifest(record)) == []


def test_f24_a_fixture_whose_copy_wasnt_made_produces_the_other_seven(tmp_path):
    from portraits.delivery.contract import check_against_contract

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID)
    draft = H.make_draft(TID, cid, with_copy=False)

    pid = _publish(ctx, draft).portrait_id

    record = _record(ctx, pid)
    seven = tuple(r for r in H.ALL_ROLES if r != "enhanced")
    _assert_files_pass(ctx, record, draft, seven)
    assert not (H.folder(ctx, TID, pid) / "enhanced.png").exists()
    _assert_db_matches(ctx, record)
    assert record["portrait"]["enhanced_used"] is False
    assert record["portrait"]["made_with"]["enhance_route"] == "none"
    details = [r["detail"] or "" for r in ctx.db.execute(
        "SELECT detail FROM portrait_events WHERE portrait_id = ?", (pid,))]
    assert any(H.NO_COPY_REASON in d for d in details), details
    assert check_against_contract("manifest", H.in_sample_manifest(record)) == []


@pytest.mark.parametrize("kind", ["public_domain", "cc_by", "cc_by_sa"])
def test_f24_each_files_licence_and_credit_follow_src11s_table(tmp_path, kind):
    from portraits.delivery.contract import check_against_contract

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID, kind)
    pid = _publish(ctx, H.make_draft(TID, cid)).portrait_id

    record = _record(ctx, pid)
    src = H.expected_source(kind)
    assert record["source"] == src
    files = _by_role(record)
    assert set(files) == set(H.ALL_ROLES)
    for role in H.ORIGINAL_ROLES:  # as the source gives it
        f = files[role]
        assert (f["licence"], f["licence_kind"], f["licence_url"], f["credit"]) == (
            src["licence"], src["licence_kind"], src["licence_url"], src["credit"]), role
    licence, licence_kind, licence_url = H.adaptation_licence_of(kind)
    by = {"enhanced": "AI-assisted restoration by New Thought Nexus",
          "mask": "Cut-out mask by New Thought Nexus"}
    for role in H.ADAPTATION_ROLES:
        f = files[role]
        assert (f["licence"], f["licence_kind"], f["licence_url"]) == (
            licence, licence_kind, licence_url), role
        prefix = by.get(role, "Portrait by New Thought Nexus")
        assert f["credit"] == f"{prefix}, adapted from: {src['credit']}", role
        if kind in ("cc_by", "cc_by_sa"):  # the title, author, source link and licence link
            for part in (src["title"], src["creator"], src["item_url"], src["licence_url"]):
                assert part in f["credit"], (role, part)
    for f in files.values():  # a link is null only where the source gives none
        assert f["licence"] and f["credit"]
        if f["licence_url"] is None:
            assert f["role"] in H.ORIGINAL_ROLES and src["licence_url"] is None
    _assert_db_matches(ctx, record)
    assert check_against_contract("manifest", H.in_sample_manifest(record)) == []


# ---------- the card's failure example ----------


@pytest.mark.parametrize("field", ["licence", "credit"])
def test_f24_a_record_missing_a_licence_isnt_published(tmp_path, field):
    from portraits.pipeline.portrait import RecordRefused

    ctx = H.make_ctx(tmp_path)
    cid = H.add_candidate(ctx.db, TID, blank=field)
    before = H.files_on_disk(ctx)

    with pytest.raises(RecordRefused) as caught:
        _publish(ctx, H.make_draft(TID, cid))

    exc = caught.value
    assert field in exc.field and exc.field in str(exc)
    pid = exc.portrait_id
    row = ctx.db.execute("SELECT * FROM portraits WHERE portrait_id = ?", (pid,)).fetchone()
    assert row is not None and row["teacher_id"] == TID
    assert row["status"] == "failed"
    details = [r["detail"] or "" for r in ctx.db.execute(
        "SELECT detail FROM portrait_events WHERE portrait_id = ?", (pid,))]
    assert any(field in d for d in details), details
    cand = ctx.db.execute(
        "SELECT outcome, outcome_reason FROM candidates WHERE candidate_id = ?", (cid,)
    ).fetchone()
    assert cand["outcome"] == "set_aside"
    assert field in (cand["outcome_reason"] or "")
    # nothing published: no files, no rows for them, nothing for the library
    assert H.files_on_disk(ctx) == before
    assert not H.folder(ctx, TID, pid).exists() or not any(H.folder(ctx, TID, pid).iterdir())
    assert H.count(ctx.db, "SELECT count(*) FROM files WHERE portrait_id = ?", pid) == 0
    assert H.count(ctx.db, "SELECT count(*) FROM changes") == 0
    assert H.count(ctx.db, "SELECT count(*) FROM portraits WHERE status = 'waiting'") == 0
