"""F-28's checks, part 2: the recipe trial (TRI-01, TRI-03..TRI-05, TRI-07, TRI-09), its board,
its budgets and `portraits trial`, offline on F-23's stub world.

Shapes this file fixes (the card names the modules, functions and the command; the rest is the
test author's plainest choice; part 1, `test_f28_trial_set.py`, fixes the trial set and
`choose_winner`, part 3, `test_f28_side_by_side.py`, the side-by-side):

`portraits.pipeline.trial`:
- `TrialOptions` (dataclass, keywords, all optional): `examples: bool = False` (`--examples`:
  only the owner's three, under the `trial_examples` budget), `side_by_side: bool = False`
  (`--side-by-side`; read by the command, which then calls `run_side_by_side`), `count: int |
  None = None` (`--count`: the `size` given to `pick_trial_set`; None: its default, 20 for the
  trial and 30 for the side-by-side), `survey_report: Mapping | None = None` (None: the `report`
  of the latest `runs` row of kind `survey`, curation included when it has one).
- `run_trial(ctx, opts) -> TrialResult`: `trial_run_id` (str), `stopped_by` (None when it
  finished; else the cap's name, `trial` or `trial_examples`, or `time_budget`), `winner`
  (`Winner` or None).
  - It holds F-25's `worker_card_turn(ctx)` for all its work (the `busy.d/portraits` marker
    with this process's id); with no turn it raises what `worker_card_turn` raises ("no turn
    tonight") having written and spent nothing.
  - The set: `pick_trial_set(report, load_examples(), size=...)` (examples only with
    `examples`). Each survey item's file is found again by asking its registered source
    (F-09's `load_sources()`) `find(ctx.http, teacher)`, the teacher read from `teachers` as
    F-38's `survey_teachers` reads it, and taking the found file with the item's `source_id`;
    its preview (`preview_url`) is pre-checked with F-18's `precheck` (the item's `width` and
    `height` from the source) and its full original (`file_url`) fetched through `ctx.http`
    with `cache=False`. An example's original file is both. No `candidates` row is written.
  - An item failing its pre-check is not drafted. Each other item is drafted once per
    contender through F-23's `make_draft(ctx, original, DraftOptions(force_route=route,
    blend=b))` for `b` True and False: the routes are F-19's `local_chain` and
    `edit_fallback`, and `cloud_edit` only while `models.cloud.enabled` is on. The no-blend
    draft reuses the blended one's copy (F-19's step cache), so it costs nothing more.
  - Every model request it sends carries the budget `trial` (`trial_examples` with
    `examples`), never `regular`; F-19's and F-21's code is unchanged for it (a client wrapping
    `ctx.models` that sets each request's `budget` is the plain way). Requests carry no run id.
  - `CapReached` or `TimeBudgetReached` stops it cleanly: what's done is kept, `result.json`
    and `board.json` are still written, with `stopped_by` set and no winner. A later trial
    (a new `trial_run_id`) resumes from the cache: no copy or model call already answered is
    asked again.
  - It writes only `trial_runs` (one row: `trial_run_id`, `kind` `trial` or `examples`),
    `trial_items` (at least one row per draft), the step cache and the ledgers (`spend`,
    `worker_time`), and files only under `trial/<trial_run_id>/` in `ctx.store` (F-37's
    `trial_path`). Never `portraits`, `candidates`, `photographs`, `changes`, `packages`, `runs`
    or any other table, and nothing under `portraits/` or `Outgoing/` (TRI-09, D-13).
- `result.json` (UTF-8 JSON, in `trial/<trial_run_id>/`, the shape F-50 reads):
  `kind` (`trial`|`examples`), `trial_run_id`, `recipe_version`, `stopped_by`,
  `contenders` (one per route and blend: `route`, `blend` (a float: the recipe's
  `enhance_blend` when blended, 0.0 when not), `total_score`, `cost_usd`, `worker_seconds`),
  `winner` (`choose_winner(contenders)` as a dict with the same five keys, or None), `items`
  (one per trial item: `label`, `case`, `teacher_id`, `is_example`, `expected`, `source_id`,
  `precheck` (`pass`, `fail`, or None when it wasn't asked), `outcome` (text), `drafts`: one per
  draft made or tried: `route`, `blend`, `passed`, `score` (the draft check's five criteria
  summed; 0 when no check was made), `cost_usd`, `worker_seconds`, `image` (the board image's
  file name in the same folder, or None)), `engraving` (`items`: the engraving items' labels;
  `verdict`: `keep` when every drafted engraving item has a passing draft, `drop` when one has
  none, None when no engraving was drafted), `pip20` (`current`: the `same_min_inliers` and
  `diff_max_inliers` in use; `measured`: the same two from the curated pairs, each None
  without a pair to measure it; `pairs`: `a` and `b` (labels), `expected`, `verdict` (F-42's
  `same`|`different`|`unclear`), `inliers` (int, or None when the fingerprint decided)),
  `spend_usd` (the trial's cloud dollars, as booked in `spend`) and `worker_seconds`.
- `portraits.pipeline.board.write_board(ctx, trial_run_id) -> Path` writes `board.json`
  beside `result.json` (`run_trial` calls it at its end): `trial_run_id`, `kind`, `page_rgb`
  (`check_page_rgb`), `winner` (`{route, blend}` or None), `contenders` (as in `result.json`,
  each with `winner`: bool), `rows` (one per item, in the result's order: `label`, `case`,
  `teacher_id`, `is_example`, `expected`, `target` (an example's hand-made portrait as a board
  image, else None), `cells`: one per route: `route`, `blended` and `no_blend`, each `blend`,
  `image` (file name or None), `score`, `passed`). Every image named is a PNG in the same folder,
  the draft's (white-1000) or target's picture laid on the dark page colour, with no
  transparency.

`portraits.cli.commands.trial` defines `COMMAND` named `trial`: `portraits trial
[--side-by-side] [--examples] [--count N] [--json]`, run here as `main(["trial", ...,
"--json"], ctx_factory=lambda: ctx)`. Success: exit 0 and `{"ok": true, "command": "trial",
"result": {"trial_run_id", "kind" (`trial`|`examples`|`side_by_side`), "stopped_by",
"result_json", "board_json"}}` (absolute paths as strings; `board_json` None when no board was
written). No turn on the worker card: exit 75 (F-01's busy code), `ok` false, the message saying
"no turn tonight".

The world: F-23's (`tests/fixtures/f23/world.py`, read-only) with F-17's real client answered by
`tests/fixtures/f28/f28_helpers.py`'s model servers; see that file.
"""

