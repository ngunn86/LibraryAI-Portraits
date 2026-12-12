"""Batch B4c regression tests: the draft check and the compare mode (Neon 4.4 model side, 4.7
parts 3 and 4, and F-62's compare budget).

Shapes these tests fix (beyond F-21's locked tests, which still hold):

`portraits.models.client.ModelRequest` gains `route: str | None = None`. None means the step's
own route (`models.steps.<step>.route`); `"local"` sends the request to the local server with
the request's `model`, whatever the step's route, so no cloud check (key, prices, run, caps) is
made for it. (Neon 4.4's accepted fix: "the switch sends the local alternate with
`route=local`".)

`portraits.models.draft_check`:
- **The family switch (Neon 4.4):** when the copy's image family is the family of the check
  model the step would use (`models.local.model` on the local route, the step's `cloud_model`
  on the cloud route), the request's `model` is `models.steps.draft_check.alternate` AND its
  `route` is `"local"`. Otherwise `model` and `route` are None. On a cloud-routed draft check
  this must not crash: the request reaches the local server, never OpenRouter.
- **Score and pass (Neon 4.7.3):** a criterion passes only when its `pass` is true AND its
  `score` is 4 or more (`draftcheck.md`: "pass means 4 or 5"). So `{"score": 2, "pass": true}`
  is a failed criterion: `criteria[name].passed` is False, the name is in `failed`, the record's
  `criteria[name]["pass"]` is False, and the draft fails. This holds for the note's
  `try_again` criterion too.
- **`compare_with_target(ctx, draft, target, *, copy_model=None, run_id=None,
  budget="regular")` (Neon 4.7.4, F-62):** `copy_model` applies the same family switch as the
  draft check (`image_family`, `model`, `route`); `run_id` and `budget` go into the request
  (`ModelRequest.run_id`, `ModelRequest.budget`), so a compare made for the trial (`"trial"`,
  `"trial_examples"`) or the side-by-side (`"side_by_side"`) is charged to that budget in the
  spend ledger.

Fixtures: F-17's and F-21's helpers (read-only), through `tests/fixtures/b4c/b4c_helpers.py`.
No socket is opened and no model is called.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _helpers():
    name = "b4c_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "tests" / "fixtures" / "b4c" / "b4c_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


B = _helpers()
H21 = B.f21()
H17 = B.f17()


def _opts(**kw):
    from portraits.models.draft_check import DraftCheckOptions

    return DraftCheckOptions(**kw)


def _stub_ctx(answers, settings=None):
    from portraits.context import make_test_ctx
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"draft_check": answers})
    parts = {"models": stub}
    if settings is not None:
        parts["settings"] = settings
    return make_test_ctx(**parts), stub


def _cloud_settings(tmp_path, monkeypatch):
    """Real settings with the cloud on and the draft check routed to it, and the env."""
    return H17.settings_and_env(
        tmp_path, monkeypatch, cloud=True, overrides={"models.steps.draft_check.route": "cloud"}
    )


def _client_ctx(settings, env, respond):
    from portraits.context import make_test_ctx
    from portraits.models.client import make_model_client

    clock = H17.FakeClock()
    http = H17.RecordingHttp(respond, clock=clock)
    ctx = make_test_ctx(settings=settings, env=env, http=http, clock=clock)
    ctx.models = make_model_client(ctx)
    return ctx, http


# --- Neon 4.4: the same-family switch on a cloud-routed draft check ---------------------------


def test_b4c_the_family_switch_sends_the_local_alternate_with_route_local(tmp_path, monkeypatch):
    """Neon 4.4 (model side): the switch to the alternate carries `route="local"`, on the local
    route and on a cloud route whose check model shares the copy's family."""
    from portraits.models.draft_check import draft_check

    settings, _ = _cloud_settings(tmp_path, monkeypatch)
    proxy = B.same_family_cloud_check(settings)
    edit = settings.value("restore.edit_fallback.model")
    alternate = settings.value("models.steps")["draft_check"]["alternate"]

    ctx, stub = _stub_ctx([H21.canned("draft_pass")], settings=proxy)
    draft_check(ctx, H21.draft(), H21.viewing(), _opts(copy_model=edit))
    (request,) = stub.requests
    assert request.model == alternate
    assert request.route == "local"

    # the default local route switches the same way
    ctx, stub = _stub_ctx([H21.canned("draft_pass")])
    draft_check(ctx, H21.draft(), H21.viewing(), _opts(copy_model=edit))
    (request,) = stub.requests
    assert request.model == alternate
    assert request.route == "local"

    # no switch: the step's own model and route
    ctx, stub = _stub_ctx([H21.canned("draft_pass")])
    draft_check(ctx, H21.draft(), H21.viewing(), _opts())
    (request,) = stub.requests
    assert request.model is None
    assert request.route is None


