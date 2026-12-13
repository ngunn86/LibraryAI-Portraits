"""Review batch D2, part 3: delivery packages (F-58's `make_packages`) for Neon 5.2 and 5.11.

Regression tests for Gemini Neon's Phase 5 audit (`brain/reviews/phase-5-gemini.md`), with the
fixes accepted in `brain/reviews/phase-5-gemini-triage.md`:

- **Neon 5.2:** `delivery/package.py`'s `_teacher()` maps the database's words to the contract's:
  - `teachers.dates_from = 'resolved_by_tool'` (written by IN-13's enrichment,
    `teachers/enrich.py`) becomes the manifest's `teacher.dates_from = 'wikidata_and_loc'`;
  - `teachers.ids_from = 'refused'` (a list Q-id SRC-06a refused, `teachers/sync.py`) becomes
    `teacher.ids_from = 'none'`;
  - `ids_from = 'resolved_by_tool'` stays as it is (the contract has that word), and a missing
    value is still `none`.
  Such a teacher's portrait becomes its package (`<portrait_id>-v1`, passing F-03's
  `validate_package_folder`), nothing is reported `failed`, and `deliver_cursor` passes its entry
  (it no longer holds every later entry).
- **Neon 5.11, package part:** the package step **holds** a portrait whose request isn't settled
  yet: a portrait whose `request_id` names a `requests` row with a status other than `done`,
  `refused` or `conflict` (here `running`) gets no package, and the cursor stays before its
  `published` entry (later entries may still be made, as for a refused manifest). Once the
  request is settled (here `done`, with the corrected `replaces_waiting` that F-45's `_done()`
  writes), the next `make_packages` makes its package, from the corrected record, as `-v1`, and
  the cursor passes it. Whether the held entry is also listed in the report's `skipped` is the
  builder's choice; it isn't in `made` or `failed`.

Shapes are F-58's (`tests/acceptance/test_f58_packages.py`'s docstring); the world comes from
F-58's helpers (`tests/fixtures/f58/f58_helpers.py`, read only), which publish through F-24.
Each test has its own store under `tmp_path` and its own database; nothing reaches the network.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_F58 = Path(__file__).resolve().parents[1] / "fixtures" / "f58" / "f58_helpers.py"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


H = _load("d2_f58_helpers", _F58)
TID = H.TID


def _make(ctx):
    from portraits.delivery.package import make_packages

    return make_packages(ctx)


def _valid(folder: Path) -> list:
    from portraits.delivery.contract import validate_package_folder

    return validate_package_folder(folder)


def _published_entry(db, pid: str) -> int:
    return db.execute("SELECT change_id FROM changes WHERE kind = 'published' AND portrait_id = ?",
                      (pid,)).fetchone()[0]


def _ids(entries, key: str = "portrait_id") -> list:
    return [H.get(e, key) for e in entries]


# --- Neon 5.2: enriched and refused-id teachers -----------------------------------------------


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        # IN-13 enrichment found the years (and the ids) itself
        (dict(born=1854, died=1948, dates_from="resolved_by_tool", ids_from="resolved_by_tool"),
         {"dates_from": "wikidata_and_loc", "ids_from": "resolved_by_tool"}),
        # the list's Q-id was refused by SRC-06a: no Q-id kept
        (dict(wikidata_qid=None, lcnaf_id=None, ids_from="refused"),
         {"ids_from": "none", "dates_from": "list"}),
        # both at once
        (dict(wikidata_qid=None, lcnaf_id=None, ids_from="refused",
              dates_from="resolved_by_tool"),
         {"ids_from": "none", "dates_from": "wikidata_and_loc"}),
    ],
    ids=["enriched", "refused-id", "both"],
)
def test_d2_enriched_and_refused_id_teachers_packages_pass_the_contract(
        tmp_path, changes, expected):
    """Neon 5.2: the teacher block maps `resolved_by_tool` dates and `refused` ids to the
    contract's words; the package is made and the cursor passes its entry."""
    ctx = H.make_ctx(tmp_path)
    H.add_teacher(ctx.db, **changes)
    pid = H.publish(ctx)
    later = H.publish(ctx)  # a later entry, which a held cursor would keep re-reading

    report = _make(ctx)

    assert list(report.failed) == []
    assert list(report.made) == [f"{pid}-v1", f"{later}-v1"]
    folder = H.package_dir(ctx, f"{pid}-v1")
    assert _valid(folder) == []
    teacher = H.manifest(ctx, f"{pid}-v1")["teacher"]
    for key, value in expected.items():
        assert teacher[key] == value, key
    for key in ("born", "died", "wikidata_qid", "lcnaf_id"):
        assert teacher[key] == dict(H.TEACHER, **changes)[key], key
    assert H.cursor(ctx.db) == _published_entry(ctx.db, later)

    # nothing waits for a repair: deliver again makes nothing and fails nothing
    again = _make(ctx)
    assert list(again.made) == [] and list(again.failed) == []
    assert H.cursor(ctx.db) == _published_entry(ctx.db, later)