from __future__ import annotations

import importlib.util
import io
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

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
LOCAL_ROUTES = ("local_chain", "edit_fallback")
DRAFT_PASS_SCORE = sum(W.DRAFT_PASS[c]["score"] for c in
                       ("outline", "cutout", "texture", "likeness", "crop"))


def _world_teachers():
    return [
        h.teacher("boris-trial", ("bo-group", {"precheck": {
            "one_person": False, "verdict": "fail", "reasons": ["two people"]}})),
        h.teacher("clara-trial", ("cl-engraving", {"precheck": {"medium": "engraving"}})),
        # a face about 80 px wide in its original: under min_face_px (90)
        h.teacher("dora-trial", ("do-tiny", {"size": (290, 390)})),
        h.teacher("emil-trial", W.PhotoSpec("em-one", [
            W.CopySpec("em-one"),
            W.CopySpec("em-copy", source="commons", licence="public_domain", scale=0.7),
        ])),
        h.teacher("fay-trial", ("fa-1900", {"date": "1900"}), ("fa-1930", {"date": "1930"})),
    ]


def _curation(world):
    return {
        "items": [
            h.mark(world, "bo-group", "group", "refused at pre-check"),
            h.mark(world, "cl-engraving", "engraving", "drafted: for the engraving verdict"),
            h.mark(world, "do-tiny", "tiny", "refused at pre-check"),
        ],
        "pairs": [
            h.pair(world, "em-one", "em-copy", "same"),
            h.pair(world, "fa-1900", "fa-1930", "different"),
        ],
    }


