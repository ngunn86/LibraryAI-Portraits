"""F-48's test helpers: F-23's stub world over several runs, and the library's decisions written
into the database the way F-45 will apply them (F-45 isn't needed: the card's Test data).

Nothing here is product code, and nothing is recorded: see this folder's README. Loaded by F-48's
acceptance tests by file path, under the module name `f48_helpers`.

- `load_world()`: F-23's `tests/fixtures/f23/world.py`, read-only, loaded under the name it
  expects (`f23_world`).
- `hide(world, *keys)` / `reveal(world, *keys)`: take copies out of, or put them back into, what
  the fake sources find for their teacher, so a copy can "turn up" on a later run. The copy's
  preview and original stay served all along; only the sources' answers change.
- `later_run(world, days=35)`: moves the fake clock on (a monthly search is due after 30 days).
- `approve`, `set_main`, `turn_down`, `correct`: one library decision each, applied in one
  transaction as F-45 will apply it (IN-07):
  - every one adds a `library_decisions` row (its own `decision_id`, `portrait_id`,
    `teacher_id`, `kind`, `reason` / `field` / `value` as the kind needs, `decided_by`
    `f48-admin`, `status` `applied`, `at` and `received_at` the clock's now) and a
    `portrait_events` row (actor `library`), then rewrites the portrait's `record.json`
    (F-24's `write_record_json`);
  - `approve`: `status` `approved`;
  - `set_main`: `main` 1 on this portrait, 0 on the teacher's others;
  - `turn_down(reason)`: `status` `turned_down`, `main` 0, and the photograph set aside
    (`photographs.set_aside_reason` `turned down by the library: <reason>`, `set_aside_at`);
    the reason itself is read from the `library_decisions` row;
  - `correct(field, value)`: `approx_date` becomes `{"value": <year>, "precision": "year",
    "from": "library"}`, or `best_known` becomes `{"value": <bool>, "from": "library"}`.
- `portrait_files(world, portrait_id)`: every file in the portrait's folder, name -> SHA-256.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
F23_WORLD = ROOT / "tests" / "fixtures" / "f23" / "world.py"
ADMIN = "f48-admin"


def load_world():
    """F-23's world module (read-only), loaded once under the name its fake sources look up."""
    name = "f23_world"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, F23_WORLD)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# --- which copies the sources find --------------------------------------------------------------

_HIDDEN: dict[int, dict[str, tuple[str, str, object]]] = {}


def hide(world, *keys: str) -> None:
    """The sources stop finding these copies (until `reveal`)."""
    hidden = _HIDDEN.setdefault(id(world), {})
    for key in keys:
        copy = world.copies[key]
        found = world.found[copy.teacher_id].get(copy.spec.source, [])
        for cand in list(found):
            if cand.source_id == copy.source_id:
                found.remove(cand)
                hidden[key] = (copy.teacher_id, copy.spec.source, cand)
                break
        else:
            raise AssertionError(f"F-48 helpers: copy {key} isn't among the sources' answers")


def reveal(world, *keys: str) -> None:
    """The sources find these copies again, from now on."""
    hidden = _HIDDEN.setdefault(id(world), {})
    for key in keys:
        teacher_id, source, cand = hidden.pop(key)
        world.found[teacher_id].setdefault(source, []).append(cand)


def later_run(world, days: int = 35) -> None:
    world.clock.advance(days * 86400)


# --- the library's decisions --------------------------------------------------------------------

_COUNTER = {"n": 0}


def _now(world) -> str:
    from portraits.db.store import utc_iso

    return utc_iso(world.clock.now())


def _teacher_of(world, portrait_id: str) -> str:
    row = world.ctx.db.execute(
        "SELECT teacher_id FROM portraits WHERE portrait_id = ?", (portrait_id,)
    ).fetchone()
    if row is None:
        raise AssertionError(f"F-48 helpers: no portrait {portrait_id}")
    return row[0]