# --- Neon 5.11: the package step holds a portrait whose request isn't settled -----------------


def test_d2_a_portrait_whose_request_is_not_settled_is_held_until_it_is(tmp_path):
    """Neon 5.11 (package): a portrait published for a request still `running` gets no
    package and holds the cursor; once the request is `done` it's packaged from the corrected
    record."""
    ctx = H.make_ctx(tmp_path)
    H.add_teacher(ctx.db)
    waiting = H.publish(ctx)
    first = _make(ctx)
    assert list(first.made) == [f"{waiting}-v1"]
    before_cursor = H.cursor(ctx.db)

    # try_again on the waiting portrait: the remake is published, but F-45 hasn't settled the
    # request yet (it stops between publishing and `_done()`, or deliver runs in between)
    req = "req-d2-try-again"
    with ctx.db:
        ctx.db.execute(
            "INSERT INTO requests (request_id, teacher_id, portrait_id, kind, note, status,"
            " received_at, updated) VALUES (?, ?, ?, 'try_again', ?, 'running', ?, ?)",
            (req, TID, waiting, "Softer dots, please.", "2026-12-09T01:00:00.000000Z",
             "2026-12-09T01:30:00.000000Z"),
        )
    remake = H.publish(ctx, request_id=req, attempt=2)  # replaces_waiting not yet written
    other = H.publish(ctx)  # a later portrait with no request

    held = _make(ctx)
    assert f"{remake}-v1" not in list(held.made)
    assert remake not in _ids(held.failed)
    assert not H.package_dir(ctx, f"{remake}-v1").exists()
    assert not (H.outgoing(ctx) / TID).exists() or not any(
        p.name.startswith(f"{remake}-v") for p in (H.outgoing(ctx) / TID).iterdir())
    assert H.count(ctx.db, "SELECT count(*) FROM packages WHERE portrait_id = ?", remake) == 0
    cur = H.cursor(ctx.db)
    assert (cur or 0) >= (before_cursor or 0)
    assert (cur or 0) < _published_entry(ctx.db, remake)  # the cursor stays before it

    # F-45 settles it: `_done()` writes the takeover and marks the request done
    with ctx.db:
        ctx.db.execute("UPDATE portraits SET replaces_waiting = ? WHERE portrait_id = ?",
                       (waiting, remake))
        ctx.db.execute("UPDATE requests SET status = 'done', result_portrait_id = ? "
                       "WHERE request_id = ?", (remake, req))

    settled = _make(ctx)
    assert f"{remake}-v1" in list(settled.made)
    assert not H.package_dir(ctx, f"{remake}-v2").exists()
    folder = H.package_dir(ctx, f"{remake}-v1")
    assert _valid(folder) == []
    m = H.manifest(ctx, f"{remake}-v1")
    assert m["request_id"] == req
    assert m["portrait"]["replaces_waiting"] == waiting  # the corrected record, not the early one
    assert H.package_dir(ctx, f"{other}-v1").is_dir()
    assert H.cursor(ctx.db) >= _published_entry(ctx.db, other)
