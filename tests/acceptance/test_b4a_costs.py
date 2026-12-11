"""Batch B4a, regression tests for Gemini Neon's finding 4.3, parts 2 and 3 (RUN-04, D-54):
costs and seconds across tries, and costs that can't be booked.

Neon 4.3 (2): when `call_json` asks again after a bad answer, or `call_image` after an answer
without an image, both tries are booked in the ledgers, but the returned `ModelAnswer` /
`ImageAnswer` carries only the second try's `seconds` and `cost_usd`, so `CopyOutcome` and the
reports under-count. Neon 4.3 (3): `_reported_cost` takes any number OpenRouter sends as
`usage.cost`; a negative, NaN or infinite cost poisons `SUM(dollars)` for every later cap check.

Shapes fixed here (the plainest form where the triage is silent):
- `ModelAnswer.seconds` / `.cost_usd` and `ImageAnswer.seconds` / `.cost_usd` are the **totals
  of every try** the call booked (1 or 2), equal to the sums of its `worker_time` and `spend`
  rows; `.cost_estimated` is true when any try's cost was the settings' estimate.
- A `usage.cost` that isn't a finite number at least 0 (`-0.5`, NaN, infinity) is treated like a
  missing cost: the call is booked at `models.cloud.prices[<model>]["max_usd_per_call"]`, marked
  estimated, and the answer says so.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "b4a" / "b4a_helpers.py"


def _load():
    name = "b4a_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


B = _load()
h = B.f17()

TEACHER = "emma-curtis-hopkins"
BAD = {"verdict": "maybe", "face_box": [0.1, 0.2, 0.3, 0.4]}  # not in the enum


def _request(**changes):
    from portraits.models.client import ModelRequest

    args = {
        "step": "precheck",
        "prompt_name": "precheck.md",
        "prompt_version": "2",
        "text": "Is this photograph usable? Answer in the schema.",
        "schema": h.SCHEMA,
        "images": [h.png(64, 48, seed=1)],
        "teacher_id": None,
        "run_id": None,
    }
    args.update(changes)
    return ModelRequest(**args)


def _ctx(tmp_path, monkeypatch, respond, *, cloud, post_seconds):
    ov = {"models.steps.precheck.route": "cloud"} if cloud else {}
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=cloud, overrides=ov)
    clock = h.FakeClock()
    http = h.RecordingHttp(respond, clock=clock, post_seconds=post_seconds)
    ctx = h.make_ctx(settings, env, http=http, clock=clock)
    h.add_teacher(ctx.db, TEACHER)
    return ctx, http


def _price(ctx, model):
    return float(ctx.settings.value("models.cloud.prices")[model]["max_usd_per_call"])


def _answers(*items):
    it = iter(items)
    return lambda u, b, hd: next(it)


# --- totals across tries (4.3 part 2) -------------------------------------------------------


def test_b4a_a_cloud_check_asked_twice_returns_both_tries_cost_and_seconds(tmp_path, monkeypatch):
    """Neon 4.3 (2): `call_json` returned only try 2's `cost_usd` and `seconds`; the answer
    carries both tries' totals, matching the ledgers."""
    from portraits.models.client import make_model_client

    respond = _answers(h.openrouter_answer(BAD, cost=0.011), h.openrouter_answer(h.GOOD, cost=0.02))
    ctx, http = _ctx(tmp_path, monkeypatch, respond, cloud=True, post_seconds=4.0)
    run_id = h.add_run(ctx.db)

    answer = make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))

    assert answer.parsed == h.GOOD
    assert len(http.posts) == 2
    assert answer.cost_usd == pytest.approx(0.031)
    assert answer.seconds == pytest.approx(8.0, abs=0.01)
    assert answer.cost_estimated is False
    assert sum(r["dollars"] for r in h.rows(ctx.db, "spend")) == pytest.approx(answer.cost_usd)
    assert sum(r["seconds"] for r in h.rows(ctx.db, "worker_time")) == pytest.approx(
        answer.seconds, abs=0.01
    )


