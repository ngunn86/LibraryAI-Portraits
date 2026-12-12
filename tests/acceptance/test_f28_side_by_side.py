"""F-28's checks, part 3: the side-by-side (AC-07, the machinery), offline: local against cloud
on the same inputs, its verdicts by AC-07's rule, its $10 budget and its table.

Shapes this file fixes (with `test_f28_trial.py`'s docstring, whose `TrialOptions`, cap and
resume rules, turns, TRI-09 rules and command apply here too, with `kind` `side_by_side`):

`portraits.pipeline.side_by_side`:
- `STEPS = ("precheck", "same_photo", "draft_check", "note_kind", "enhance")`;
  `SAMPLE_NOTES`: the fixed sample notes for note kind (a tuple of at least three strings).
- `run_side_by_side(ctx, opts) -> SideBySideResult`: `trial_run_id`, `stopped_by` (None, the
  cap's name `side_by_side`, or `time_budget`), `steps` (as in `result.json`).
  - With `models.cloud.enabled` off (or no OpenRouter key) there is nothing to compare: no
    request goes to the cloud, `result.json` says `compared` false with a `reason` naming
    `models.cloud.enabled`, and every step's `verdict` is `local` (F-60 is parked).
  - Otherwise it makes its two model clients itself with F-17's `make_model_client`, from
    `ctx` with every step's `models.steps.<step>.route` set to `local` for one and `cloud` for
    the other (so the four checks' own code, which reads the route from settings, runs
    unchanged); it doesn't use `ctx.models`. Every request carries the budget `side_by_side`.
  - The inputs come from `pick_trial_set(report, load_examples(), size=opts.count or 30)`,
    with each survey item's preview and original found and fetched as the trial does:
    - `precheck`: every item's preview (an example's original), to both;
    - `same_photo`: every curated pair's two previews, to both (F-43's `same_photo_check`);
    - `draft_check`: for every item the local pre-check passed, its local-chain draft (F-23's
      `make_draft`, `force_route="local_chain"`), the same draft to both;
    - `note_kind`: each of `SAMPLE_NOTES`, to both (F-57's `classify_note`);
    - `enhance`: for every item the local pre-check passed, the local chain's draft and the
      cloud edit's (`force_route="cloud_edit"`), each scored by the local draft check.
- `result.json` in `trial/<trial_run_id>/`: `kind` `side_by_side`, `trial_run_id`,
  `stopped_by`, `compared` (bool), `reason` (None or text), `steps`: `{step: ...}` for every
  step in `STEPS`:
  - a check step: `items` (one per input compared: `input` (an item's label, a pair's two
    labels joined by " + ", or the note), `local` and `cloud` (each backend's answer, as a
    JSON object), `agree` (bool: the same pre-check verdict, the same same-photo verdict, the
    same draft-check pass, the same note kind)), `compared` (int), `agreed` (int), `agreement`
    (`agreed / compared`, or None when nothing was compared), `verdict`;
  - `enhance`: `items` (`input`, `local` and `cloud`, each `{"score", "passed"}` from the draft
    check), `local_mean`, `cloud_mean` (mean scores), `cloud_only_passes` (items the cloud's
    draft passes and the local's fails), `verdict`.
  - AC-07's rule: a check stays `local` when `agreement` is at least 0.9 (27 of 30) or nothing
    was compared, else `cloud`; the enhance stays `local` unless `cloud_mean` is more than 10%
    above `local_mean` or `cloud_only_passes` is 3 or more.
- The migration `src/portraits/db/schema/0102_f28_side_by_side.sql` adds the table
  `side_by_side_items` with at least `trial_run_id`, `step`, `input`, `local_answer`,
  `cloud_answer` (JSON text) and `agree` (0/1; NULL for the enhance), one row per item in
  `result.json`'s steps. `trial_runs` gets the run, kind `side_by_side`.
"""

from __future__ import annotations

import importlib.util
import sys
from collections import Counter
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f28"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


h = _load("f28_helpers", FIXTURES / "f28_helpers.py")
W = h.W
CHECKS = ("precheck", "same_photo", "draft_check", "note_kind")
STEPS = (*CHECKS, "enhance")


def _teachers():
    return [
        h.teacher("gia-sbs", ("gi-1900", {"date": "1900"}), ("gi-1930", {"date": "1930"})),
        h.teacher("hal-sbs", W.PhotoSpec("ha-one", [
            W.CopySpec("ha-one"),
            W.CopySpec("ha-copy", source="commons", licence="public_domain", scale=0.75),
        ])),
        h.teacher("ivo-sbs", ("iv-plain", {})),  # left out by --count 4
    ]


SURVEY_KEYS = ("gi-1900", "gi-1930", "ha-one", "ha-copy")


