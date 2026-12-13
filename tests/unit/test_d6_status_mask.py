"""D6's own unit test: an unresolved failed job whose error quotes a key is listed in
`waiting.stuck_jobs` with the key masked (IN-11). F-59's secret test lost this coverage when its
quoting job became resolved by a newer done job (Neon 5.14, ruling 2026-12-12)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f59" / "f59_helpers.py"


def _f59():
    if "f59_helpers" in sys.modules:
        return sys.modules["f59_helpers"]
    spec = importlib.util.spec_from_file_location("f59_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["f59_helpers"] = module
    spec.loader.exec_module(module)
    return module


h = _f59()


def test_d6_an_unresolved_failed_job_quoting_a_key_is_listed_with_the_key_masked(
    tmp_path, monkeypatch
):
    import sqlite3

    from portraits.control import MASK, status
    from portraits.db.store import open_test_db

    f = h.folders(tmp_path)
    f.db.parent.mkdir(parents=True, exist_ok=True)
    open_test_db(f.db).close()
    secrets = h.fake_secrets()
    key = secrets["LIBRARY_PORTRAITS_KEY"]
    w = sqlite3.connect(str(f.db))
    cur = w.execute(
        "INSERT INTO jobs (kind, params, status, worker, heartbeat_at, error, created)"
        " VALUES ('teacher', ?, 'failed', 'w1', ?, ?, ?)",
        (json.dumps({"teacher_id": "ann"}), h.at("2026-12-10T01:00"),
         f"HTTPError: 401 for Bearer {key}", h.at("2026-12-10T01:00")))
    failed = cur.lastrowid
    w.commit()
    w.close()

    conn = h.open_reader(f)
    try:
        s = status(h.status_ctx(tmp_path, monkeypatch, f, conn))
    finally:
        conn.close()

    stuck = {j["job_id"]: j for j in s["waiting"]["stuck_jobs"]}
    assert failed in stuck, "an unresolved failure is listed"
    assert stuck[failed]["error"] == f"HTTPError: 401 for Bearer {MASK}"
    text = json.dumps(s)
    for name, value in secrets.items():
        assert value not in text, f"the status answer holds {name}'s value"
