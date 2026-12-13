"""Review batch D4, Gemini Neon 5.12 (the trial part): a corrupt, unsupported or oversized survey
preview or original is that item's failure; the rest of the trial or side-by-side runs and its
`result.json` and `board.json` are written (PIP-22, TRI-02, AC-07).

The accepted fix (triage, D4; D5's helper `portraits.imaging.io.decode_preview`), with the shapes
fixed here:
- Previews are decoded through the hardened decoder (D5's `decode_preview`, on `decode_image`:
  the format list, `max_decode_megapixels`); full originals through `decode_image`.
- The trial: an item whose preview can't be decoded (corrupt bytes, a BMP, a header over
  `max_decode_megapixels`) gets `precheck` None, no drafts and an `outcome` text saying why; an
  item whose preview passes the pre-check but whose original can't be decoded gets `precheck`
  `pass`, no drafts and an `outcome` text. Every other item is drafted as before; the trial
  ends with `stopped_by` None and its winner, and a curated pair with an unreadable side is
  left out of `pip20.pairs`.
- The side-by-side: an item whose preview can't be decoded is left out of every step; an item
  whose original can't be decoded is compared at `precheck` and left out of `draft_check` and
  `enhance`; the rest is compared and `stopped_by` is None.

The world (`d4_helpers.bad_world`): F-28's trial world with five teachers; `an-good` and
`fa-one` are good, `fa-corrupt` (corrupt preview, the other half of a curated pair with
`fa-one`), `ca-bmp` (a BMP preview), `de-huge` (a 12000 x 12000 PNG header) and
`ev-bad-original` (a good preview, a corrupt original); plus the owner's three examples.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "d4"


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


d = _load("d4_helpers", FIXTURES / "d4_helpers.py")
h, W = d.h, d.W


def _labels(world, report_items) -> dict[str, str]:
    """Each copy key (or example id) -> its trial label."""
    by_sid = {c.source_id: k for k, c in world.copies.items()}
    return {(i.teacher_id if i.is_example else by_sid[i.source_id]): i.label
            for i in report_items}


def test_d4_an_unreadable_preview_or_original_is_that_items_failure_and_the_trial_goes_on(
    tmp_path, monkeypatch,
):
    """Neon 5.12: one corrupt, unsupported or oversized survey file fails only its own item;
    the trial finishes, with its winner, result.json and board.json."""
    from portraits.pipeline.trial import TrialOptions, run_trial

    world, report = d.bad_world(tmp_path, monkeypatch)
    try:
        result = run_trial(world.ctx, TrialOptions(survey_report=report))
    finally:
        W.forget_fakes()
    assert result.stopped_by is None and result.winner is not None
    folder = h.trial_dir(world, result.trial_run_id)
    res = h.read_json(folder / "result.json")
    assert res["stopped_by"] is None and res["winner"] is not None
    assert (folder / "board.json").is_file()

    keys = h.label_keys(world, res)
    by_key = {keys[i["label"]]: i for i in res["items"]}
    assert set(by_key) == {*d.GOOD, *d.BAD_PREVIEW, *d.BAD_ORIGINAL, *h.EXAMPLES}
    for key in d.BAD_PREVIEW:
        item = by_key[key]
        assert item["precheck"] is None and item["drafts"] == [], (key, item)
        assert isinstance(item["outcome"], str) and item["outcome"], key
    for key in d.BAD_ORIGINAL:
        item = by_key[key]
        assert item["precheck"] == "pass" and item["drafts"] == [], (key, item)
        assert isinstance(item["outcome"], str) and item["outcome"], key
    for key in (*d.GOOD, *h.EXAMPLES):
        item = by_key[key]
        assert item["precheck"] == "pass" and len(item["drafts"]) == 4, (key, item)
        assert all(dr["passed"] for dr in item["drafts"]), key
    # the curated pair's unreadable side leaves the pair unmeasured
    assert res["pip20"]["pairs"] == []


def test_d4_an_unreadable_preview_or_original_is_left_out_and_the_side_by_side_goes_on(
    tmp_path, monkeypatch,
):
    """Neon 5.12: one corrupt, unsupported or oversized survey file is left out of the steps it
    can't take; the side-by-side compares the rest and writes result.json and board.json."""
    from portraits.pipeline.side_by_side import run_side_by_side
    from portraits.pipeline.trial import TrialOptions
    from portraits.pipeline.trial_set import load_examples, pick_trial_set

    world, report = d.bad_world(tmp_path, monkeypatch, cloud=True,
                                overrides={"budgets.side_by_side": 100.0})
    labels = _labels(world, pick_trial_set(report, load_examples(), size=30))
    try:
        result = run_side_by_side(world.ctx, TrialOptions(side_by_side=True,
                                                          survey_report=report))
    finally:
        W.forget_fakes()
    assert result.stopped_by is None and result.compared is True
    folder = h.trial_dir(world, result.trial_run_id)
    res = h.read_json(folder / "result.json")
    assert res["stopped_by"] is None
    assert (folder / "board.json").is_file()

    def inputs(step: str) -> set[str]:
        return {i["input"] for i in res["steps"][step]["items"]}

    readable = {labels[k] for k in (*d.GOOD, *d.BAD_ORIGINAL, *h.EXAMPLES)}
    assert inputs("precheck") == readable
    drafted = {labels[k] for k in (*d.GOOD, *h.EXAMPLES)}
    assert inputs("draft_check") == drafted
    assert inputs("enhance") == drafted
    bad = {labels[k] for k in d.BAD_PREVIEW}
    assert not any(b in i for i in inputs("same_photo") for b in bad)
