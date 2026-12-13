"""Review batch D6, part 4: regression test for Neon's Phase 5 audit, finding 5.20
(`src/portraits/cli/schemas/app-calls.json`, RUN-14).

Shape (F-59's, as `test_f59_app_calls.py` fixes it, with the accepted fix of
`brain/reviews/phase-5-gemini-triage.md`): the `run` entry (`argv` `["run", "--json"]`) keeps
its form; its `describe` no longer says it makes packages, and says packages come from
`deliver` (the nightly does both). The `deliver` entry still describes making the packages.
"""

from __future__ import annotations

import json
from pathlib import Path


def _calls() -> dict[str, dict]:
    import portraits.cli

    path = Path(portraits.cli.__file__).resolve().parent / "schemas" / "app-calls.json"
    return {c["name"]: c for c in json.loads(path.read_text(encoding="utf-8"))["calls"]}


def test_d6_the_run_call_says_packages_come_from_deliver():
    """Neon 5.20: `run`'s description doesn't claim it makes packages ("the queue, then
    packages"); it points to `deliver` for them."""
    calls = _calls()
    run = calls["run"]
    assert run["argv"] == ["run", "--json"]
    text = run["describe"].lower()
    assert "then packages" not in text, "run still says it makes packages"
    assert "deliver" in text, "run's description doesn't say packages come from deliver"
    assert "package" in calls["deliver"]["describe"].lower()
