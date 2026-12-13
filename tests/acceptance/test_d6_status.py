"""Review batch D6, part 1: regression tests for Neon's Phase 5 audit, findings 5.3 and 5.14
(`control.status(ctx)`, RUN-14, IN-02, IN-04, SRC-06a, OUT-15).

Shapes (F-59's, as `test_f59_status.py` fixes them, with the accepted fixes of
`brain/reviews/phase-5-gemini-triage.md`):
- 5.3: `running` and `last_run` read `runs` rows of kind `run` **or `nightly`**
  (`nightly.py` opens its session with `kind="nightly"`); a survey still never counts. While
  F-25's run lock is held, `running` names the newest such row without `ended`; `last_run` is
  the newest such row with `ended`, and `waiting.row_problems` its report's `row_problems`.
- 5.14 (1): `waiting.teachers_to_identify` also lists a teacher on the list whose list ids were
  refused (`ids_from = 'refused'`), even with both years, since the run never searches them.
- 5.14 (2): `waiting.stuck_jobs` leaves out a failed job when a newer job (higher `job_id`) of
  the same `kind` for the same target (`params.teacher_id`, or `params.request_id` for a
  `request` job) is `done`. A failed job with only an older done job, or a newer job not done,
  is still listed.
- 5.14 (3): `waiting.packages_not_made` leaves out an entry after the cursor that was made: a
  `published` change whose portrait has a `packages` row of kind `package` made at or after the
  change's `at` (stored text compares in time order), and an `answered` change whose `item_id`
  has a `packages` row of kind `answer`. A portrait whose only package is older than its change
  stays listed.

Fixture databases are F-59's (`tests/fixtures/f59/f59_helpers.py`, read only) with rows added
by hand here, or an empty migrated database; the run lock is taken by the test itself with
`fcntl.flock` on `<work_dir>/run.lock`, as F-25's run takes it.
"""

from __future__ import annotations

import fcntl
import json
import sys
from pathlib import Path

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
h = D.f59()

NIGHTLY_PROBLEMS = [{"row": 12, "name": "Nightly Row", "reason": "unreadable_date"}]


def _status(ctx) -> dict:
    from portraits.control import status

    answer = status(ctx)
    assert h.errors("status.schema.json", answer) == []
    return answer


def _empty_world(tmp_path, monkeypatch):
    from portraits.db.store import open_test_db

    f = h.folders(tmp_path)
    f.db.parent.mkdir(parents=True, exist_ok=True)
    open_test_db(f.db).close()
    return f


def _ctx(tmp_path, monkeypatch, f):
    conn = h.open_reader(f)
    return conn, h.status_ctx(tmp_path, monkeypatch, f, conn, cloud=False)


# --- 5.3: nightly runs ------------------------------------------------------------------------


def test_d6_a_finished_nightly_run_is_the_last_run_with_its_row_problems(tmp_path, monkeypatch):
    """Neon 5.3: after `portraits run --nightly` (runs.kind = 'nightly') finishes, status shows
    it as `last_run` and its sync's row problems in `waiting.row_problems`."""
    f = h.folders(tmp_path)
    h.make_fixture_db(f)  # its last finished `run` is run 2, with ROW_PROBLEMS_NEW
    w = D.writer(f.db)
    report = h._report(5, h.at("2026-12-12T02:30"), h.at("2026-12-12T03:30"), None,
                       teachers_done=["ada-identified"], packages=["ada-identified-2-v1"],
                       row_problems=NIGHTLY_PROBLEMS)
    D.insert(w, "runs", run_id=5, kind="nightly", started_by="nightly",
             started=report["started"], ended=report["ended"], counts="{}", errors="[]",
             stopped_by=None, report=json.dumps(report))
    w.commit()
    w.close()

    conn, ctx = _ctx(tmp_path, monkeypatch, f)
    try:
        s = _status(ctx)
    finally:
        conn.close()

    last = s["last_run"]
    assert last is not None and last["run_id"] == 5, "the finished nightly isn't the last run"
    assert last["ended"] == h.at("2026-12-12T03:30")
    assert last["summary"]["teachers_done"] == 1 and last["summary"]["packages"] == 1
    assert s["waiting"]["row_problems"] == NIGHTLY_PROBLEMS


