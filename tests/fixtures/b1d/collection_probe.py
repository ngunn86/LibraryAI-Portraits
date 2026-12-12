"""B1D probe for Neon 1.7 part 2, run only by `test_b1d_offline_guard.py` in a subprocess.

Its name doesn't start with `test_`, so the default run never collects it. It records which
secret and proxy variables are set at import time (collection) and inside its one test, and
writes both lists as JSON to the file `B1D_PROBE_OUT` names.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

NAMES = (
    "GITHUB_TOKEN", "LIBRARY_PORTRAITS_KEY", "OPENROUTER_API_KEY", "USER_AGENT_CONTACT",
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "FTP_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "no_proxy", "ftp_proxy",
)

AT_COLLECTION = sorted(n for n in NAMES if n in os.environ)


def test_b1d_probe_records_the_environment():
    in_test = sorted(n for n in NAMES if n in os.environ)
    Path(os.environ["B1D_PROBE_OUT"]).write_text(
        json.dumps({"collection": AT_COLLECTION, "test": in_test}), encoding="utf-8"
    )
