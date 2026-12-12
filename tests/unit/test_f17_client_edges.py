"""F-17 builder's unit tests: edges of the model client, the ledger and the stub."""

from __future__ import annotations

import importlib.util
import io
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import Image


def _helpers():
    name = "f17_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / "fixtures" / "f17" / "f17_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()


def _request(**changes):
    from portraits.models.client import ModelRequest

    args = {
        "step": "precheck",
        "prompt_name": "precheck.md",
        "prompt_version": "2",
        "text": "x",
        "schema": h.SCHEMA,
        "images": [h.png(32, 32)],
    }
    args.update(changes)
    return ModelRequest(**args)


def _ctx(tmp_path, monkeypatch, respond, *, cloud=False, overrides=None):
    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=cloud, overrides=overrides)
    http = h.RecordingHttp(respond)
    return h.make_ctx(settings, env, http=http), http


def test_f17_unit_month_bounds_roll_over_in_december():
    from portraits.models.ledger import _month_bounds

    start, end = _month_bounds(datetime(2026, 12, 31, 23, tzinfo=UTC))
    assert start.startswith("2026-12-01") and end.startswith("2027-01-01")


def test_f17_unit_check_caps_refuses_an_unknown_budget():
    from portraits.config import load_settings
    from portraits.db.store import open_test_db
    from portraits.models.ledger import check_caps

    with pytest.raises(ValueError):
        check_caps(
            open_test_db(), load_settings(), estimate_usd=1, budget="misc", teacher_id=None,
            run_id=None,
        )


def test_f17_unit_a_step_not_in_settings_is_refused(tmp_path, monkeypatch):
    from portraits.models.client import ModelRequestRefused, make_model_client

    ctx, http = _ctx(tmp_path, monkeypatch, lambda u, b, hd: h.llama_answer(h.GOOD))
    with pytest.raises(ModelRequestRefused, match="models.steps.no_such_step"):
        make_model_client(ctx).call_json(_request(step="no_such_step"))
    assert http.calls == []


def test_f17_unit_call_image_is_cached_and_a_jpeg_answer_comes_back_as_png(tmp_path, monkeypatch):
    from portraits.models.client import make_model_client

    buf = io.BytesIO()
    Image.new("RGB", (20, 20), (200, 10, 10)).save(buf, format="JPEG")
    answer = h.openrouter_image_answer(h.png(8, 8))
    url = answer["choices"][0]["message"]["images"][0]["image_url"]
    import base64

    url["url"] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    ctx, http = _ctx(tmp_path, monkeypatch, lambda u, b, hd: answer, cloud=True)
    client = make_model_client(ctx)
    run_id = h.add_run(ctx.db)
    req = _request(step="enhance", prompt_name="enhance_keyed.md", schema=None, run_id=run_id)
    first = client.call_image(req)
    assert first.image.startswith(b"\x89PNG")
    second = client.call_image(req)
    assert second.image == first.image
    assert len(http.posts) == 1


def test_f17_unit_a_cloud_endpoint_off_openrouter_is_refused_at_start_up(tmp_path, monkeypatch):
    from portraits.config import ConfigError
    from portraits.models.client import make_model_client

    settings, env = h.settings_and_env(tmp_path, monkeypatch, cloud=True)
    proxy = h.SettingsProxy(settings, {"models.cloud.endpoint": "https://example.com/api/v1"})
    ctx = h.make_ctx(proxy, env, http=h.RecordingHttp(lambda u, b, hd: {}))
    with pytest.raises(ConfigError, match="models.cloud.endpoint"):
        make_model_client(ctx)


def test_f17_unit_stub_refuses_an_image_where_json_is_asked_and_back():
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"precheck": [b"\x89PNG"], "enhance": [h.GOOD]})
    with pytest.raises(TypeError):
        stub.call_json(_request())
    with pytest.raises(TypeError):
        stub.call_image(_request(step="enhance", schema=None))


@pytest.mark.parametrize("budget", ["regular", "first_pass"])
def test_f17_unit_a_regular_or_first_pass_cloud_call_without_a_run_is_refused(
    tmp_path, monkeypatch, budget
):
    from portraits.models.client import ModelRequestRefused, make_model_client

    ctx, http = _ctx(
        tmp_path,
        monkeypatch,
        lambda u, b, hd: h.openrouter_answer(h.GOOD),
        cloud=True,
        overrides={"models.steps.precheck.route": "cloud"},
    )
    client = make_model_client(ctx)
    with pytest.raises(ModelRequestRefused, match="run_id"):
        client.call_json(_request(budget=budget))
    with pytest.raises(ModelRequestRefused, match="run_id"):
        client.call_image(_request(step="enhance", schema=None, budget=budget))
    assert http.calls == []
    # a sub-budget is a total across runs, so it needs no run
    client.call_json(_request(budget="side_by_side"))
    assert len(http.posts) == 1


def test_f17_unit_the_month_cap_counts_the_month_of_the_call_when_given():
    from portraits.config import load_settings
    from portraits.db.store import open_test_db
    from portraits.models.ledger import check_caps, record_spend

    db, settings = open_test_db(), load_settings()
    h.add_teacher(db, "t")
    for d in (2, 3, 4):
        day = datetime(2026, 12, d, 2, tzinfo=UTC)
        run = h.add_run(db, day)
        record_spend(
            db, run_id=run, teacher_id="t", step="precheck", model="m", dollars=10.0,
            estimated=False, budget="regular", at=day,
        )
    # a run started on 30 November, still calling on 9 December: December's month counts
    run_id = h.add_run(db, datetime(2026, 11, 30, 23, tzinfo=UTC))
    args = {"estimate_usd": 0.5, "budget": "regular", "teacher_id": "t", "run_id": run_id}
    assert check_caps(db, settings, **args).ok
    verdict = check_caps(db, settings, **args, now=h.T0)
    assert verdict.ok is False and verdict.cap == "month"


def test_f17_unit_the_month_cap_never_guesses_the_month_from_the_wall_clock():
    from portraits.config import load_settings
    from portraits.db.store import open_test_db
    from portraits.models.ledger import check_caps

    db, settings = open_test_db(), load_settings()
    args = {"estimate_usd": 0.5, "budget": "regular", "teacher_id": None, "run_id": None}
    with pytest.raises(ValueError, match="now"):
        check_caps(db, settings, **args)
    assert check_caps(db, settings, **args, now=h.T0).ok
