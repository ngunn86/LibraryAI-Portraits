"""Review batch D6, part 3: regression tests for Neon's Phase 5 audit, finding 5.16 (`approve`,
IN-07, OUT-16).

Shapes (F-45's, as `test_f45_decisions.py` fixes them, with the accepted fix of
`brain/reviews/phase-5-gemini-triage.md`): `delivery.outbox.apply_item(ctx, item)` answers an
`approve` item `conflict`, changing nothing, unless its `package` names the item's portrait
(`package.rsplit("-v", 1)[0] == portrait_id`) and that portrait's newest version sent
(`MAX(packages.version)` of kind `package` for the portrait). So these are conflicts: a version
newer than any sent, and any version of a portrait with no package sent. A conflict is one
`answered` change with the item's id, as F-45 has it.

A package of another portrait is already refused before that, by the outbox contract's cross
check (`delivery/contract.py`, `_cross_outbox`: "not one of this portrait's", outcome
`invalid`, owned by no D6 file); its test is a guard that accepts `invalid` or `conflict`, so
long as nothing is approved or changed.

F-45's fixture world (`tests/fixtures/f45/f45_helpers.py`, read only): portraits published by
F-24's `publish_portrait` and packaged by F-58's `make_packages` (`package=False` leaves one
unpackaged).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "d6" / "d6_helpers.py"


def _load():
    import importlib.util

    if "d6_helpers" in sys.modules:
        return sys.modules["d6_helpers"]
    spec = importlib.util.spec_from_file_location("d6_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["d6_helpers"] = module
    spec.loader.exec_module(module)
    return module


D = _load()
H = D.f45()
TID = H.TID


@pytest.fixture()
def ctx(tmp_path):
    return H.make_ctx(tmp_path, None, H.portraits_key())


def apply(ctx, item):
    from portraits.delivery.outbox import apply_item

    return apply_item(ctx, item)


def _newest(ctx, pid):
    return ctx.db.execute("SELECT MAX(version) FROM packages WHERE kind = 'package'"
                          " AND portrait_id = ?", (pid,)).fetchone()[0]


def _assert_conflict_changing_nothing(ctx, the_item, pid, why):
    before, files = H.state(ctx.db), H.store_files(ctx)
    result = apply(ctx, the_item)
    assert result.outcome == "conflict", f"{why}: {result}"
    assert H.status(ctx.db, pid) == "waiting", f"{why}: the portrait was approved"
    assert H.state(ctx.db) == before, f"{why}: something changed"
    assert H.store_files(ctx) == files, f"{why}: a file was rewritten"
    assert H.answered(ctx.db) == [the_item["id"]], why


def test_d6_approve_naming_another_portraits_package_is_refused(ctx):
    """Neon 5.16 (guard): an approve for one portrait whose `package` names another portrait
    (sent, at a version that portrait has) is refused, never applied, and changes nothing."""
    p1 = H.publish(ctx)
    p2 = H.publish(ctx)
    assert _newest(ctx, p1) == 1 and _newest(ctx, p2) == 1
    the_item = H.item(41, "approve", TID, p1, package=f"{p2}-v1")
    before, files = H.state(ctx.db), H.store_files(ctx)
    result = apply(ctx, the_item)
    assert result.outcome in ("conflict", "invalid"), result
    assert H.status(ctx.db, p1) == "waiting" and H.status(ctx.db, p2) == "waiting"
    assert H.state(ctx.db) == before and H.store_files(ctx) == files


def test_d6_approve_naming_a_version_never_sent_is_a_conflict(ctx):
    """Neon 5.16: an approve naming a version newer than any sent (`-v99` when only v1 went)
    is a conflict."""
    pid = H.publish(ctx)
    assert _newest(ctx, pid) == 1
    _assert_conflict_changing_nothing(ctx, H.approve_item(42, pid, version=99), pid,
                                      "a version never sent")


def test_d6_approve_of_a_portrait_with_no_package_sent_is_a_conflict(ctx):
    """Neon 5.16: an approve for a portrait with no `packages` row at all (nothing sent) is a
    conflict."""
    pid = H.publish(ctx, package=False)
    assert _newest(ctx, pid) is None
    _assert_conflict_changing_nothing(ctx, H.approve_item(43, pid), pid, "no package sent")


def test_d6_approve_naming_the_newest_version_sent_still_applies(ctx):
    """Neon 5.16 (guard): the portrait's own newest package applies as before."""
    pid = H.publish(ctx)
    result = apply(ctx, H.approve_item(44, pid, version=_newest(ctx, pid)))
    assert result.outcome == "applied", result
    assert H.status(ctx.db, pid) == "approved"
