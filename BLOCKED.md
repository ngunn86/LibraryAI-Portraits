# BLOCKED (F-22): ruling 3, the nightly's rights-log step, against F-25's locked test

Ruling 2026-12-12 (F-22's Owns widens to `pipeline/nightly.py`): after the backup, the nightly
writes `System/rights-log.csv` through `export_rights_csv` (SRC-12), files 0640.

F-25's locked test `tests/acceptance/test_f25_nightly.py::test_f25_the_nightly_copy_keeps_the_last_14`
puts `System/rights-log.csv` = `"kept\n"` before `--nightly` and asserts afterwards (line 122):

    assert (system / "rights-log.csv").read_text(encoding="utf-8") == "kept\n"

So the step SRC-12 asks for (rewrite the CSV after each run) makes that locked assertion fail
(tried: 1 failed, everything else passed). The test's point was that the backup's pruning leaves
other System files alone; with the rights-log step, the file is rewritten by design.

Not committed, so the branch stays green. Everything else of F-22 (doctor, status, the frame's
`CommandError.result`) is committed and passes.

The held-back change (ready to apply once F-25's test author changes line 122, for example to
expect the CSV's header, `candidate_id,teacher_id,...`):

```diff
--- a/src/portraits/pipeline/nightly.py
+++ b/src/portraits/pipeline/nightly.py
@@ -25,6 +25,7 @@ from portraits.pipeline.run import (
     teachers_due,
 )
 from portraits.pipeline.turns import NoTurn, worker_card_turn
+from portraits.sources.rights_log import export_rights_csv
 from portraits.teachers.enrich import export_suggestions_csv
 from portraits.teachers.github import fetch_authors_csv
 from portraits.teachers.sync import sync_teachers
@@ -126,6 +127,14 @@ def backup_step(session: RunSession) -> dict:
     return {"copy": dest.name, "removed": removed}
 
 
+def rights_log_step(session: RunSession) -> dict:
+    """Write the whole rights log to `System/rights-log.csv` (SRC-12), through the store, whose
+    files are 0640."""
+    text = export_rights_csv(session.ctx.db)
+    session.ctx.store.put(system_path("rights-log.csv"), text.encode("utf-8"))
+    return {"rows": text.count("\n") - 1}
+
+
 STEPS: list[tuple[str, Callable[[RunSession], dict | None]]] = [
     ("sync", sync_step),
     ("poll", poll_step),
@@ -133,6 +142,7 @@ STEPS: list[tuple[str, Callable[[RunSession], dict | None]]] = [
     ("run", run_step),
     ("deliver", deliver_step),
     ("backup", backup_step),
+    ("rights_log", rights_log_step),
 ]
 
 
```

With it, a unit test (`tests/unit/test_f22_edges.py`) checks the step follows `backup`, writes the
CSV's header and rows, mode 0640, and rewrites it the next night.