def test_b4c_a_cloud_routed_draft_check_of_a_same_family_copy_goes_local_without_crashing(
    tmp_path, monkeypatch
):
    """Neon 4.4 (model side): with `draft_check` routed to the cloud and its cloud model of the
    copy's family, F-17's real client sends the alternate to the local server; it neither
    crashes (`unknown model id ... not in models.cloud.prices`) nor reaches OpenRouter."""
    from portraits.models.draft_check import draft_check

    settings, env = _cloud_settings(tmp_path, monkeypatch)
    proxy = B.same_family_cloud_check(settings)
    edit = settings.value("restore.edit_fallback.model")
    alternate = settings.value("models.steps")["draft_check"]["alternate"]
    cloud_check = settings.value("models.steps")["draft_check"]["cloud_model"]

    def respond(url, body, headers):
        if url.startswith("https://openrouter.ai/"):
            return H17.openrouter_answer(H21.canned("draft_pass"))
        return H17.llama_answer(H21.canned("draft_pass"))

    ctx, http = _client_ctx(proxy, env, respond)
    run_id = H17.add_run(ctx.db)
    verdict = draft_check(ctx, H21.draft(), H21.viewing(), _opts(copy_model=edit, run_id=run_id))

    assert len(http.posts) == 1
    post = http.posts[0]
    assert post["url"].startswith("http://127.0.0.1"), post["url"]
    assert post["body"]["model"] == alternate
    assert "Authorization" not in post["headers"]  # the key never goes to the local server
    assert verdict.passed is True
    assert verdict.model == alternate
    assert B.count(ctx.db, "spend") == 0
    (time_row,) = B.rows(ctx.db, "worker_time")
    assert time_row["backend"] == "local"
    assert time_row["model"] == alternate
    assert time_row["run_id"] == run_id

    # a copy of another family keeps the cloud route and the step's cloud model
    image_model = settings.value("models.cloud.image_model")
    draft_check(
        ctx,
        H21.draft("ernest-holmes"),
        H21.viewing("ernest-holmes"),
        _opts(copy_model=image_model, run_id=run_id),
    )
    assert len(http.posts) == 2
    assert http.posts[1]["url"].startswith("https://openrouter.ai/")
    assert http.posts[1]["body"]["model"] == cloud_check


# --- Neon 4.7.3: a criterion passes only with pass true and a score of 4 or more --------------


@pytest.mark.parametrize(
    ("score", "passes"), [(1, False), (2, False), (3, False), (4, True), (5, True)]
)
def test_b4c_a_criterion_passes_only_when_pass_is_true_and_the_score_is_at_least_4(score, passes):
    """Neon 4.7.3: `{"score": 2, "pass": true}` contradicts `draftcheck.md` ("pass means 4 or
    5"); code takes the stricter reading, so the criterion fails and the draft with it."""
    from portraits.models.draft_check import draft_check

    answer = H21.canned("draft_pass")
    answer["likeness"] = {"score": score, "pass": True, "note": "the face is soft"}
    answer["pass"] = True
    ctx, _ = _stub_ctx([answer])

    verdict = draft_check(ctx, H21.draft(), H21.viewing(), _opts())

    assert verdict.criteria["likeness"].score == score
    assert verdict.criteria["likeness"].passed is passes
    assert verdict.record["criteria"]["likeness"]["pass"] is passes
    assert verdict.passed is passes
    assert verdict.record["pass"] is passes
    assert verdict.failed == ([] if passes else ["likeness"])


def test_b4c_a_low_scored_try_again_criterion_fails_even_when_marked_pass():
    """Neon 4.7.3: the note's `try_again` criterion follows the same rule."""
    from portraits.models.draft_check import draft_check

    answer = H21.canned("draft_pass_with_try_again")
    answer["try_again"] = {"score": 2, "pass": True, "note": "the ear is still cut"}
    ctx, _ = _stub_ctx([answer])

    verdict = draft_check(
        ctx, H21.draft(), H21.viewing(), _opts(note="the line cuts off the left ear")
    )

    assert verdict.criteria["try_again"].passed is False
    assert verdict.failed == ["try_again"]
    assert verdict.passed is False


# --- Neon 4.7.4 and F-62: the compare mode's family, run and budget ---------------------------


def test_b4c_compare_with_target_takes_copy_model_run_id_and_budget():
    """Neon 4.7.4 and F-62: `compare_with_target` applies the family switch for `copy_model`
    and carries `run_id` and `budget` into its request; by default none of it."""
    from portraits.models.draft_check import compare_with_target

    tid = "emilie-cady"
    ctx, stub = _stub_ctx([H21.canned("compare_pass")])
    s = ctx.settings
    families = s.value("models.families")
    edit = s.value("restore.edit_fallback.model")
    alternate = s.value("models.steps")["draft_check"]["alternate"]

    compare_with_target(ctx, H21.draft(tid, 500), H21.target(tid))
    compare_with_target(
        ctx, H21.draft(tid, 500), H21.target(tid), copy_model=edit, run_id=7, budget="trial"
    )
    plain, switched = stub.requests

    assert plain.model is None
    assert plain.route is None
    assert plain.image_family is None
    assert plain.run_id is None
    assert plain.budget == "regular"

    assert switched.model == alternate
    assert switched.route == "local"
    assert switched.image_family == families[edit]
    assert switched.run_id == 7
    assert switched.budget == "trial"


@pytest.mark.parametrize("budget", ["trial", "trial_examples", "side_by_side"])
def test_b4c_a_cloud_compare_for_the_trial_or_side_by_side_is_charged_to_that_budget(
    budget, tmp_path, monkeypatch
):
    """F-62: "a compare call made for the trial or the side-by-side is charged to that budget"
    (RUN-04's named sub-budgets): the spend row's `budget` is the one given."""
    from portraits.models.draft_check import compare_with_target

    settings, env = _cloud_settings(tmp_path, monkeypatch)

    def respond(url, body, headers):
        assert url.startswith("https://openrouter.ai/"), url
        return H17.openrouter_answer(H21.canned("compare_pass"), cost=0.0123)

    ctx, http = _client_ctx(settings, env, respond)
    tid = "ernest-holmes"
    scores = compare_with_target(ctx, H21.draft(tid, 500), H21.target(tid), budget=budget)

    assert scores.passed is True
    assert len(http.posts) == 1
    (row,) = B.rows(ctx.db, "spend")
    assert row["budget"] == budget
    assert row["step"] == "draft_check"
    assert row["dollars"] == pytest.approx(0.0123)
