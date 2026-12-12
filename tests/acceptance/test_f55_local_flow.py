"""F-55 (Phase 4 gate), check 1: one original goes through the pre-check, the local chain, the
draft check, the tie-break and a note's kind, with every request local, every request carrying
its JSON schema, and the time ledger holding each step.

Requirements read: PIP-02, PIP-09, PIP-13, PIP-20, PIP-24, PIP-25, RUN-15.

The flow (`tests/fixtures/f55/f55_helpers.py`, `run_flow`): the owner's Fillmore original (read
in place through F-19's helpers) is pre-checked on its preview (F-18's `precheck`), copied by the
local chain (F-19's `make_copy`, F-56's `StubUpscaler` and `StubMatter`), rendered (F-41's
`render_portrait`), its draft checked (F-21's `draft_check`), grouped with a mirrored copy of
itself by F-42's `group_by_photograph` with thresholds that leave the pair to F-43's resolver,
and a `try_again` note classified (F-57's `classify_note`).

Every request goes through F-17's real client (`make_model_client`) and F-06's real network
client to a stand-in llama-server on 127.0.0.1, port 0 (`StepServer`, marked `loopback`), which
answers each step with that step's canned passing answer from F-18, F-21, F-43 and F-57.

Fixed here (from the merged code; no new shapes):
- each request is a POST to `<models.local.endpoint>/chat/completions` whose `response_format`
  is `{"type": "json_schema", "json_schema": {"name": <step>, "strict": true, "schema": ...}}`
  with the step's own schema (`PRECHECK_SCHEMA`, `DRAFTCHECK_SCHEMA`, `SAME_PHOTO_SCHEMA`,
  `NOTE_KIND_SCHEMA`) and `chat_template_kwargs.enable_thinking` false (PIP-24);
- the time ledger is F-17's `worker_time` table: one row per model call, `step` the request's
  step and `backend` `local`, and one row per timed step of the copy, `step` `enhance.<step>`.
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
def test_f55_one_original_goes_through_every_model_step_locally_with_its_schema_and_time_ledger(
    tmp_path, monkeypatch
):
    from portraits.models.draft_check import DRAFTCHECK_SCHEMA
    from portraits.models.note_kind import NOTE_KIND_SCHEMA
    from portraits.models.precheck import PRECHECK_SCHEMA
    from portraits.models.same_photo_check import SAME_PHOTO_SCHEMA

    rgb, cut, face = H.f19().example()
    with H.StepServer(H.canned()) as server:
        ctx, http = H.real_client_ctx(
            tmp_path, monkeypatch, overrides={"models.local.endpoint": server.endpoint}
        )
        run_id = H.started_run(ctx.db)
        flow = H.f17().run_with_limit(
            lambda: H.run_flow(
                ctx,
                run_id=run_id,
                preview=H.to_png(rgb),
                rgb=rgb,
                face=face,
                upscaler=H.f19().stub_upscaler(),
                matter=H.f19().stub_matter(cut),
            ),
            120,
        )
        seen = server.seen

    # the run went through: each step's outcome is the one its canned answer and code give
    assert flow.precheck.passed is True, flow.precheck.reasons
    assert flow.outcome.route == "local_chain"
    assert flow.outcome.used is True, flow.outcome.reason
    assert flow.draft.passed is True, flow.draft.failed
    assert len(flow.groups) == 1 and len(flow.groups[0].members) == 2  # the model said "same"
    assert [v.verdict for v in flow.resolver.verdicts] == ["same"]
    assert flow.kind.kind == "crop"

    # every request local: each one reached the stand-in on loopback, and nothing else was sent
    settings = ctx.settings
    local_url = server.endpoint + "/chat/completions"
    assert http.calls == [("post_json", local_url)] * 4
    assert not any("openrouter" in url for _, url in http.calls)
    assert [s["path"] for s in seen] == ["/v1/chat/completions"] * 4

    # every request carries its step's JSON schema, thinking off
    schemas = {
        "precheck": PRECHECK_SCHEMA,
        "draft_check": DRAFTCHECK_SCHEMA,
        "same_photo": SAME_PHOTO_SCHEMA,
        "note_kind": NOTE_KIND_SCHEMA,
    }
    assert [H.step_of(s["body"]) for s in seen] == list(H.STEPS)
    for s in seen:
        body = s["body"]
        fmt = body["response_format"]
        assert fmt["type"] == "json_schema"
        assert fmt["json_schema"]["strict"] is True
        assert fmt["json_schema"]["schema"] == schemas[H.step_of(body)]
        assert body["model"] == settings.value("models.local.model")
        assert body["chat_template_kwargs"] == {"enable_thinking": False}
        assert "usage" not in body  # a cloud-only field

    # the time ledger holds each step: every model call, and the copy's steps
    ledger = H.rows(ctx.db, "SELECT * FROM worker_time ORDER BY rowid")
    steps = [r["step"] for r in ledger]
    for step in H.STEPS:
        calls = [r for r in ledger if r["step"] == step]
        assert len(calls) == 1, (step, steps)
        assert calls[0]["backend"] == "local"
        assert calls[0]["model"] == settings.value("models.local.model")
    enhance = [r for r in ledger if r["step"].startswith("enhance.")]
    assert any(s.startswith("enhance.chain.") for s in steps), steps
    assert {r["backend"] for r in enhance} <= {"cpu", "local"}
    assert sum(r["seconds"] for r in enhance) == pytest.approx(flow.outcome.seconds, abs=1e-6)
    # the run's own steps are booked to the run (the run's time budget counts them, RUN-15)
    for r in ledger:
        if r["step"] in ("precheck", "draft_check") or r["step"].startswith("enhance."):
            assert r["run_id"] == run_id, r
            assert r["teacher_id"] == H.TEACHER, r
    # nothing local is spent
    assert H.f17().count(ctx.db, "spend") == 0