DRAFTED = ("cl-engraving", "em-one", "em-copy", "fa-1900", "fa-1930",
           *h.EXAMPLES)
REFUSED = ("bo-group", "do-tiny")


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    """One full trial, cloud off, through `portraits trial --json`, on the curated report kept
    as the latest survey run."""
    mp = pytest.MonkeyPatch()
    tmp = tmp_path_factory.mktemp("f28-trial")
    try:
        world = h.trial_world(tmp, mp, _world_teachers())
        h.add_survey_run(world.ctx.db, h.survey_report(world, _curation(world)))
        before = h.counts(world.ctx.db)
        files_before = h.archive_files(world)
        code, answer = h.run_cli_captured(world.ctx)
        yield {"world": world, "code": code, "answer": answer, "before": before,
               "files_before": files_before, "tmp": tmp}
    finally:
        mp.undo()
        W.forget_fakes()


def _result(shared):
    a = shared["answer"]["result"]
    return h.read_json(Path(a["result_json"]))


def _board(shared):
    return h.read_json(Path(shared["answer"]["result"]["board_json"]))


def test_f28_portraits_trial_answers_with_its_run_and_files(shared):
    assert shared["code"] == 0, shared["answer"]
    answer = shared["answer"]
    assert answer["ok"] is True and answer["command"] == "trial"
    r = answer["result"]
    assert r["kind"] == "trial" and r["stopped_by"] is None
    folder = h.trial_dir(shared["world"], r["trial_run_id"])
    assert Path(r["result_json"]) == folder / "result.json"
    assert Path(r["board_json"]) == folder / "board.json"
    result = _result(shared)
    assert result["kind"] == "trial" and result["trial_run_id"] == r["trial_run_id"]
    assert result["stopped_by"] is None


def test_f28_each_contender_runs_on_each_original_with_and_without_the_blend_cloud_only_when_on(
    shared,
):
    world, result = shared["world"], _result(shared)
    blend = float(world.ctx.settings.recipe["enhance_blend"])
    assert world.ctx.settings.value("models.cloud.enabled") is False
    expected = {(r, b) for r in LOCAL_ROUTES for b in (blend, 0.0)}
    assert {(c["route"], c["blend"]) for c in result["contenders"]} == expected
    assert len(result["contenders"]) == 4

    keys = h.label_keys(world, result)
    assert sorted(keys.values()) == sorted([*DRAFTED, *REFUSED])
    for item in result["items"]:
        key = keys[item["label"]]
        if key in REFUSED:
            assert item["precheck"] == "fail" and item["drafts"] == [], key
            continue
        assert item["precheck"] == "pass", key
        made = Counter((d["route"], d["blend"]) for d in item["drafts"])
        assert made == Counter(expected), key
        for d in item["drafts"]:
            assert d["passed"] is True and d["score"] == DRAFT_PASS_SCORE, (key, d)
            assert d["cost_usd"] == 0.0

    # each original went once to ComfyUI: the no-blend draft reused the blended one's copy
    assert len(world.server.prompts) == len(DRAFTED)
    # nothing went to the cloud
    assert world.mserver.of("cloud") == []
    # every drafted original's draft check, once per draft, by the local server
    checked = Counter(c["key"] for c in world.mserver.of("local", "draft_check"))
    assert set(checked) == set(DRAFTED)


