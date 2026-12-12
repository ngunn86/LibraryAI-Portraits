"""F-11: candidates: gather, previews, group, order (SRC-07, SRC-08, PIP-15, PIP-21, IN-05).

Covers the card's main example (three sources: one refused licence, one exact duplicate, two
copies of one photograph, one different photograph -> two photographs), its failure example (no
full original fetched while gathering, no preview written to the archive) and its seven checks,
one test each.

Shapes these tests fix (the card names the two functions and the module; where it is silent,
the plainest choice):

Module `portraits.sources.candidates`:

- `gather_photographs(ctx, teacher) -> list[Photograph]`.
  - `teacher` is any object with the attributes of F-04's `teachers` columns (`teacher_id`,
    `name`, `aliases`, `born`, `died`, `wikidata_qid`, `lcnaf_id`, `key_works`, `notes`); its
    row exists in `ctx.db`. F-11 reads `teacher.teacher_id` and never `notes` (IN-05).
  - **The sources:** every `RegisteredSource` F-09's `load_sources()` returns at the call, and
    no other (no source module is imported by name). Each is asked once, as
    `source.find(ctx.http, teacher)`: the context's own client and the very teacher object.
  - **Refused and held candidates** (`verdict` not `tier1`/`tier2`) are recorded in the rights
    log (F-32's `record_original`, `ctx.clock.now()` as `seen_at`) and nothing more: no preview
    is fetched for them.
  - **Exact duplicates** (the same source and source id, or the same file link) are merged into
    one candidate keeping the strongest rule (`wikidata_p18` > `commons_p180` > R3's
    `name_dates`/`lcnaf_id`), whatever order the sightings came in; one rights-log row, with
    that rule in `matched_by`.
  - **Previews:** at most `ctx.settings.value("max_candidates_per_teacher")` candidates get a
    preview, chosen by rule (as above), then by the original's pixel count (`width * height`),
    largest first. Each preview is one `ctx.http.get(candidate.preview_url)` (the source's
    sized-image link the source gave; never `file_url`, unless the two are the same link). The
    bytes stay in memory or under `ctx.paths.work_dir`; nothing goes into `ctx.store` or
    anywhere else on disk. A candidate past the cap is in no photograph this run.
  - **Grouping:** F-42's `group_by_photograph` on the decoded previews (its default
    thresholds), with F-43's `unclear_resolver(ctx)` for unclear pairs; the model is reached
    only through it (`ctx.models`).
  - **Records:** each previewed candidate's rights-log row (`candidates`, keyed
    `<source>:<source_id>`, F-32's `candidate_id_for`) gets `preview_sha256` (hex SHA-256 of
    the preview's bytes as fetched) and `photograph_id`; each photograph has a `photographs`
    row with the teacher's id. A photograph's id is stable: a later call that sees the same
    candidates gives the same `photograph_id`.
  - **Set-asides:** a photograph whose `photographs.set_aside_reason` is not null is left out
    of the result (its rows stay).
  - The result's order is not fixed.
- `Photograph`: `photograph_id` (str), `copies` (list of `Copy`, best first in SRC-07's order:
  licence tier, 1 before 2, then the original's pixel count, largest first), `best_known`
  (bool: True when any of its copies was matched by `wikidata_p18`).
- `Copy`: `candidate_id`, `teacher_id`, `source`, `source_id`, `matched_by`, `licence_tier`,
  `width`, `height` (the original's, from the source), `file_url`, `preview_url`,
  `preview_sha256`, `image` (the decoded preview, a NumPy uint8 array, grey or RGB: what F-43
  reads) and `best_known` (the photograph's flag, on every copy).
- `download_original(ctx, copy, portrait_id) -> StoredOriginal`: one `ctx.http.get(copy.file_url)`;
  the bytes are stored byte for byte with `ctx.store.put` at F-37's
  `portrait_path(copy.teacher_id, portrait_id, "original.<ext>")`, `<ext>` from the file's own
  bytes (`jpg` for a JPEG, `png`, `tif`). The SHA-256 and size are written to the copy's
  rights-log row (`sha256`, `bytes`). **The SHA-256 is checked on a second fetch:** when the
  row already holds a `sha256` from an earlier download and the new bytes' SHA-256 differs,
  `OriginalChanged` (in the same module) is raised, and nothing is stored and the row is left
  as it was.
- `StoredOriginal`: `rel_path` (the store path above), `sha256` (hex), `bytes` (int).

Fixtures: `tests/fixtures/f11/world.py` (fake sources registered for one test by replacing
`portraits.sources.registered.__path__`, an `httpx.MockTransport` image server behind F-06's
real client, and F-42's pictures, read-only); see its README. Models answer through F-17's
`stub_model_client`, with no answers: every grouping here is settled in code.
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f11"


def _load_helpers():
    name = "f11_world"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "world.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


w = _load_helpers()

TID = "charles-fillmore"
ALL_SOURCES = ["commons", "loc", "wellcome"]


@dataclass
class Teacher:
    teacher_id: str = TID
    name: str = "Charles Fillmore"
    aliases: list[str] = field(default_factory=lambda: ["Charles Sherlock Fillmore"])
    born: int | None = 1854
    died: int | None = 1948
    wikidata_qid: str | None = "Q9900001101"
    lcnaf_id: str | None = "n99900101"
    key_works: list[str] = field(default_factory=lambda: ["Christian Healing"])
    notes: str | None = "stream: Unity; tier 1"


class SpyStore:
    """F-37's temporary store, keeping every `put`."""

    def __init__(self, inner):
        self.inner = inner
        self.puts: list[str] = []

    def put(self, rel_path, data):
        self.puts.append(rel_path)
        return self.inner.put(rel_path, data)

    def get(self, rel_path):
        return self.inner.get(rel_path)

    def exists(self, rel_path):
        return self.inner.exists(rel_path)

    def check(self):
        return self.inner.check()

    def path(self, rel_path):
        return self.inner.path(rel_path)

    @property
    def root(self):
        return self.inner.root


