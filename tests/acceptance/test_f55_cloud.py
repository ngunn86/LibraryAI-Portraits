"""F-55 (Phase 4 gate), check 2: with the cloud off, no request reaches OpenRouter anywhere in
the run; with it on, each cloud call is in the spend ledger with its budget.

Requirements read: PIP-24, PIP-25, RUN-04.

Both tests run F-55's flow (`tests/fixtures/f55/f55_helpers.py`, `run_flow`) on the owner's
Fillmore original, through F-17's real model client:

- cloud off (the committed `models.cloud.enabled` false, no key): F-06's real network client to
  a stand-in llama-server on loopback, and the original rated `heavy`, so the copy goes to the
  edit fallback first, at a fake ComfyUI that fails (F-19's `FakeComfyUI`, `prompt_error`). The
  cloud edit is then skipped as off, and the local chain's result stands (attempt 0). Every call
  any card made through `ctx.http` is recorded (F-19's `ClientSpy`): none is to OpenRouter.
- cloud on (fake key, `models.cloud.enabled` on, `models.steps.precheck.route` and
  `models.steps.draft_check.route` `cloud`, `restore.edit_fallback.enabled` off): a remake
  (attempt 1), so the copy is the cloud image model's (F-30's synthetic keyed copy as its
  answer). F-17's `RecordingHttp` answers OpenRouter's URL in OpenRouter's shapes (each with its
  own `usage.cost`) and the local URL in llama-server's. The run is a started run (F-04's
  `runs` row) and every cloud request carries its `run_id`.

Fixed here (from the merged code): the spend ledger is F-04's `spend` table; a cloud call's row
has its `run_id`, `teacher_id`, `step`, `model`, `route` `cloud`, `dollars` (OpenRouter's
reported cost), `estimated` 0 and `budget` `regular` (the budget of a run's call, RUN-04).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f55" / "f55_helpers.py"


def _helpers():
    name = "f55_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


H = _helpers()


@pytest.mark.loopback
def test_f55_with_the_cloud_off_no_request_reaches_openrouter_anywhere_in_the_run(
    tmp_path, monkeypatch
):
    from portraits.restore.route import CopyOptions

    f19 = H.f19()
    rgb, cut, face = f19.example()
    with H.StepServer(H.canned()) as server, f19.FakeComfyUI(None, mode="prompt_error") as comfy:
        ctx, http = H.real_client_ctx(
            tmp_path,
            monkeypatch,
            overrides={"models.local.endpoint": server.endpoint},
            comfy=comfy,
        )
        assert ctx.settings.value("models.cloud.enabled") is False
        run_id = H.started_run(ctx.db)
        flow = H.f17().run_with_limit(
            lambda: H.run_flow(
                ctx,
                run_id=run_id,
                preview=H.to_png(rgb),
                rgb=rgb,
                face=face,
                upscaler=f19.stub_upscaler(),
                matter=f19.stub_matter(cut),
                copy_opts=CopyOptions(damage="heavy"),
            ),
            120,
        )
        comfy_prompts = len(comfy.prompts)
        seen = server.seen

    assert comfy_prompts == 1  # the edit fallback was tried first, and failed
    assert flow.outcome.route == "local_chain"  # attempt 0: the chain's result stands
    assert any("cloud_edit" in t and "off" in t for t in flow.outcome.tried), flow.outcome.tried
    assert flow.outcome.cost_usd == 0.0
    # nothing anywhere in the run went to OpenRouter: every call is to loopback
    assert http.calls, "nothing was recorded"
    assert not any("openrouter" in url for _, url in http.calls), http.calls
    assert all(url.startswith("http://127.0.0.1:") for _, url in http.calls), http.calls
    assert [H.step_of(s["body"]) for s in seen] == list(H.STEPS)
    assert H.f17().count(ctx.db, "spend") == 0
    cloud_time = H.rows(ctx.db, "SELECT * FROM worker_time WHERE backend = 'cloud'")
    assert cloud_time == []


def test_f55_with_the_cloud_on_each_cloud_call_is_in_the_spend_ledger_with_its_budget(
    tmp_path, monkeypatch
):
    from portraits.restore.route import CopyOptions

    h17, f19 = H.f17(), H.f19()
    rgb, cut, face = f19.example()
    answers = H.canned()
    costs = {"precheck": 0.0041, "draft_check": 0.0377, "enhance": 0.134}
    keyed = {}

    def respond(url, body, headers):
        if url.startswith("https://openrouter.ai/"):
            if "modalities" in body:
                return h17.openrouter_image_answer(keyed["png"], cost=costs["enhance"])
            step = H.step_of(body)
            return h17.openrouter_answer(answers[step], cost=costs[step])
        assert url.startswith("http://127.0.0.1:"), url
        return h17.llama_answer(answers[H.step_of(body)])

    ctx, http = H.recording_ctx(
        tmp_path,
        monkeypatch,
        respond,
        cloud=True,
        overrides={
            "models.steps.precheck.route": "cloud",
            "models.steps.draft_check.route": "cloud",
            "restore.edit_fallback.enabled": False,
        },
    )
    settings = ctx.settings
    ex = f19.edit_copies(f19.EXAMPLE, settings)
    keyed["png"] = f19.to_png(ex["keyed"])
    matter = f19.SizeMatter(cut, {ex["figure"].shape[:2]: ex["figure"]})
    run_id = H.started_run(ctx.db)

    flow = H.run_flow(
        ctx,
        run_id=run_id,
        preview=H.to_png(rgb),
        rgb=rgb,
        face=face,
        upscaler=f19.stub_upscaler(),
        matter=matter,
        copy_opts=CopyOptions(attempt=1),
    )

    assert flow.precheck.passed is True, flow.precheck.reasons
    assert flow.outcome.route == "cloud_edit", flow.outcome.tried
    assert flow.outcome.used is True, flow.outcome.reason
    assert flow.outcome.cost_usd == pytest.approx(costs["enhance"])
    assert flow.draft.passed is True

    cloud = [c for c in http.posts if c["url"].startswith("https://openrouter.ai/")]
    local = [c for c in http.posts if not c["url"].startswith("https://openrouter.ai/")]
    assert len(cloud) == 3, [c["url"] for c in http.posts]
    for c in cloud:
        assert c["body"]["usage"] == {"include": True}
        assert c["headers"].get("Authorization", "").startswith("Bearer ")
    # the steps left on `local` stayed local
    assert sorted(H.step_of(c["body"]) for c in local) == ["note_kind", "same_photo"]

    spend = H.rows(ctx.db, "SELECT * FROM spend ORDER BY rowid")
    assert len(spend) == len(cloud)  # each cloud call, and only cloud calls
    by_step = {r["step"]: r for r in spend}
    assert set(by_step) == {"precheck", "enhance", "draft_check"}
    models = {
        "precheck": settings.value("models.steps.precheck.cloud_model"),
        "draft_check": settings.value("models.steps.draft_check.cloud_model"),
        "enhance": settings.value("models.cloud.image_model"),
    }
    for step, r in by_step.items():
        assert r["budget"] == "regular", r
        assert r["run_id"] == run_id, r
        assert r["teacher_id"] == H.TEACHER, r
        assert r["route"] == "cloud", r
        assert r["model"] == models[step], r
        assert r["dollars"] == pytest.approx(costs[step]), r
        assert r["estimated"] == 0, r
    # the cloud calls' time is in the time ledger too, as cloud (not the worker card's)
    cloud_time = H.rows(ctx.db, "SELECT step FROM worker_time WHERE backend = 'cloud'")
    assert sorted(r["step"] for r in cloud_time) == ["draft_check", "enhance", "precheck"]
