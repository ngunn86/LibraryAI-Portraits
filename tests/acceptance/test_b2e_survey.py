"""B2E regression tests, part 4: the survey's run times (Neon 2.9, survey part).

Shape (F-38's `run_survey(conn, sources, teachers, *, client, now) -> SurveyReport`, unchanged):
the `runs` row's `started` and `ended` are written with F-04's `utc_iso(now)` (fixed-width UTC
text, `...Z`), like every other stored time, whatever `now`'s own time zone.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def test_b2e_the_survey_writes_runs_started_and_ended_with_utc_iso():
    """Neon 2.9 (survey): a `now` five hours behind UTC is stored as UTC text."""
    from portraits.db.store import open_test_db, utc_iso
    from portraits.pipeline.survey import run_survey

    conn = open_test_db(None)
    now = datetime(2026, 12, 9, 23, 0, tzinfo=timezone(timedelta(hours=-5)))

    report = run_survey(conn, [], [], client=None, now=now)

    row = conn.execute("SELECT started, ended FROM runs WHERE run_id = ?",
                       (report.run_id,)).fetchone()
    assert utc_iso(now) == "2026-12-10T04:00:00.000000Z"
    assert row["started"] == utc_iso(now)
    assert row["ended"] == utc_iso(now)