@pytest.fixture(autouse=True)
def _fresh_world():
    w.reset()
    yield
    w.reset()
    w.forget_fakes()


def _insert_teacher(db, t: Teacher) -> None:
    import json

    db.execute(
        "INSERT INTO teachers (teacher_id, name, aliases, born, died, wikidata_qid, lcnaf_id,"
        " key_works, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            t.teacher_id,
            t.name,
            json.dumps(t.aliases),
            t.born,
            t.died,
            t.wikidata_qid,
            t.lcnaf_id,
            json.dumps(t.key_works),
            t.notes,
        ),
    )
    db.commit()


@dataclass
class Rig:
    ctx: object
    server: object
    store: SpyStore
    stub: object
    teacher: Teacher


def _rig(tmp_path, monkeypatch, *, sources=ALL_SOURCES, overrides=None, teacher=None,
         name="a", server=None, register=True) -> Rig:
    from portraits.config import Env, load_settings
    from portraits.context import FakeClock, make_test_ctx
    from portraits.db.store import open_test_db
    from portraits.files import temp_archive_store
    from portraits.models.stub import stub_model_client
    from portraits.net.client import make_http_client

    if register:
        w.register_fakes(monkeypatch, tmp_path / "fake_sources", list(sources))
    server = server or w.ImageServer()
    settings = load_settings(overrides or {})
    http = make_http_client(
        settings,
        Env.for_tests(),
        mode="live",
        transport=server,
        clock=FakeClock(),
        cache_dir=tmp_path / "work" / f"http-cache-{name}",
    )
    store = SpyStore(temp_archive_store(tmp_path))
    stub = stub_model_client({})
    db = open_test_db()
    teacher = teacher or Teacher()
    _insert_teacher(db, teacher)
    ctx = make_test_ctx(settings=settings, http=http, store=store, models=stub, db=db)
    return Rig(ctx, server, store, stub, teacher)