def _decide(world, portrait_id: str, kind: str, event: str, detail: str, sql: list,
            *, reason=None, field=None, value=None) -> None:
    from portraits.pipeline.portrait import write_record_json

    db = world.ctx.db
    now = _now(world)
    teacher_id = _teacher_of(world, portrait_id)
    _COUNTER["n"] += 1
    decision_id = f"f48-decision-{_COUNTER['n']:04d}"
    with db:
        for statement, params in sql:
            db.execute(statement, params)
        db.execute(
            "INSERT INTO library_decisions (decision_id, portrait_id, teacher_id, kind, reason,"
            " field, value, decided_by, payload, status, at, received_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'applied', ?, ?)",
            (decision_id, portrait_id, teacher_id, kind, reason, field,
             None if value is None else json.dumps(value), ADMIN,
             json.dumps({"id": decision_id, "kind": kind, "portrait_id": portrait_id,
                         "teacher_id": teacher_id, "reason": reason, "field": field,
                         "value": value}),
             now, now),
        )
        db.execute(
            "INSERT INTO portrait_events (portrait_id, event, detail, actor, at)"
            " VALUES (?, ?, ?, 'library', ?)",
            (portrait_id, event, detail, now),
        )
    write_record_json(world.ctx, portrait_id)


def approve(world, portrait_id: str) -> None:
    now = _now(world)
    _decide(world, portrait_id, "approve", "approved", "approved by the library", [
        ("UPDATE portraits SET status = 'approved', updated = ? WHERE portrait_id = ?",
         (now, portrait_id)),
    ])


def set_main(world, portrait_id: str) -> None:
    now = _now(world)
    teacher_id = _teacher_of(world, portrait_id)
    _decide(world, portrait_id, "set_main", "main", "made the main portrait", [
        ("UPDATE portraits SET main = 0 WHERE teacher_id = ?", (teacher_id,)),
        ("UPDATE portraits SET main = 1, updated = ? WHERE portrait_id = ?", (now, portrait_id)),
    ])


def turn_down(world, portrait_id: str, reason: str) -> None:
    now = _now(world)
    photograph_id = world.ctx.db.execute(
        "SELECT photograph_id FROM portraits WHERE portrait_id = ?", (portrait_id,)
    ).fetchone()[0]
    _decide(world, portrait_id, "turn_down", "turned_down", f"turned down: {reason}", [
        ("UPDATE portraits SET status = 'turned_down', main = 0, updated = ?"
         " WHERE portrait_id = ?", (now, portrait_id)),
        ("UPDATE photographs SET set_aside_reason = ?, set_aside_at = ?"
         " WHERE photograph_id = ?",
         (f"turned down by the library: {reason}", now, photograph_id)),
    ], reason=reason)


def correct(world, portrait_id: str, field: str, value) -> None:
    now = _now(world)
    if field == "approx_date":
        stored = {"value": value, "precision": "year", "from": "library"}
    elif field == "best_known":
        stored = {"value": bool(value), "from": "library"}
    else:
        raise ValueError(field)
    _decide(world, portrait_id, "correct", "corrected", f"{field} corrected to {value!r}", [
        (f"UPDATE portraits SET {field} = ?, updated = ? WHERE portrait_id = ?",
         (json.dumps(stored), now, portrait_id)),
    ], field=field, value=value)


# --- reading back -------------------------------------------------------------------------------


def portrait_files(world, portrait_id: str) -> dict[str, str]:
    teacher_id = _teacher_of(world, portrait_id)
    folder = Path(world.store.root) / "portraits" / teacher_id / portrait_id
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.iterdir()) if p.is_file()
    }


def row(world, portrait_id: str) -> dict:
    rows = world.rows("SELECT * FROM portraits WHERE portrait_id = ?", (portrait_id,))
    if not rows:
        raise AssertionError(f"F-48 helpers: no portrait {portrait_id}")
    return rows[0]


def all_portraits(world, teacher_id: str) -> list[dict]:
    """Every portraits row of the teacher, whatever its status, by number."""
    rows = world.rows("SELECT * FROM portraits WHERE teacher_id = ?", (teacher_id,))
    return sorted(rows, key=lambda r: int(r["portrait_id"].rsplit("-", 1)[1]))