def test_f28_the_trials_result_holds_the_winner_scores_cost_time_engraving_and_pip20(shared):
    from portraits.imaging.same_photo import DEFAULT_SETTINGS
    from portraits.pipeline.trial import choose_winner

    world, result = shared["world"], _result(shared)
    from portraits.config import RECIPE_VERSION

    assert result["recipe_version"] == RECIPE_VERSION
    for c in result["contenders"]:
        assert set(c) >= {"route", "blend", "total_score", "cost_usd", "worker_seconds"}
        assert c["total_score"] > 0 and c["cost_usd"] == 0.0 and c["worker_seconds"] >= 0
    w = choose_winner(result["contenders"])
    assert result["winner"] is not None
    assert (result["winner"]["route"], result["winner"]["blend"]) == (w.route, w.blend)
    assert result["winner"]["total_score"] == w.total_score

    keys = h.label_keys(world, result)
    by_key = {keys[i["label"]]: i for i in result["items"]}
    assert by_key["bo-group"]["expected"] == "refused at pre-check"
    assert by_key["bo-group"]["case"] == "group"
    assert by_key["do-tiny"]["case"] == "tiny" and by_key["do-tiny"]["precheck"] == "fail"
    assert all(by_key[e]["is_example"] and by_key[e]["case"] == "example" for e in h.EXAMPLES)

    # the engraving verdict (D-47): its one engraving's drafts pass
    assert result["engraving"]["items"] == [by_key["cl-engraving"]["label"]]
    assert result["engraving"]["verdict"] == "keep"

    # PIP-20's thresholds re-measured on the curated pairs
    pip20 = result["pip20"]
    assert pip20["current"] == {"same_min_inliers": DEFAULT_SETTINGS["same_min_inliers"],
                                "diff_max_inliers": DEFAULT_SETTINGS["diff_max_inliers"]}
    assert set(pip20["measured"]) == {"same_min_inliers", "diff_max_inliers"}
    pairs = {frozenset((keys[p["a"]], keys[p["b"]])): p for p in pip20["pairs"]}
    assert set(pairs) == {frozenset(("em-one", "em-copy")), frozenset(("fa-1900", "fa-1930"))}
    same, different = pairs[frozenset(("em-one", "em-copy"))], pairs[
        frozenset(("fa-1900", "fa-1930"))]
    assert same["expected"] == "same" and same["verdict"] == "same"
    assert different["expected"] == "different" and different["verdict"] == "different"
    assert isinstance(different["inliers"], int)
    assert pip20["measured"]["diff_max_inliers"] == different["inliers"]

    # cost and worker-card time: nothing paid; each local model call took 3 s on the fake clock
    assert result["spend_usd"] == 0.0 == h.spend(world.ctx.db)
    assert result["worker_seconds"] >= h.LOCAL_SECONDS * len(
        world.mserver.of("local", "draft_check"))


def test_f28_a_stubbed_trial_leaves_the_other_tables_and_outgoing_unchanged_files_under_trial(
    shared,
):
    world = shared["world"]
    trial_run_id = shared["answer"]["result"]["trial_run_id"]
    assert h.counts(world.ctx.db) == shared["before"]
    new = sorted(set(h.archive_files(world)) - set(shared["files_before"]))
    assert new, "the trial wrote nothing"
    assert all(f.startswith(f"trial/{trial_run_id}/") for f in new), new
    assert not any(f.startswith(("portraits/", "Outgoing/")) for f in h.archive_files(world))
    assert not (world.store.root / "Outgoing").exists()

    runs = h.rows(world.ctx.db, "SELECT * FROM trial_runs WHERE trial_run_id = ?",
                  (trial_run_id,))
    assert len(runs) == 1 and runs[0]["kind"] == "trial"
    drafts = sum(len(i["drafts"]) for i in _result(shared)["items"])
    n_items = world.ctx.db.execute(
        "SELECT COUNT(*) FROM trial_items WHERE trial_run_id = ?", (trial_run_id,)
    ).fetchone()[0]
    assert n_items >= drafts > 0
    assert h.budgets_used(world.ctx.db) <= {"trial"}