def _offer(server, cand, picture: str) -> bytes:
    """Serve the candidate's preview (and its full file, so a wrong fetch is seen, not a 404)."""
    pic = w.pictures()[picture]
    preview = w.jpeg(pic)
    server.serve(cand.preview_url, preview)
    if cand.file_url != cand.preview_url:
        server.serve(cand.file_url, w.jpeg(pic, quality=100))
    return preview


def _rows(db, teacher_id=TID) -> dict[str, dict]:
    cur = db.execute("SELECT * FROM candidates WHERE teacher_id = ?", (teacher_id,))
    cols = [d[0] for d in cur.description]
    return {r[cols.index("candidate_id")]: dict(zip(cols, r, strict=True)) for r in cur.fetchall()}


def _archive_files(tmp_path) -> list[Path]:
    root = tmp_path / "archive"
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


def _by_member(photos, candidate_id):
    hits = [p for p in photos if candidate_id in [c.candidate_id for c in p.copies]]
    assert len(hits) == 1, (candidate_id, [[c.candidate_id for c in p.copies] for p in photos])
    return hits[0]


# --- the main example's world -------------------------------------------------------------

C1 = "File:F11 Fillmore 1900.jpg"


def _main_world(server):
    """Commons: one file reached by two rules (P180 first, then P18). LoC: a copy of that
    photograph and a refused file. Wellcome: a larger copy, and a different photograph."""
    c1_p180 = w.candidate("commons", C1, verdict="tier2", licence_kind="cc_by_sa",
                          matched_by="commons_p180", width=4000, height=5600)
    c1_p18 = w.candidate("commons", C1, verdict="tier2", licence_kind="cc_by_sa",
                         matched_by="wikidata_p18", width=4000, height=5600)
    l1 = w.candidate("loc", "9990011001", licence_kind="no_known_restrictions",
                     width=2000, height=2800)
    l2 = w.candidate("loc", "9990011002", verdict="refused", width=2500, height=3000,
                     verdict_reason="rights statement: in copyright")
    w1 = w.candidate("wellcome", "f11w0001", width=3000, height=4200)
    w2 = w.candidate("wellcome", "f11w0002", verdict="tier2", licence_kind="cc_by",
                     width=1200, height=1700)
    w.WORLD.found.update({"commons": [c1_p180, c1_p18], "loc": [l1, l2], "wellcome": [w1, w2]})
    previews = {
        f"commons:{C1}": _offer(server, c1_p18, "charles-fillmore"),
        "loc:9990011001": _offer(server, l1, "charles-fillmore/half size"),
        "wellcome:f11w0001": _offer(server, w1, "charles-fillmore/crop 80%"),
        "wellcome:f11w0002": _offer(server, w2, "emilie-cady"),
    }
    _offer(server, l2, "ernest-holmes")
    return {"c1": c1_p18, "l1": l1, "l2": l2, "w1": w1, "w2": w2}, previews


