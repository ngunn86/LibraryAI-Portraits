"""Batch B4b, regression tests for Gemini Neon's finding 4.2 (RUN-15, PIP-25).

Neon 4.2: (1) `make_copy` never asks `check_time` before a ComfyUI edit (up to 10 minutes on the
worker card) or before onnxruntime work set to the GPU, so a run past its night's budget keeps
queuing jobs; (2) every `make_copy` sub-step is booked `backend="local"`, so pure CPU work
(region, descreen, align, drift, limits, files, and the ONNX models on the CPU provider) eats the
worker card's 240 minutes. The accepted fix: `check_time` before ComfyUI and before GPU model
calls, raising `TimeBudgetReached` when over; CPU-only steps booked `backend='cpu'` and left out of
`check_time`.

Shapes fixed here (the plainest form where the triage is silent):
- `portraits.models.ledger.check_time(db, settings, *, run_id)` counts every backend but
  `cloud` and `cpu` (F-17's locked test still counts `local` and `onnx`).
- `make_copy` asks `check_time(ctx.db, ctx.settings, run_id=original.run_id)` before it calls
  ComfyUI (`edit_locally`), and before the chain's upscaler/matter when `restore.providers`
  names a GPU provider (any entry other than `CPUExecutionProvider`); when `.over`, it raises
  `portraits.models.ledger.TimeBudgetReached` out of `make_copy`, having sent nothing to ComfyUI
  and called neither model, and stores no outcome in the step cache. With only the CPU provider,
  the chain runs whatever the budget (its time isn't the worker card's).
- Time-ledger rows (`worker_time`, steps `enhance.*`): every CPU-only step is booked
  `backend='cpu'`; the edit fallback's row (`enhance.edit_fallback`) is a worker-card backend
  (not `cpu`, not `cloud`); the ONNX steps (`enhance.chain.upscale`, `enhance.chain.matte`,
  `enhance.chain.matte_original`, `enhance.matte`) are `cpu` with only the CPU provider and a
  worker-card backend with a GPU provider. The rows still sum to `outcome.seconds` (F-19).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "b4b" / "b4b_helpers.py"


def load_helpers():
    name = "b4b_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


B = load_helpers()
H = B.F19
pytestmark = pytest.mark.loopback


def _route():
    from portraits.restore import route

    return route


def _ctx(tmp_path, monkeypatch, overrides=None, comfy=None):
    ov = dict(overrides or {})
    if comfy is not None:
        ov["models.comfyui.endpoint"] = comfy.endpoint
    settings, env = H.settings_and_env(tmp_path, monkeypatch, ov)
    clock = H.fake_clock()
    http = H.ClientSpy(H.http_client(settings, env, clock, tmp_path))
    return settings, H.make_ctx(settings, env, clock=clock, http=http), clock


def _cache_rows(db) -> int:
    return int(db.execute("SELECT COUNT(*) FROM step_cache").fetchone()[0])


def _edit_answers(settings):
    rgb, cut, face = H.example()
    ex = H.edit_copies(H.EXAMPLE, settings)
    matter = H.SizeMatter(cut, {ex["figure"].shape[:2]: ex["figure"]})
    return rgb, cut, face, H.to_png(ex["keyed"]), matter


# --- part 1: the budget is asked before worker-card work ---------------------------------------


def test_b4b_a_run_past_its_budget_sends_nothing_to_comfyui(tmp_path, monkeypatch):
    """Neon 4.2 (1): before a ComfyUI edit, make_copy asks check_time; a run past its night's
    worker-card budget raises TimeBudgetReached and queues nothing."""
    from portraits.models.ledger import TimeBudgetReached

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _edit_answers(settings0)
    with H.FakeComfyUI(copy_png) as comfy:
        settings, ctx, _ = _ctx(tmp_path, monkeypatch, comfy=comfy)
        B.over_budget(ctx.db, settings, H.RUN_ID)
        cached = _cache_rows(ctx.db)
        with pytest.raises(TimeBudgetReached):
            H.run_with_limit(
                lambda: _route().make_copy(
                    ctx, H.original(rgb, face), _route().CopyOptions(damage="heavy"),
                    upscaler=H.stub_upscaler(), matter=matter,
                )
            )
        assert comfy.calls() == 0
        assert comfy.uploads == [] and comfy.prompts == []
    assert _cache_rows(ctx.db) == cached


def test_b4b_a_run_past_its_budget_runs_no_gpu_model(tmp_path, monkeypatch):
    """Neon 4.2 (1): with restore.providers set to a GPU provider, make_copy asks check_time
    before the chain's upscaler and matter; past the budget it raises TimeBudgetReached and calls
    neither."""
    from portraits.models.ledger import TimeBudgetReached

    rgb, cut, face = H.example()
    settings, ctx, _ = _ctx(tmp_path, monkeypatch, {"restore.providers": B.GPU_PROVIDERS})
    B.over_budget(ctx.db, settings, H.RUN_ID)
    up = H.SpyUpscaler(H.stub_upscaler())
    matter = H.SpyMatter(H.stub_matter(cut))
    cached = _cache_rows(ctx.db)
    with pytest.raises(TimeBudgetReached):
        _route().make_copy(
            ctx, H.original(rgb, face), _route().CopyOptions(damage="light"),
            upscaler=up, matter=matter,
        )
    assert up.inputs == []
    assert matter.inputs == []
    assert _cache_rows(ctx.db) == cached


def test_b4b_cpu_only_work_is_not_stopped_by_the_worker_card_budget(tmp_path, monkeypatch):
    """Neon 4.2 (2): with only the CPU provider, the local chain uses no worker-card time, so a
    run past the card's budget still gets its chain copy."""
    rgb, cut, face = H.example()
    settings, ctx, _ = _ctx(tmp_path, monkeypatch, {"restore.providers": B.CPU_PROVIDERS})
    B.over_budget(ctx.db, settings, H.RUN_ID)
    out = _route().make_copy(
        ctx, H.original(rgb, face), _route().CopyOptions(damage="light"),
        upscaler=H.stub_upscaler(), matter=H.stub_matter(cut),
    )
    assert out.route == "local_chain"
    assert out.used is True, out.reason


