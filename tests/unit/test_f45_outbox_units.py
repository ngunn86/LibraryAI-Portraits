"""F-45 builder's unit tests: SRC-04's link forms, the poll without a key, and requests queued
again after a model stop."""

from __future__ import annotations

import json

import pytest

from portraits.context import FakeClock, make_test_ctx
from portraits.delivery.outbox import parse_link, poll_outbox
from portraits.pipeline.requests import requeue_waiting_requests


@pytest.mark.parametrize(("link", "expected"), [
    ("https://commons.wikimedia.org/wiki/File:A_b.jpg", ("commons", "File:A b.jpg")),
    ("http://commons.wikimedia.org/wiki/file:A_b.jpg?uselang=en", ("commons", "File:A b.jpg")),
    ("https://upload.wikimedia.org/wikipedia/commons/a/ab/A%20b.jpg", ("commons", "File:A b.jpg")),
    ("https://loc.gov/resource/cph.3c12345/?sp=1", ("loc", "cph.3c12345")),
    ("https://www.loc.gov/pictures/item/2004672143", ("loc", "2004672143")),
    ("https://wellcomecollection.org/works/a2b3c4d5#x", ("wellcome", "a2b3c4d5")),
    ("https://commons.wikimedia.org/wiki/File:", None),
    ("https://upload.wikimedia.org/wikipedia/en/a/ab/A.jpg", None),
    ("https://www.loc.gov/pictures/collection/x/", None),
    ("https://www.loc.gov/item/", None),
    ("https://api.wellcomecollection.org/catalogue/v2/images/a2b3c4d5", None),
    ("ftp://www.loc.gov/item/2004672143/", None),
    ("not a link", None),
])
def test_f45_unit_link_forms(link, expected):
    assert parse_link(link) == expected


def test_f45_unit_the_poll_without_a_key_asks_nothing():
    ctx = make_test_ctx()  # its http port refuses every call
    report = poll_outbox(ctx)
    assert report.error == "no_key"
    assert report.applied == 0 and report.cursor is None


def test_f45_unit_a_queued_request_without_a_job_is_queued_again_once():
    ctx = make_test_ctx(clock=FakeClock())
    db = ctx.db
    for rid, status in (("lib-u-1", "queued"), ("lib-u-2", "done"), ("lib-u-3", "queued")):
        db.execute("INSERT INTO requests (request_id, kind, status) VALUES (?, 'try_again', ?)",
                   (rid, status))
    db.execute("INSERT INTO jobs (kind, params, status) VALUES ('request', ?, 'queued')",
               (json.dumps({"request_id": "lib-u-3"}),))
    db.execute("INSERT INTO jobs (kind, params, status) VALUES ('request', ?, 'failed')",
               (json.dumps({"request_id": "lib-u-1"}),))
    db.commit()

    assert requeue_waiting_requests(ctx) == ["lib-u-1"]
    assert requeue_waiting_requests(ctx) == []
    jobs = db.execute("SELECT params, priority FROM jobs WHERE status = 'queued'"
                      " ORDER BY job_id").fetchall()
    assert [json.loads(p)["request_id"] for p, _ in jobs] == ["lib-u-3", "lib-u-1"]
    assert jobs[1][1] > 0