def test_f28_board_json_has_every_row_and_contender_with_the_winner_marked_on_the_page_colour(
    shared,
):
    world, result, board = shared["world"], _result(shared), _board(shared)
    page = tuple(world.ctx.settings.value("check_page_rgb"))
    folder = Path(shared["answer"]["result"]["board_json"]).parent
    assert board["trial_run_id"] == result["trial_run_id"]
    assert tuple(board["page_rgb"]) == page

    # the contenders, their scores, cost and time, and the winner marked
    assert {(c["route"], c["blend"]) for c in board["contenders"]} == {
        (c["route"], c["blend"]) for c in result["contenders"]}
    marked = [c for c in board["contenders"] if c["winner"]]
    assert len(marked) == 1
    assert (marked[0]["route"], marked[0]["blend"]) == (
        result["winner"]["route"], result["winner"]["blend"])
    assert board["winner"] == {"route": result["winner"]["route"],
                               "blend": result["winner"]["blend"]}
    for c in board["contenders"]:
        assert {"total_score", "cost_usd", "worker_seconds"} <= set(c)

    # a row per original, each contender beside its no-blend version
    assert [r["label"] for r in board["rows"]] == [i["label"] for i in result["items"]]
    keys = h.label_keys(world, result)
    blend = float(world.ctx.settings.recipe["enhance_blend"])
    images: list[str] = []
    for row in board["rows"]:
        key = keys[row["label"]]
        assert {c["route"] for c in row["cells"]} == set(LOCAL_ROUTES)
        for cell in row["cells"]:
            assert cell["blended"]["blend"] == blend and cell["no_blend"]["blend"] == 0.0
            for side in (cell["blended"], cell["no_blend"]):
                assert {"image", "score", "passed"} <= set(side)
                if key in REFUSED:
                    assert side["image"] is None
                else:
                    assert side["image"] and side["score"] == DRAFT_PASS_SCORE
                    images.append(side["image"])
        if row["is_example"]:
            assert row["target"]
            images.append(row["target"])
        else:
            assert row["target"] is None
    assert len(set(images)) == len(images)

    # every image named exists, as a PNG on the dark page colour
    for name in images:
        path = folder / name
        assert path.is_file(), name
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", name
        with Image.open(io.BytesIO(data)) as im:
            assert im.format == "PNG"
            if "A" in im.getbands():
                assert np.asarray(im.getchannel("A")).min() == 255, f"{name} has transparency"
            rgb = np.asarray(im.convert("RGB")).reshape(-1, 3)
        colours, freq = np.unique(rgb, axis=0, return_counts=True)
        assert tuple(int(v) for v in colours[freq.argmax()]) == page, name


def test_f28_the_runs_take_turns_on_the_worker_card_like_a_nightly_run(shared):
    world = shared["world"]
    assert world.mserver.calls
    assert {c["marker"] for c in world.mserver.calls} == {h.own_pid()}
    assert not (world.busy / "portraits").exists()


def test_f28_with_no_turn_on_the_worker_card_the_trial_exits_75_spending_and_writing_nothing(
    tmp_path, monkeypatch, capsys,
):
    world = h.trial_world(tmp_path, monkeypatch, [h.teacher("gus-trial", ("gu-one", {}))])
    h.add_survey_run(world.ctx.db, h.survey_report(world))
    h.write_marker(world.busy / "sermon", int(h.own_pid()))  # a live process: this one
    before = h.counts(world.ctx.db)
    files = h.archive_files(world)
    try:
        code, answer = h.run_cli(world.ctx, capsys)
    finally:
        W.forget_fakes()
    assert code == 75, answer
    assert answer["ok"] is False
    assert "no turn tonight" in answer["error"]["message"]
    assert world.mserver.calls == []
    assert world.ctx.db.execute("SELECT COUNT(*) FROM trial_runs").fetchone()[0] == 0
    assert world.ctx.db.execute("SELECT COUNT(*) FROM spend").fetchone()[0] == 0
    assert h.counts(world.ctx.db) == before and h.archive_files(world) == files
    assert not (world.busy / "portraits").exists()
    assert (world.busy / "sermon").exists()


def _examples_only_report(world) -> dict:
    return h.survey_report(world)  # a world with no teachers: only the examples are drafted


