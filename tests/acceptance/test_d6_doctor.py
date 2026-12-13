"""Review batch D6, part 2: regression tests for Neon's Phase 5 audit, finding 5.15 (`doctor`,
RUN-12, PIP-09, OUT-16).

Shapes (F-22's, as `test_f22_doctor.py` fixes them, with the accepted fix of
`brain/reviews/phase-5-gemini-triage.md`):
- 5.15 (1): while `restore.edit_fallback.enabled` is on, the `local_model_server` check also
  requires `models.steps.draft_check.alternate` among the server's `data[].id` (one GET of
  `<models.local.endpoint>/models`, as before); a missing alternate fails the check, its detail
  naming the alternate's id. With the fallback off, the alternate isn't required.
- 5.15 (2): `network.library` answered HTTP 410 (`cursor_too_old`) for `after=<stored cursor>`
  asks once more without `after` (`<library.api_base>/api/v2/portraits/outbox?limit=1`, same
  key), and passes on a 2xx. A read only: the stored `outbox_cursor` stays, nothing is stored or
  applied. A second 410 (or any non-2xx) fails the check; never more than those two GETs.

F-22's install (`tests/fixtures/f22/f22_helpers.py`, read only) with its local model server
replaced by D6's stand-in (`tests/fixtures/d6/d6_helpers.py`'s `ModelList`), which lists the ids
each test names.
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
H = D.f22()

pytestmark = pytest.mark.loopback

RETRY_URL = f"{H.LIBRARY_API}/api/v2/portraits/outbox?limit=1"
TOO_OLD = (410, {"error": {"kind": "cursor_too_old", "message": "that cursor is too old"}})
EMPTY_PAGE = (200, {"contract": "nexus portraits outbox 1", "items": [], "next_cursor": "",
                    "more": False})


def doctor(ctx, network=False):
    from portraits.doctor import run_doctor

    return run_doctor(ctx, network=network)


def _install(tmp_path, monkeypatch, ids, **kw):
    server = D.ModelList(ids)
    overrides = dict(kw.pop("overrides", {}) or {})
    overrides["models.local.endpoint"] = server.endpoint
    inst = H.make_install(tmp_path, monkeypatch, overrides=overrides, **kw)
    return inst, server


# --- 5.15 (1): the alternate draft-check model ------------------------------------------------


def test_d6_with_the_edit_fallback_on_doctor_requires_the_alternate_draft_check_model(
    tmp_path, monkeypatch
):
    """Neon 5.15 (1): the local server serving only `models.local.model` fails
    `local_model_server` while the edit fallback is on, naming the alternate; serving both
    passes."""
    inst, server = _install(tmp_path, monkeypatch, [D.LOCAL_MODEL], edit_fallback=True)
    try:
        assert inst.settings.value("models.steps.draft_check.alternate") == D.ALTERNATE
        report = doctor(inst.ctx)
        assert report.status == "failed", "a missing alternate draft-check model goes unseen"
        assert report.failed == ["local_model_server"], H.failed_text(report)
        assert D.ALTERNATE in H.check(report, "local_model_server").detail

        server.set_ids([D.LOCAL_MODEL, D.ALTERNATE])
        again = doctor(inst.ctx)
        assert again.status == "ok", H.failed_text(again)
        assert all(m == "GET" for m, _ in server.seen)
    finally:
        inst.close()
        server.close()


def test_d6_with_the_edit_fallback_off_the_alternate_is_not_required(tmp_path, monkeypatch):
    """Neon 5.15 (1, guard): with the edit fallback off, serving `models.local.model` alone
    passes, and a server missing `models.local.model` still fails, naming it."""
    inst, server = _install(tmp_path, monkeypatch, [D.LOCAL_MODEL], edit_fallback=False)
    try:
        report = doctor(inst.ctx)
        assert report.status == "ok", H.failed_text(report)

        server.set_ids([D.ALTERNATE])
        bad = doctor(inst.ctx)
        assert bad.failed == ["local_model_server"], H.failed_text(bad)
        assert D.LOCAL_MODEL in H.check(bad, "local_model_server").detail
    finally:
        inst.close()
        server.close()


# --- 5.15 (2): a stale outbox cursor ----------------------------------------------------------


def _library_requests(inst) -> list[dict]:
    return [r for r in inst.transport.outside() if r["host"] == H.LIBRARY_HOST]


def test_d6_a_410_for_the_stored_cursor_asks_once_without_after_and_passes(
    tmp_path, monkeypatch
):
    """Neon 5.15 (2): HTTP 410 (`cursor_too_old`) for the stored cursor isn't a failure: doctor
    asks once without `after`, read only, and `network.library` passes; the cursor stays."""
    from portraits.net.client import normalise_url

    inst, server = _install(
        tmp_path, monkeypatch, [D.LOCAL_MODEL, D.ALTERNATE],
        transport_overrides={H.NETWORK_URLS["network.library"]: TOO_OLD, RETRY_URL: EMPTY_PAGE})
    try:
        dump = H.db_dump(inst.db_path)
        report = doctor(inst.ctx, network=True)
        assert H.check(report, "network.library").ok, H.failed_text(report)
        assert report.status == "ok", H.failed_text(report)

        asked = _library_requests(inst)
        assert [normalise_url(r["url"]) for r in asked] == [
            normalise_url(H.NETWORK_URLS["network.library"]), normalise_url(RETRY_URL)]
        key = H.fake_secrets()["LIBRARY_PORTRAITS_KEY"]
        assert all(r["method"] == "GET" for r in asked)
        assert all(r["headers"].get("authorization") == f"Bearer {key}" for r in asked)
        assert H.cursor_of(inst.db_path) == H.CURSOR, "the stored cursor changed"
        assert H.db_dump(inst.db_path) == dump, "doctor wrote to the database"
    finally:
        inst.close()
        server.close()


def test_d6_a_410_again_without_after_fails_after_asking_only_once_more(tmp_path, monkeypatch):
    """Neon 5.15 (2, guard): the retry without `after` is made once; if it fails too, the check
    fails, naming the status, and nothing changes."""
    inst, server = _install(
        tmp_path, monkeypatch, [D.LOCAL_MODEL, D.ALTERNATE],
        transport_overrides={H.NETWORK_URLS["network.library"]: TOO_OLD, RETRY_URL: TOO_OLD})
    try:
        report = doctor(inst.ctx, network=True)
        assert report.failed == ["network.library"], H.failed_text(report)
        assert "410" in H.check(report, "network.library").detail
        assert len(_library_requests(inst)) == 2, "asked more than once without after"
        assert H.cursor_of(inst.db_path) == H.CURSOR
    finally:
        inst.close()
        server.close()