def test_d6_a_nightly_run_going_is_named_in_running(tmp_path, monkeypatch):
    """Neon 5.3: while a nightly run holds the run lock, `running` names its run id and since
    when (not None, and not an older `run` row a killed process left open)."""
    from portraits.pipeline.run import LOCK_FILE

    f = h.folders(tmp_path)
    h.make_fixture_db(f)  # run 3 (kind run) was left without an end by a killed process
    w = D.writer(f.db)
    D.insert(w, "runs", run_id=6, kind="nightly", started_by="nightly",
             started=h.at("2026-12-12T03:45"), ended=None, counts=None, errors=None,
             stopped_by=None, report=None)
    w.commit()
    w.close()

    conn, ctx = _ctx(tmp_path, monkeypatch, f)
    lock = open(f.work / LOCK_FILE, "a+")  # noqa: SIM115 - held for the test's length
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        s = _status(ctx)
    finally:
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        lock.close()
        conn.close()

    running = s["running"]
    assert running is not None, "a run holding the lock is going"
    assert running["run_id"] == 6, "the nightly going isn't named"
    assert running["since"] == h.at("2026-12-12T03:45")


def test_d6_a_survey_is_still_never_the_last_run(tmp_path, monkeypatch):
    """Neon 5.3 (guard): reading nightly runs too doesn't let a survey count as a run."""
    f = h.folders(tmp_path)
    h.make_fixture_db(f)  # run 4 is a survey, newer than run 2
    w = D.writer(f.db)
    report = h._report(5, h.at("2026-12-12T01:55"), h.at("2026-12-12T01:58"), None,
                       row_problems=NIGHTLY_PROBLEMS)
    D.insert(w, "runs", run_id=5, kind="nightly", started_by="nightly",
             started=report["started"], ended=report["ended"], counts="{}", errors="[]",
             stopped_by=None, report=json.dumps(report))
    w.commit()
    w.close()

    conn, ctx = _ctx(tmp_path, monkeypatch, f)
    try:
        s = _status(ctx)
    finally:
        conn.close()
    assert s["last_run"]["run_id"] == 5, "the nightly ended after run 2; the survey never counts"


# --- 5.14 (1): refused-id teachers ------------------------------------------------------------


def test_d6_a_teacher_whose_list_ids_were_refused_is_to_identify_even_with_both_years(
    tmp_path, monkeypatch
):
    """Neon 5.14 (1): a teacher with both years and a refused list Q-id (`ids_from =
    'refused'`, no Wikidata id, no suggestion) is never searched, so status lists them in
    `teachers_to_identify`; a teacher with both years and no refusal still isn't listed."""
    f = h.folders(tmp_path)
    h.make_fixture_db(f)
    w = D.writer(f.db)
    D.insert(w, "teachers", teacher_id="fay-refused", name="Fay Refused", aliases="[]",
             born=1860, died=1930, wikidata_qid=None, lcnaf_id=None, ids_from="refused",
             dates_from="list", key_works="[]", suggestion=None,
             list_row=json.dumps({"row": 8, "commit": "5" * 40}), on_list=1,
             first_seen=h.at("2026-12-01T01:00"), last_seen=h.at("2026-12-12T01:05"))
    w.commit()
    w.close()

    conn, ctx = _ctx(tmp_path, monkeypatch, f)
    try:
        s = _status(ctx)
    finally:
        conn.close()

    who = {t["teacher_id"]: t for t in s["waiting"]["teachers_to_identify"]}
    assert "fay-refused" in who, "the refused-id teacher with dates is hidden"
    assert who["fay-refused"]["name"] == "Fay Refused"
    assert who["fay-refused"]["suggestion"] is None
    assert "dot-years" not in who, "a teacher with both years and no refusal is searched"
    assert h.TO_IDENTIFY <= set(who)


# --- 5.14 (2): resolved failures --------------------------------------------------------------