def _report(world):
    return h.survey_report(world, {"items": [], "pairs": [
        h.pair(world, "gi-1900", "gi-1930", "different"),
        h.pair(world, "ha-one", "ha-copy", "same"),
    ]})


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    """One side-by-side, cloud on with room in its budget, through `portraits trial
    --side-by-side --count 4 --json`. The cloud's note kinds all differ from the local
    model's, and the cloud's draft check fails one draft the local one passes."""
    mp = pytest.MonkeyPatch()
    tmp = tmp_path_factory.mktemp("f28-sbs")
    try:
        world = h.trial_world(tmp, mp, _teachers(), cloud=True,
                              overrides={"budgets.side_by_side": 100.0})
        world.mserver.step_answers[("cloud", "note_kind")] = {"kind": "crop",
                                                              "summary": "cloud stand-in"}
        world.mserver.answers[("cloud", "draft_check", "gi-1900")] = W.draft_answer("likeness")
        h.add_survey_run(world.ctx.db, _report(world))
        before = h.counts(world.ctx.db)
        files_before = h.archive_files(world)
        code, answer = h.run_cli_captured(world.ctx, "--side-by-side", "--count", "4")
        yield {"world": world, "code": code, "answer": answer, "before": before,
               "files_before": files_before}
    finally:
        mp.undo()
        W.forget_fakes()


def _result(shared):
    return h.read_json(Path(shared["answer"]["result"]["result_json"]))


def test_f28_portraits_trial_side_by_side_answers_with_its_run(shared):
    assert shared["code"] == 0, shared["answer"]
    r = shared["answer"]["result"]
    assert r["kind"] == "side_by_side" and r["stopped_by"] is None
    result = _result(shared)
    assert result["kind"] == "side_by_side" and result["trial_run_id"] == r["trial_run_id"]
    assert result["compared"] is True and result["stopped_by"] is None
    assert set(result["steps"]) == set(STEPS)


def test_f28_the_side_by_side_gives_per_step_inputs_both_answers_agreement_and_verdict(shared):
    from portraits.pipeline.side_by_side import SAMPLE_NOTES

    world, result = shared["world"], _result(shared)
    steps = result["steps"]
    inputs = len(SURVEY_KEYS) + len(h.EXAMPLES)  # --count 4 leaves iv-plain out
    expected_counts = {"precheck": inputs, "same_photo": 2, "draft_check": inputs,
                       "note_kind": len(SAMPLE_NOTES)}
    assert len(SAMPLE_NOTES) >= 3
    for step in CHECKS:
        s = steps[step]
        assert len(s["items"]) == s["compared"] == expected_counts[step], step
        for item in s["items"]:
            assert item["input"] and isinstance(item["local"], dict)
            assert isinstance(item["cloud"], dict) and isinstance(item["agree"], bool)
        assert s["agreed"] == sum(i["agree"] for i in s["items"])
        assert s["agreement"] == pytest.approx(s["agreed"] / s["compared"])

    # AC-07's rule, step by step
    assert steps["precheck"]["agreement"] == 1.0 and steps["precheck"]["verdict"] == "local"
    assert steps["same_photo"]["agreement"] == 1.0 and steps["same_photo"]["verdict"] == "local"
    # one draft of seven judged differently: 6/7 is under 27/30
    assert steps["draft_check"]["agreed"] == inputs - 1
    assert steps["draft_check"]["verdict"] == "cloud"
    assert steps["note_kind"]["agreed"] == 0 and steps["note_kind"]["verdict"] == "cloud"
    # the enhance: each item's two drafts scored alike, so the local chain stays
    enhance = steps["enhance"]
    assert len(enhance["items"]) == inputs
    for item in enhance["items"]:
        assert {"score", "passed"} <= set(item["local"]) and {"score", "passed"} <= set(
            item["cloud"])
    assert enhance["cloud_only_passes"] == 0
    assert enhance["local_mean"] == pytest.approx(enhance["cloud_mean"])
    assert enhance["verdict"] == "local"

    # the same inputs went to both backends
    for step in ("precheck", "draft_check", "note_kind"):
        local = Counter(c["key"] for c in world.mserver.of("local", step))
        cloud = Counter(c["key"] for c in world.mserver.of("cloud", step))
        assert set(local) == set(cloud) and cloud, step
    assert set(c["key"] for c in world.mserver.of("cloud", "precheck")) == {
        *SURVEY_KEYS, *h.EXAMPLES}
    assert {c["key"] for c in world.mserver.of("cloud", "note_kind")} == set(SAMPLE_NOTES)
    pairs = {frozenset(c["keys"]) for c in world.mserver.of("cloud", "same_photo")}
    assert pairs == {frozenset(("gi-1900", "gi-1930")), frozenset(("ha-one", "ha-copy"))}
    # one cloud copy per original for the enhance
    copies = [c["key"] for c in world.mserver.of("cloud", "enhance")]
    assert sorted(copies) == sorted([*SURVEY_KEYS, *h.EXAMPLES])