def test_f28_the_trial_stops_cleanly_at_its_27_dollar_sub_budget_and_resumes_from_its_cache(
    tmp_path, monkeypatch,
):
    from portraits.pipeline.trial import TrialOptions, run_trial

    # each cloud copy is billed $13.50: two fit in $27, the third would cross it
    world = h.trial_world(tmp_path, monkeypatch, [], cloud=True, price={"image": 13.5})
    report = _examples_only_report(world)
    try:
        first = run_trial(world.ctx, TrialOptions(survey_report=report))
        assert first.stopped_by == "trial" and first.winner is None
        images = [c["key"] for c in world.mserver.of("cloud", "enhance")]
        assert len(images) == 2 and len(set(images)) == 2
        assert h.spend(world.ctx.db, "trial") == pytest.approx(27.0)
        assert h.budgets_used(world.ctx.db) == {"trial"}
        res = h.read_json(h.trial_dir(world, first.trial_run_id) / "result.json")
        assert res["stopped_by"] == "trial" and res["winner"] is None
        assert res["spend_usd"] == pytest.approx(27.0)
        assert (h.trial_dir(world, first.trial_run_id) / "board.json").is_file()

        # again, at the cap: nothing already done is asked again, and nothing new is sent
        second = run_trial(world.ctx, TrialOptions(survey_report=report))
        assert second.stopped_by == "trial" and second.trial_run_id != first.trial_run_id
        assert [c["key"] for c in world.mserver.of("cloud", "enhance")] == images
        assert h.spend(world.ctx.db, "trial") == pytest.approx(27.0)

        # with room in the budget, it finishes, still asking for no copy twice
        h.configure(world, tmp_path, monkeypatch, cloud=True, price={"image": 13.5},
                    overrides={"budgets.trial": 100.0})
        third = run_trial(world.ctx, TrialOptions(survey_report=report))
        assert third.stopped_by is None and third.winner is not None
        after = [c["key"] for c in world.mserver.of("cloud", "enhance")]
        assert sorted(after) == sorted(h.EXAMPLES) and len(set(after)) == 3
        assert h.budgets_used(world.ctx.db) == {"trial"}
        res = h.read_json(h.trial_dir(world, third.trial_run_id) / "result.json")
        blend = float(world.ctx.settings.recipe["enhance_blend"])
        assert {(c["route"], c["blend"]) for c in res["contenders"]} == {
            (r, b) for r in (*LOCAL_ROUTES, "cloud_edit") for b in (blend, 0.0)}
        for item in res["items"]:
            assert len(item["drafts"]) == 6, item["label"]
    finally:
        W.forget_fakes()


def test_f28_examples_read_the_owners_originals_never_publish_and_stop_at_3_dollars(
    tmp_path, monkeypatch,
):
    from portraits.pipeline.trial import TrialOptions, run_trial

    # each cloud copy is billed $1.50: two fit in the examples' $3
    world = h.trial_world(tmp_path, monkeypatch, [], cloud=True, price={"image": 1.5})
    before = h.counts(world.ctx.db)
    try:
        result = run_trial(world.ctx, TrialOptions(examples=True))
    finally:
        W.forget_fakes()
    assert result.stopped_by == "trial_examples"
    assert h.spend(world.ctx.db, "trial_examples") == pytest.approx(3.0)
    assert h.budgets_used(world.ctx.db) == {"trial_examples"}
    assert len(world.mserver.of("cloud", "enhance")) == 2

    res = h.read_json(h.trial_dir(world, result.trial_run_id) / "result.json")
    assert res["kind"] == "examples" and res["stopped_by"] == "trial_examples"
    assert sorted(i["teacher_id"] for i in res["items"]) == sorted(h.EXAMPLES)
    assert all(i["is_example"] and i["case"] == "example" for i in res["items"])
    # the pictures the models saw are the owner's originals, from design/portraits/
    seen = {c["key"] for c in world.mserver.calls if c["step"] in ("precheck", "draft_check")}
    assert seen and seen <= set(h.EXAMPLES)
    runs = h.rows(world.ctx.db, "SELECT kind FROM trial_runs WHERE trial_run_id = ?",
                  (result.trial_run_id,))
    assert runs == [{"kind": "examples"}]
    # D-13: never published, packaged or logged in the rights log
    assert h.counts(world.ctx.db) == before
    assert world.ctx.db.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 0
    files = h.archive_files(world)
    assert files and all(f.startswith(f"trial/{result.trial_run_id}/") for f in files), files