def test_d6_a_failed_job_resolved_by_a_newer_done_job_is_not_stuck(tmp_path, monkeypatch):
    """Neon 5.14 (2): a teacher (or request) job that failed, then succeeded in a newer job of
    the same kind for the same target, isn't listed in `stuck_jobs`; unresolved failures are."""
    f = _empty_world(tmp_path, monkeypatch)
    w = D.writer(f.db)

    def job(kind, target, status, created):
        key = "request_id" if kind == "request" else "teacher_id"
        return D.insert(w, "jobs", kind=kind, params=json.dumps({key: target}), priority=0,
                        status=status, worker="w1", heartbeat_at=h.at(created),
                        error="ModelUnavailable: the local server is down"
                        if status == "failed" else None, created=h.at(created))

    a_failed = job("teacher", "ann", "failed", "2026-12-10T01:00")
    job("teacher", "ann", "done", "2026-12-11T01:00")             # resolves ann's failure
    job("teacher", "ben", "done", "2026-12-09T01:00")             # older than ben's failure
    b_failed = job("teacher", "ben", "failed", "2026-12-10T01:00")
    c_failed = job("teacher", "cat", "failed", "2026-12-10T01:00")  # never retried
    d_failed = job("teacher", "dan", "failed", "2026-12-10T01:00")
    job("teacher", "dan", "queued", "2026-12-11T01:00")           # retried, not done yet
    r_failed = job("request", "lib-d6-000001", "failed", "2026-12-10T01:00")
    job("request", "lib-d6-000001", "done", "2026-12-11T01:00")   # resolves the request's
    w.commit()
    w.close()

    conn, ctx = _ctx(tmp_path, monkeypatch, f)
    try:
        s = _status(ctx)
    finally:
        conn.close()

    stuck = {j["job_id"] for j in s["waiting"]["stuck_jobs"]}
    assert a_failed not in stuck, "a failure resolved by a newer done job is still stuck"
    assert r_failed not in stuck, "a request job's resolved failure is still stuck"
    assert stuck == {b_failed, c_failed, d_failed}


# --- 5.14 (3): packages already made after a held cursor --------------------------------------


def test_d6_packages_not_made_leaves_out_what_was_made_after_a_held_cursor(
    tmp_path, monkeypatch
):
    """Neon 5.14 (3): with the deliver cursor held before a refused package, later entries whose
    package or answer was made aren't listed; the refused one, an unanswered item and a portrait
    whose only package predates its change are."""
    f = _empty_world(tmp_path, monkeypatch)
    w = D.writer(f.db)

    def change(kind, at, portrait_id=None, item_id=None):
        return D.insert(w, "changes", kind=kind, teacher_id="ann", portrait_id=portrait_id,
                        item_id=item_id, at=h.at(at))

    def package(name, kind, made, portrait_id=None, item_id=None, version=None):
        D.insert(w, "packages", package=name, kind=kind, teacher_id="ann",
                 portrait_id=portrait_id, item_id=item_id, version=version, made=h.at(made))

    c1 = change("published", "2026-12-12T01:00", portrait_id="ann-1")
    package("ann-1-v1", "package", "2026-12-12T01:05", portrait_id="ann-1", version=1)
    c2 = change("published", "2026-12-12T01:10", portrait_id="ann-2")   # refused: no package
    c3 = change("published", "2026-12-12T01:20", portrait_id="ann-3")
    package("ann-3-v1", "package", "2026-12-12T01:25", portrait_id="ann-3", version=1)
    c4 = change("answered", "2026-12-12T01:30", item_id="lib-d6-000004")
    package("lib-d6-000004", "answer", "2026-12-12T01:35", item_id="lib-d6-000004")
    c5 = change("published", "2026-12-12T01:40", portrait_id="ann-4")   # changed after v1
    package("ann-4-v1", "package", "2026-12-12T00:30", portrait_id="ann-4", version=1)
    c6 = change("answered", "2026-12-12T01:50", item_id="lib-d6-000006")  # not answered yet
    w.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('deliver_cursor', ?)",
              (str(c1),))
    w.commit()
    w.close()

    conn, ctx = _ctx(tmp_path, monkeypatch, f)
    try:
        s = _status(ctx)
    finally:
        conn.close()

    listed = [p["change_id"] for p in s["waiting"]["packages_not_made"]]
    assert c3 not in listed, "a portrait whose package was made is listed as not made"
    assert c4 not in listed, "an item whose answer was made is listed as not made"
    assert listed == [c2, c5, c6]


def test_d6_status_still_answers_the_empty_state(tmp_path, monkeypatch):
    """Neon 5.14 (guard): the new filters leave an empty database's waiting lists empty."""
    f = _empty_world(tmp_path, monkeypatch)
    conn, ctx = _ctx(tmp_path, monkeypatch, f)
    try:
        s = _status(ctx)
    finally:
        conn.close()
    for key in ("teachers_to_identify", "stuck_jobs", "packages_not_made"):
        assert s["waiting"][key] == []