def test_f28_the_side_by_side_keeps_its_items_and_leaves_everything_else_unchanged(shared):
    world, result = shared["world"], _result(shared)
    trial_run_id = result["trial_run_id"]
    cols = {r[1] for r in world.ctx.db.execute("PRAGMA table_info(side_by_side_items)")}
    assert {"trial_run_id", "step", "input", "local_answer", "cloud_answer", "agree"} <= cols
    rows = h.rows(world.ctx.db, "SELECT step, COUNT(*) AS n FROM side_by_side_items"
                  " WHERE trial_run_id = ? GROUP BY step", (trial_run_id,))
    assert {r["step"]: r["n"] for r in rows} == {
        step: len(s["items"]) for step, s in result["steps"].items()}
    assert h.rows(world.ctx.db, "SELECT kind FROM trial_runs WHERE trial_run_id = ?",
                  (trial_run_id,)) == [{"kind": "side_by_side"}]

    assert h.counts(world.ctx.db) == shared["before"]
    new = sorted(set(h.archive_files(world)) - set(shared["files_before"]))
    assert new and all(f.startswith(f"trial/{trial_run_id}/") for f in new), new
    assert not (world.store.root / "Outgoing").exists()
    assert h.budgets_used(world.ctx.db) == {"side_by_side"}
    assert h.spend(world.ctx.db, "side_by_side") == pytest.approx(
        sum(c["cost"] for c in world.mserver.of("cloud")))
    # it took its turn on the worker card
    assert {c["marker"] for c in world.mserver.calls} == {h.own_pid()}
    assert not (world.busy / "portraits").exists()


def test_f28_with_the_cloud_off_the_side_by_side_compares_nothing_and_every_step_stays_local(
    tmp_path, monkeypatch,
):
    from portraits.pipeline.side_by_side import run_side_by_side
    from portraits.pipeline.trial import TrialOptions

    world = h.trial_world(tmp_path, monkeypatch, [h.teacher("jo-sbs", ("jo-one", {}))])
    try:
        out = run_side_by_side(world.ctx, TrialOptions(side_by_side=True,
                                                       survey_report=h.survey_report(world)))
    finally:
        W.forget_fakes()
    assert world.mserver.of("cloud") == []
    res = h.read_json(h.trial_dir(world, out.trial_run_id) / "result.json")
    assert res["compared"] is False and "models.cloud.enabled" in res["reason"]
    assert set(res["steps"]) == set(STEPS)
    assert all(s["verdict"] == "local" for s in res["steps"].values())
    assert h.spend(world.ctx.db) == 0.0


def test_f28_the_side_by_side_stops_cleanly_at_its_10_dollars_and_resumes_from_its_cache(
    tmp_path, monkeypatch,
):
    from portraits.pipeline.side_by_side import run_side_by_side
    from portraits.pipeline.trial import TrialOptions

    price = {"image": 2.5, "check": 2.5}  # every cloud call $2.50: four fit in $10
    world = h.trial_world(tmp_path, monkeypatch, [h.teacher("kim-sbs", ("ki-one", {}))],
                          cloud=True, price=price)
    opts = TrialOptions(side_by_side=True, survey_report=h.survey_report(world))
    try:
        first = run_side_by_side(world.ctx, opts)
        assert first.stopped_by == "side_by_side"
        sent = [(c["step"], c["key"]) for c in world.mserver.of("cloud")]
        assert len(sent) == 4
        assert h.spend(world.ctx.db, "side_by_side") == pytest.approx(10.0)
        assert h.budgets_used(world.ctx.db) == {"side_by_side"}
        res = h.read_json(h.trial_dir(world, first.trial_run_id) / "result.json")
        assert res["stopped_by"] == "side_by_side"

        # again, at the cap: nothing answered is asked again, nothing new is sent
        second = run_side_by_side(world.ctx, opts)
        assert second.stopped_by == "side_by_side"
        assert [(c["step"], c["key"]) for c in world.mserver.of("cloud")] == sent

        # with room, it finishes without asking the cloud anything twice
        h.configure(world, tmp_path, monkeypatch, cloud=True, price=price,
                    overrides={"budgets.side_by_side": 200.0})
        third = run_side_by_side(world.ctx, opts)
        assert third.stopped_by is None
        after = [(c["step"], c["key"]) for c in world.mserver.of("cloud")]
        assert len(after) == len(set(after)) > len(sent)
        assert h.budgets_used(world.ctx.db) == {"side_by_side"}
    finally:
        W.forget_fakes()