# --- part 2: CPU steps booked 'cpu' and left out of the budget ----------------------------------


def _chain_with_time(tmp_path, monkeypatch, providers):
    rgb, cut, face = H.example()
    settings, ctx, clock = _ctx(tmp_path, monkeypatch, {"restore.providers": providers})
    up = H.SpyUpscaler(H.stub_upscaler(), clock, 30.0)
    matter = H.SpyMatter(H.stub_matter(cut), clock, 20.0)
    out = _route().make_copy(
        ctx, H.original(rgb, face), _route().CopyOptions(damage="light"),
        upscaler=up, matter=matter,
    )
    assert out.route == "local_chain" and out.used is True, out.reason
    return settings, ctx, out


def test_b4b_cpu_only_chain_steps_are_booked_cpu_and_not_counted_by_check_time(
    tmp_path, monkeypatch
):
    """Neon 4.2 (2): with only the CPU provider, every make_copy row is booked backend='cpu',
    and check_time counts none of it."""
    from portraits.models.ledger import check_time

    settings, ctx, out = _chain_with_time(tmp_path, monkeypatch, B.CPU_PROVIDERS)
    rows = B.enhance_rows(ctx.db)
    assert rows
    assert {r["backend"] for r in rows} == {"cpu"}, rows
    assert sum(r["seconds"] for r in rows) == pytest.approx(float(out.seconds))
    assert sum(r["seconds"] for r in rows) >= 50.0  # the models' time is in the ledger
    assert check_time(ctx.db, settings, run_id=H.RUN_ID).used_s == pytest.approx(0.0)


def test_b4b_gpu_model_steps_count_and_the_rest_is_booked_cpu(tmp_path, monkeypatch):
    """Neon 4.2 (2): with a GPU provider, only the ONNX model steps are worker-card time; the
    pure-CPU steps around them are booked 'cpu' and check_time counts only the models."""
    from portraits.models.ledger import check_time

    settings, ctx, out = _chain_with_time(tmp_path, monkeypatch, B.GPU_PROVIDERS)
    rows = B.enhance_rows(ctx.db)
    card = [r for r in rows if r["backend"] not in ("cpu", "cloud")]
    steps = {r["step"] for r in card}
    assert {"enhance.chain.upscale", "enhance.chain.matte"} <= steps, rows
    assert steps <= B.ONNX_STEPS, rows
    assert all(r["backend"] == "cpu" for r in rows if r["step"] not in B.ONNX_STEPS), rows
    card_s = sum(r["seconds"] for r in card)
    assert card_s == pytest.approx(50.0)
    assert check_time(ctx.db, settings, run_id=H.RUN_ID).used_s == pytest.approx(card_s)


def test_b4b_the_edit_fallback_is_worker_card_time_and_its_cpu_steps_are_not(
    tmp_path, monkeypatch
):
    """Neon 4.2 (2): the ComfyUI edit is booked as worker-card time and counted; the CPU steps
    around it (region, descreen, decode, matte on the CPU, align, drift, limits) are 'cpu'."""
    from portraits.models.ledger import check_time

    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _edit_answers(settings0)
    with H.FakeComfyUI(copy_png, pending_polls=2) as comfy:
        settings, ctx, _ = _ctx(
            tmp_path, monkeypatch, {"restore.providers": B.CPU_PROVIDERS}, comfy=comfy
        )
        out = H.run_with_limit(
            lambda: _route().make_copy(
                ctx, H.original(rgb, face), _route().CopyOptions(damage="heavy"),
                upscaler=H.stub_upscaler(), matter=matter,
            )
        )
    assert out.route == "edit_fallback" and out.used is True, out.reason
    rows = B.enhance_rows(ctx.db)
    edit = [r for r in rows if r["step"] == "enhance.edit_fallback"]
    assert len(edit) == 1, rows
    assert edit[0]["backend"] not in ("cpu", "cloud")
    assert edit[0]["seconds"] > 0  # the polls waited on ctx.clock
    assert all(r["backend"] == "cpu" for r in rows if r["step"] != "enhance.edit_fallback"), rows
    used = check_time(ctx.db, settings, run_id=H.RUN_ID).used_s
    assert used == pytest.approx(edit[0]["seconds"])