def test_b4a_a_local_check_asked_twice_returns_both_tries_seconds(tmp_path, monkeypatch):
    """Neon 4.3 (2): the local worker-card time of the first, bad answer was dropped from the
    answer's `seconds`."""
    from portraits.models.client import make_model_client

    respond = _answers(h.llama_answer("not json"), h.llama_answer(h.GOOD))
    ctx, http = _ctx(tmp_path, monkeypatch, respond, cloud=False, post_seconds=5.0)
    run_id = h.add_run(ctx.db)

    answer = make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))

    assert len(http.posts) == 2
    assert answer.seconds == pytest.approx(10.0, abs=0.01)
    assert answer.cost_usd == 0


def test_b4a_an_estimated_first_try_marks_the_total_estimated(tmp_path, monkeypatch):
    """Neon 4.3 (2): try 1 came back without a cost (booked at the estimate), try 2 with one;
    the total is both, and it's marked estimated."""
    from portraits.models.client import make_model_client

    respond = _answers(h.openrouter_answer(BAD, cost=None), h.openrouter_answer(h.GOOD, cost=0.004))
    ctx, http = _ctx(tmp_path, monkeypatch, respond, cloud=True, post_seconds=1.0)
    run_id = h.add_run(ctx.db)
    model = ctx.settings.value("models.steps.precheck.cloud_model")

    answer = make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))

    assert answer.cost_usd == pytest.approx(_price(ctx, model) + 0.004)
    assert answer.cost_estimated is True


def test_b4a_an_image_call_asked_twice_returns_both_tries_cost_and_seconds(tmp_path, monkeypatch):
    """Neon 4.3 (2): `call_image` asked again after an answer without an image and returned only
    try 2's cost; the `ImageAnswer` carries both tries' totals."""
    from portraits.models.client import make_model_client

    made = h.png(96, 96, seed=11)
    no_image = h.openrouter_image_answer(made, cost=0.134)
    no_image["choices"][0]["message"]["images"] = []
    respond = _answers(no_image, h.openrouter_image_answer(made, cost=0.134))
    ctx, http = _ctx(tmp_path, monkeypatch, respond, cloud=True, post_seconds=30.0)
    run_id = h.add_run(ctx.db)

    answer = make_model_client(ctx).call_image(
        _request(
            step="enhance",
            prompt_name="enhance_keyed.md",
            prompt_version="1",
            schema=None,
            images=[h.png(300, 400, seed=12)],
            teacher_id=TEACHER,
            run_id=run_id,
        )
    )

    assert answer.image == made
    assert len(http.posts) == 2
    assert answer.cost_usd == pytest.approx(0.268)
    assert answer.seconds == pytest.approx(60.0, abs=0.01)
    assert sum(r["dollars"] for r in h.rows(ctx.db, "spend")) == pytest.approx(0.268)


# --- finite, non-negative costs (4.3 part 3) ------------------------------------------------


@pytest.mark.parametrize("cost", [-0.5, float("nan"), float("inf"), float("-inf")])
def test_b4a_a_cost_that_isnt_finite_and_non_negative_is_booked_at_the_estimate(
    tmp_path, monkeypatch, cost
):
    """Neon 4.3 (3): `_reported_cost` booked a negative or NaN `usage.cost` as is, poisoning
    `SUM(dollars)`; it's booked at the settings' price, marked estimated, and the caps still
    count it."""
    from portraits.models.client import make_model_client

    respond = _answers(h.openrouter_answer(h.GOOD, cost=cost))
    ctx, http = _ctx(tmp_path, monkeypatch, respond, cloud=True, post_seconds=2.0)
    run_id = h.add_run(ctx.db)
    model = ctx.settings.value("models.steps.precheck.cloud_model")
    price = _price(ctx, model)

    answer = make_model_client(ctx).call_json(_request(teacher_id=TEACHER, run_id=run_id))

    assert answer.cost_usd == pytest.approx(price)
    assert answer.cost_estimated is True
    (spend,) = h.rows(ctx.db, "spend")
    assert math.isfinite(spend["dollars"]) and spend["dollars"] == pytest.approx(price)
    assert spend["estimated"]
    total = ctx.db.execute("SELECT SUM(dollars) FROM spend").fetchone()[0]
    assert math.isfinite(total) and total >= 0