def test_f11_main_example_three_sources_give_two_photographs_refusal_logged_duplicate_merged_copies_in_src07_order(  # noqa: E501
    tmp_path, monkeypatch
):
    from portraits.sources.candidates import gather_photographs

    rig = _rig(tmp_path, monkeypatch)
    cands, previews = _main_world(rig.server)

    photos = gather_photographs(rig.ctx, rig.teacher)

    assert len(photos) == 2
    p1 = _by_member(photos, f"commons:{C1}")
    p2 = _by_member(photos, "wellcome:f11w0002")
    assert p1 is not p2 and p1.photograph_id != p2.photograph_id
    # SRC-07: licence tier first (tier 1 before the larger tier-2 file), then pixel count
    assert [c.candidate_id for c in p1.copies] == [
        "wellcome:f11w0001",
        "loc:9990011001",
        f"commons:{C1}",
    ]
    assert [c.candidate_id for c in p2.copies] == ["wellcome:f11w0002"]
    # the duplicate merged, keeping the strongest rule
    commons_copies = [c for p in photos for c in p.copies if c.source == "commons"]
    assert len(commons_copies) == 1
    assert commons_copies[0].matched_by == "wikidata_p18"
    # the refused file is in no photograph
    assert all(c.candidate_id != "loc:9990011002" for p in photos for c in p.copies)

    for p in photos:
        for c in p.copies:
            assert c.teacher_id == TID
            assert c.preview_sha256 == w.sha(previews[c.candidate_id])
            assert isinstance(c.image, np.ndarray) and c.image.dtype == np.uint8
    first = p1.copies[0]
    assert (first.source, first.source_id, first.licence_tier) == ("wellcome", "f11w0001", 1)
    assert (first.width, first.height) == (3000, 4200)
    assert first.preview_url == cands["w1"].preview_url
    assert first.file_url == cands["w1"].file_url

    # the rights log: one row per original considered, the refusal included
    rows = _rows(rig.ctx.db)
    assert set(rows) == {
        f"commons:{C1}",
        "loc:9990011001",
        "loc:9990011002",
        "wellcome:f11w0001",
        "wellcome:f11w0002",
    }
    assert rows["loc:9990011002"]["verdict"] == "refused"
    assert rows[f"commons:{C1}"]["matched_by"] == "wikidata_p18"
    for cid, digest in ((k, w.sha(v)) for k, v in previews.items()):
        assert rows[cid]["preview_sha256"] == digest, cid
    for p in photos:
        for c in p.copies:
            assert rows[c.candidate_id]["photograph_id"] == p.photograph_id
    stored = dict(rig.ctx.db.execute("SELECT photograph_id, teacher_id FROM photographs"))
    assert stored.get(p1.photograph_id) == TID and stored.get(p2.photograph_id) == TID

    # the failure example: no preview of the refusal, no full original, nothing in the archive
    assert cands["l2"].preview_url not in rig.server.requests
    files = {c.file_url for c in cands.values()}
    assert not files & set(rig.server.requests), rig.server.requests
    assert rig.store.puts == []
    assert _archive_files(tmp_path) == []
    assert rig.server.unmatched == []
    assert rig.stub.requests == []


def test_f11_at_most_max_candidates_per_teacher_previews_from_sized_links_kept_out_of_the_archive_and_no_full_original_fetched(  # noqa: E501
    tmp_path, monkeypatch
):
    from portraits.sources.candidates import gather_photographs

    system_tmp = tmp_path / "system-tmp"
    system_tmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(system_tmp))
    monkeypatch.setattr(tempfile, "tempdir", str(system_tmp))

    rig = _rig(tmp_path, monkeypatch, overrides={"max_candidates_per_teacher": 2})
    a = w.candidate("commons", "File:F11 a.jpg", matched_by="wikidata_p18", width=800, height=1000)
    b = w.candidate("commons", "File:F11 b.jpg", matched_by="commons_p180", width=3000,
                    height=4000)
    c = w.candidate("commons", "File:F11 c.jpg", matched_by="commons_p180", width=1000,
                    height=1200)
    d = w.candidate("loc", "9990012004", width=6000, height=8000)
    e = w.candidate("wellcome", "f11w0005", width=5000, height=7000)
    w.WORLD.found.update({"commons": [c, b, a], "loc": [d], "wellcome": [e]})
    for cand, pic in ((a, "charles-fillmore"), (b, "emilie-cady"), (c, "ernest-holmes"),
                      (d, "charles-fillmore/half size"), (e, "emilie-cady/crop 80%")):
        _offer(rig.server, cand, pic)
    before = {p for p in tmp_path.rglob("*") if p.is_file()}

    photos = gather_photographs(rig.ctx, rig.teacher)

    # by rule first (the small P18 file beats the 48-megapixel R3 one), then by size
    assert sorted(set(rig.server.requests)) == sorted({a.preview_url, b.preview_url})
    assert len(rig.server.requests) <= 2
    members = sorted(c.candidate_id for p in photos for c in p.copies)
    assert members == ["commons:File:F11 a.jpg", "commons:File:F11 b.jpg"]
    assert len(photos) == 2
    # no full original while gathering
    for cand in (a, b, c, d, e):
        assert cand.file_url not in rig.server.requests
    # previews only in memory or under the work folder, never in the archive
    assert rig.store.puts == []
    assert _archive_files(tmp_path) == []
    work = (tmp_path / "work").resolve()
    fakes = (tmp_path / "fake_sources").resolve()  # the fakes' own __pycache__
    new = {p for p in tmp_path.rglob("*") if p.is_file()} - before
    outside = [
        p for p in new
        if not p.resolve().is_relative_to(work) and not p.resolve().is_relative_to(fakes)
    ]
    assert outside == [], outside


def test_f11_download_original_checks_the_sha256_on_a_second_fetch_and_stores_original_ext_under_the_portraits_folder(  # noqa: E501
    tmp_path, monkeypatch
):
    from portraits.sources.candidates import OriginalChanged, download_original, gather_photographs

    rig = _rig(tmp_path, monkeypatch, sources=["commons"])
    cand = w.candidate("commons", C1, matched_by="wikidata_p18", width=250, height=350)
    w.WORLD.found["commons"] = [cand]
    _offer(rig.server, cand, "charles-fillmore")
    full = w.jpeg(w.pictures()["charles-fillmore"], quality=100)
    rig.server.serve(cand.file_url, full)

    photos = gather_photographs(rig.ctx, rig.teacher)
    assert len(photos) == 1
    copy = photos[0].copies[0]
    assert cand.file_url not in rig.server.requests

    got = download_original(rig.ctx, copy, f"{TID}-1")
    assert cand.file_url in rig.server.requests
    assert got.rel_path == f"portraits/{TID}/{TID}-1/original.jpg"
    assert (tmp_path / "archive" / got.rel_path).read_bytes() == full
    assert (got.sha256, got.bytes) == (w.sha(full), len(full))
    row = _rows(rig.ctx.db)[f"commons:{C1}"]
    assert (row["sha256"], row["bytes"]) == (w.sha(full), len(full))

    # a second fetch whose SHA-256 matches the recorded one is stored as usual
    again = download_original(rig.ctx, copy, f"{TID}-2")
    assert again.rel_path == f"portraits/{TID}/{TID}-2/original.jpg"
    assert again.sha256 == w.sha(full)
    assert (tmp_path / "archive" / again.rel_path).read_bytes() == full

    # a second fetch that no longer matches the recorded SHA-256 is refused, storing nothing
    recorded = "f" * 64
    rig.ctx.db.execute(
        "UPDATE candidates SET sha256 = ? WHERE candidate_id = ?", (recorded, f"commons:{C1}")
    )
    rig.ctx.db.commit()
    puts_before = list(rig.store.puts)
    with pytest.raises(OriginalChanged):
        download_original(rig.ctx, copy, f"{TID}-3")
    assert rig.store.puts == puts_before
    folder = tmp_path / "archive" / "portraits" / TID / f"{TID}-3"
    assert not folder.exists() or not any(p.is_file() for p in folder.rglob("*"))
    assert _rows(rig.ctx.db)[f"commons:{C1}"]["sha256"] == recorded


def test_f11_set_aside_photographs_are_left_out(tmp_path, monkeypatch):
    from portraits.sources.candidates import gather_photographs

    rig = _rig(tmp_path, monkeypatch)
    _main_world(rig.server)
    first = gather_photographs(rig.ctx, rig.teacher)
    fillmore = _by_member(first, f"commons:{C1}").photograph_id
    cady = _by_member(first, "wellcome:f11w0002").photograph_id
    rows_before = _rows(rig.ctx.db)

    rig.ctx.db.execute(
        "UPDATE photographs SET set_aside_reason = ?, set_aside_at = ? WHERE photograph_id = ?",
        ("draft failed twice", "2026-12-09T02:00:00Z", fillmore),
    )
    rig.ctx.db.commit()

    second = gather_photographs(rig.ctx, rig.teacher)
    assert [p.photograph_id for p in second] == [cady]
    assert all(c.candidate_id == "wellcome:f11w0002" for p in second for c in p.copies)
    rows_after = _rows(rig.ctx.db)
    assert set(rows_after) == set(rows_before)
    assert rows_after[f"commons:{C1}"]["photograph_id"] == fillmore
    reason = rig.ctx.db.execute(
        "SELECT set_aside_reason FROM photographs WHERE photograph_id = ?", (fillmore,)
    ).fetchone()[0]
    assert reason == "draft failed twice"


def test_f11_the_best_known_flag_is_set_on_the_p18_photograph_and_its_copies(
    tmp_path, monkeypatch
):
    from portraits.sources.candidates import gather_photographs

    rig = _rig(tmp_path, monkeypatch, sources=["commons", "loc"])
    p18 = w.candidate("commons", "File:F11 Holmes P18.jpg", verdict="tier2",
                      licence_kind="cc_by", matched_by="wikidata_p18", width=900, height=1200)
    copy_of_p18 = w.candidate("loc", "9990015001", width=3000, height=4000)
    other = w.candidate("loc", "9990015002", width=4000, height=5000)
    w.WORLD.found.update({"commons": [p18], "loc": [other, copy_of_p18]})
    _offer(rig.server, p18, "ernest-holmes")
    _offer(rig.server, copy_of_p18, "ernest-holmes/crop 80%")
    _offer(rig.server, other, "charles-fillmore")

    photos = gather_photographs(rig.ctx, rig.teacher)

    assert len(photos) == 2
    known = _by_member(photos, "commons:File:F11 Holmes P18.jpg")
    plain = _by_member(photos, "loc:9990015002")
    assert [c.candidate_id for c in known.copies] == [
        "loc:9990015001",
        "commons:File:F11 Holmes P18.jpg",
    ]
    assert known.best_known is True
    assert all(c.best_known is True for c in known.copies)
    assert plain.best_known is False
    assert all(c.best_known is False for c in plain.copies)


def test_f11_changing_a_teachers_notes_changes_none_of_their_candidates(tmp_path, monkeypatch):
    from portraits.sources.candidates import gather_photographs

    results = []
    server = w.ImageServer()
    _main_world(server)
    for i, notes in enumerate(
        [
            "stream: Unity; tier 1",
            "File:F11 Fillmore 1900.jpg Q9900001102 n00000001 Ernest Holmes 1887-1960; skip loc",
        ]
    ):
        rig = _rig(tmp_path, monkeypatch, teacher=Teacher(notes=notes), name=f"n{i}",
                   server=server, register=(i == 0))
        photos = gather_photographs(rig.ctx, rig.teacher)
        shape = sorted(
            (tuple((c.candidate_id, c.preview_sha256, c.best_known) for c in p.copies),
             p.best_known)
            for p in photos
        )
        rows = sorted(
            (r["candidate_id"], r["verdict"], r["matched_by"], r["licence_tier"],
             r["preview_sha256"])
            for r in _rows(rig.ctx.db).values()
        )
        results.append((shape, rows))
    assert len(results[0][0]) == 2
    assert results[0] == results[1]


def test_f11_only_registered_sources_are_asked_so_a_parked_source_is_simply_missing(
    tmp_path, monkeypatch
):
    from portraits.sources.candidates import gather_photographs

    rig = _rig(tmp_path, monkeypatch, sources=["commons", "loc"])  # wellcome parked
    cands, _ = _main_world(rig.server)

    photos = gather_photographs(rig.ctx, rig.teacher)

    assert sorted(w.WORLD.asked()) == ["commons", "loc"]
    for _, client, teacher in w.WORLD.calls:
        assert client is rig.ctx.http
        assert teacher is rig.teacher
    assert all(c.source in ("commons", "loc") for p in photos for c in p.copies)
    assert len(photos) == 1
    assert [c.candidate_id for c in photos[0].copies] == ["loc:9990011001", f"commons:{C1}"]
    assert not any(cid.startswith("wellcome:") for cid in _rows(rig.ctx.db))
    # only the two previews were fetched: no real source (Wikidata, LoC search, Wellcome) asked
    assert sorted(set(rig.server.requests)) == sorted(
        {cands["c1"].preview_url, cands["l1"].preview_url}
    )
    assert rig.server.unmatched == []
