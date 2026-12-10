"""F-21 acceptance tests, part 1: the draft check (PIP-09, PIP-22, PIP-24).

The local vision model judges a draft (`white-1000`) on five criteria against its original. The
card's main example (a canned answer passing all five passes the draft, its scores and notes
recorded), its failure example (an answer failing one criterion fails the draft), and its checks:
the request's images and their order and limits, pass only when every criterion passes, a
`try_again` note as an extra criterion, the alternate check model for a copy made by the check
model's family, and a malformed answer asked again once. The compare mode is in
`test_f21_compare.py`.

Shapes these tests fix (the card names the functions; where it's silent, the plainest choice):

`portraits.models.draft_check`:
- `DraftCheckOptions`, a dataclass built with keywords, every field optional: `note` (the
  library's `try_again` note, str or None; default None), `copy_model` (the model id, as
  `models.families` names it, of the image model that made the draft's enhanced copy:
  `restore.edit_fallback.model` for the edit fallback, `models.cloud.image_model` for the
  cloud edit; None for the local chain or no copy; default None), `attempt` (int, default 0),
  `teacher_id` and `run_id` (default None; passed on to the request for the ledgers).
- `draft_check(ctx, draft, original, opts) -> DraftVerdict`:
  - `draft`: the draft's `white-1000`, an H x W x 4 uint8 RGBA array (F-41's `images`);
  - `original`: image bytes, normally the original's viewing copy (OUT-05, F-39's
    `viewing_copy`), but any picture F-39's `decode_image` reads (a TIFF too); it is always
    sent as an 8-bit PNG at most `max_model_image_px` and under 5 MB (F-39's `model_image`),
    never as given when that's not such a PNG.
- `DraftVerdict` (read by attribute): `passed` (bool: True exactly when every criterion's
  `pass` is true; the answer's own top-level `pass` is not trusted), `criteria` (a mapping from
  each criterion's name, `outline`, `cutout`, `texture`, `likeness`, `crop`, plus `try_again`
  when a note was given, to an object with `score` (int), `passed` (bool) and `note` (str)),
  `failed` (list of the names of the failed criteria, in the order above), `notes` (str, the
  answer's `notes`), `model` (str, the model that answered: the `ModelAnswer`'s `model`) and
  `record` (a JSON-serialisable dict for the portrait's record, F-04's `portraits.checks`:
  `pass`, `criteria` = {name: {`score`, `pass`, `note`}}, `notes`, `model`, `prompt`
  (`"draftcheck.md"`) and `prompt_version` (`"1"`)).
- `DRAFTCHECK_SCHEMA`: the JSON schema (a dict) of `draftcheck.md`'s answer: an object whose
  required properties are the five criteria, `pass` (boolean) and `notes` (string); each
  criterion an object with required `score` (integer 1 to 5), `pass` (boolean) and `note`
  (string).

How it works (fixed here):
- The model is reached only through `ctx.models.call_json(request)` (F-17's `ModelClient` on the
  workstation; F-17's `stub_model_client` in tests), with one F-17 `ModelRequest`:
  `step="draft_check"`, `prompt_name="draftcheck.md"`, `prompt_version="1"` (the prompt's own
  "draftcheck v1"), `text` holding the prompt's text below its `---` line (the header above it,
  "Send, in this order: ...", is not sent), `teacher_id`, `run_id` and `attempt` from `opts`.
- **The images, in this order (PIP-09):** (1) the original as above; (2) the draft laid over
  the settings' `check_page_rgb`, opaque, at its own size; (3)-(5) the owner's three targets
  (`design/portraits/targets/*.png`), each laid over the same colour at its own size, in any
  order. "Laid over" is ordinary alpha compositing (within 2 levels).
- **Without a note** the request's `schema` is `DRAFTCHECK_SCHEMA` and its `note` is None.
  **With a note** the request's `note` is the note (so F-17's step cache keys on it), its text
  holds the note, and its schema is `DRAFTCHECK_SCHEMA` with one more required criterion,
  `try_again`, of the same shape; the verdict then has six criteria.
- **The family rule (PIP-09, PIP-24, ruled):** with `opts.copy_model`, the request's
  `image_family` is that model's family (`models.families`). When that family is the family of
  the check model the step would use (`models.local.model` on the local route), the request's
  `model` is `models.steps.draft_check.alternate` (Gemma 4 31B against Qwen-Image-Edit);
  otherwise `model` is None (the step's own model). Without a copy model, `image_family` and
  `model` are None.
- Model errors (`ModelUnavailable`, `ModelAnswerInvalid`, ...) are not caught: F-17 asks a
  malformed answer again once, and a second bad one stops the job without a verdict (it is
  not a failed draft, PIP-24).
- The prompt `src/portraits/models/prompts/draftcheck.md` is byte-for-byte
  `prototype/prompts/draftcheck.md`.

Fixtures: `tests/fixtures/f21/` (hand-made canned answers; helpers that read the prototype's
`white-1000` drafts, the owner's originals and targets in place). The tests that go through
F-17's real client use F-17's `RecordingHttp` and llama-server answer shape (read-only); no
socket is opened and no model is called.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import jsonschema
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
PROMPT = ROOT / "src" / "portraits" / "models" / "prompts" / "draftcheck.md"
PROTOTYPE_PROMPT = ROOT / "prototype" / "prompts" / "draftcheck.md"
NOTE = "the line cuts off the left ear"


def _load_helpers():
    path = ROOT / "tests" / "fixtures" / "f21" / "f21_helpers.py"
    spec = importlib.util.spec_from_file_location("f21_helpers", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


H = _load_helpers()


def _stub_ctx(answers, **parts):
    from portraits.context import make_test_ctx
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"draft_check": answers})
    return make_test_ctx(models=stub, **parts), stub


def _opts(**kw):
    from portraits.models.draft_check import DraftCheckOptions

    return DraftCheckOptions(**kw)


def _real_ctx(tmp_path, monkeypatch, answers):
    """F-17's real client over its RecordingHttp; `answers` (llama-server content, a dict or a
    str) are given in order, the last repeating."""
    from portraits.context import make_test_ctx
    from portraits.models.client import make_model_client

    h17 = H.f17()
    settings, env = h17.settings_and_env(tmp_path, monkeypatch)
    clock = h17.FakeClock()
    given = []

    def respond(url, body, headers):
        answer = answers[min(len(given), len(answers) - 1)]
        given.append(answer)
        return h17.llama_answer(answer)

    http = h17.RecordingHttp(respond, clock=clock)
    ctx = make_test_ctx(settings=settings, env=env, http=http, clock=clock)
    ctx.models = make_model_client(ctx)
    return ctx, http


def _failing(name: str) -> dict:
    """`draft_pass` with one criterion failed; the answer still claims the draft passes."""
    answer = H.canned("draft_pass")
    answer[name] = {"score": 2, "pass": False, "note": f"{name} is not right"}
    answer["pass"] = True
    return answer


# --- the main example: all five pass, scores and notes recorded ------------------------------


def test_f21_canned_answers_pass_only_when_all_five_pass_and_scores_and_notes_are_recorded():
    from portraits.models.draft_check import draft_check

    canned = H.canned("draft_pass")
    ctx, stub = _stub_ctx([canned])
    verdict = draft_check(ctx, H.draft(), H.viewing(), _opts())

    assert verdict.passed is True
    assert verdict.failed == []
    assert set(verdict.criteria) == set(H.CRITERIA)
    for name in H.CRITERIA:
        assert verdict.criteria[name].score == canned[name]["score"]
        assert verdict.criteria[name].passed is True
        assert verdict.criteria[name].note == canned[name]["note"]
    assert verdict.notes == canned["notes"]
    assert len(stub.requests) == 1

    record = json.loads(json.dumps(verdict.record))  # JSON-serialisable, for portraits.checks
    assert record["pass"] is True
    assert record["prompt"] == "draftcheck.md"
    assert record["prompt_version"] == "1"
    assert record["notes"] == canned["notes"]
    assert record["model"] == verdict.model
    assert set(record["criteria"]) == set(H.CRITERIA)
    for name in H.CRITERIA:
        assert record["criteria"][name] == {
            "score": canned[name]["score"],
            "pass": True,
            "note": canned[name]["note"],
        }


# --- the failure example: one criterion fails ------------------------------------------------


@pytest.mark.parametrize("name", H.CRITERIA)
def test_f21_an_answer_failing_one_criterion_fails_the_draft(name):
    from portraits.models.draft_check import draft_check

    answer = _failing(name)
    ctx, _ = _stub_ctx([answer])
    verdict = draft_check(ctx, H.draft(), H.viewing(), _opts())

    assert verdict.passed is False  # the answer's own "pass": true is not trusted
    assert verdict.failed == [name]
    assert verdict.criteria[name].passed is False
    assert verdict.criteria[name].score == 2
    assert verdict.criteria[name].note == f"{name} is not right"
    record = json.loads(json.dumps(verdict.record))
    assert record["pass"] is False
    assert record["criteria"][name]["pass"] is False
    assert record["criteria"][name]["note"] == f"{name} is not right"


# --- the request: its images, their order and their limits ------------------------------------


def test_f21_the_request_carries_the_original_the_draft_on_check_page_rgb_then_the_three_examples():
    from portraits.models.draft_check import DRAFTCHECK_SCHEMA, draft_check

    view = H.viewing()
    draft = H.draft()
    ctx, stub = _stub_ctx([H.canned("draft_pass")])
    draft_check(ctx, draft, view, _opts(teacher_id="charles-fillmore", run_id=7, attempt=0))

    (request,) = stub.requests
    assert request.step == "draft_check"
    assert request.prompt_name == "draftcheck.md"
    assert request.prompt_version == "1"
    assert request.schema == DRAFTCHECK_SCHEMA
    assert request.note is None
    assert request.image_family is None
    assert request.model is None
    assert request.teacher_id == "charles-fillmore"
    assert request.run_id == 7
    assert request.attempt == 0
    body = PROTOTYPE_PROMPT.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip()
    assert body in request.text
    assert "Send, in this order" not in request.text  # the header above the line is not sent

    images = list(request.images)
    assert len(images) == 5

    # (1) the original's viewing copy
    want = np.asarray(H.decode(view).convert("RGB"), np.float64)
    got = np.asarray(H.decode(images[0]).convert("RGB"), np.float64)
    assert got.shape == want.shape
    np.testing.assert_allclose(got, want, atol=2)

    # (2) the draft on the dark page colour (28, 30, 38), at its own size
    got = H.sent_rgb(images[1])
    assert got.shape == (1000, 1000, 3)
    np.testing.assert_allclose(got, H.on_page(draft), atol=2)
    clear = draft[..., 3] == 0
    assert clear.any()
    np.testing.assert_allclose(got[clear].mean(axis=0), H.PAGE, atol=1)

    # (3)-(5) the owner's three examples on the same colour, each once
    remaining = {tid: H.on_page(H.target(tid)) for tid in H.EXAMPLES}
    for png in images[2:]:
        got = H.sent_rgb(png)
        match = [
            tid
            for tid, want in remaining.items()
            if want.shape == got.shape and np.abs(got - want).max() <= 2
        ]
        assert match, f"image of {got.shape} is none of the remaining targets {list(remaining)}"
        del remaining[match[0]]
    assert remaining == {}


def test_f21_every_image_is_an_8_bit_png_at_most_1600_px_and_under_5_mb():
    from portraits.models.draft_check import draft_check

    # A 2,400 x 1,800 noisy TIFF given as the original: too large in pixels and, as noise,
    # still over 5 MB as a PNG at 1,600 px. It must never go out as a TIFF or at that size.
    tiff = H.noisy_tiff(2400, 1800)
    ctx, stub = _stub_ctx([H.canned("draft_pass")])
    draft_check(ctx, H.draft(), tiff, _opts())

    (request,) = stub.requests
    assert len(request.images) == 5
    for i, png in enumerate(request.images):
        assert isinstance(png, (bytes, bytearray)), f"image {i + 1} isn't bytes"
        assert not bytes(png).startswith((b"II*\x00", b"MM\x00*")), f"image {i + 1} is a TIFF"
        width, height, depth, _ = H.ihdr(bytes(png))
        assert depth == 8, f"image {i + 1} is {depth}-bit"
        assert max(width, height) <= 1600, f"image {i + 1} is {width} x {height}"
        assert len(png) < H.MAX_BYTES, f"image {i + 1} is {len(png)} bytes"
        assert H.decode(bytes(png)).format == "PNG"

    width, height, _, _ = H.ihdr(bytes(request.images[0]))
    assert abs(width / height - 2400 / 1800) < 0.01  # the original's shape is kept


def test_f21_the_page_colour_comes_from_the_settings(tmp_path, monkeypatch):
    from portraits.models.draft_check import draft_check

    page = [200, 40, 90]
    settings, _ = H.f17().settings_and_env(
        tmp_path, monkeypatch, overrides={"check_page_rgb": page}
    )
    draft = H.draft()
    ctx, stub = _stub_ctx([H.canned("draft_pass")], settings=settings)
    draft_check(ctx, draft, H.viewing(), _opts())

    (request,) = stub.requests
    np.testing.assert_allclose(H.sent_rgb(request.images[1]), H.on_page(draft, page), atol=2)
    wanted = [H.on_page(H.target(tid), page) for tid in H.EXAMPLES]
    for png in request.images[2:]:
        got = H.sent_rgb(png)
        assert any(w.shape == got.shape and np.abs(got - w).max() <= 2 for w in wanted)


# --- the schema and the prompt ---------------------------------------------------------------


def test_f21_the_schema_takes_the_prompts_answer_and_refuses_a_malformed_one():
    from portraits.models.draft_check import DRAFTCHECK_SCHEMA

    jsonschema.validate(H.canned("draft_pass"), DRAFTCHECK_SCHEMA)
    jsonschema.validate(_failing("crop"), DRAFTCHECK_SCHEMA)

    missing = H.canned("draft_pass")
    del missing["likeness"]
    no_notes = H.canned("draft_pass")
    del no_notes["notes"]
    high = H.canned("draft_pass")
    high["texture"]["score"] = 7
    wordy = H.canned("draft_pass")
    wordy["outline"]["pass"] = "yes"
    no_note = H.canned("draft_pass")
    del no_note["cutout"]["note"]
    for bad in (missing, no_notes, high, wordy, no_note):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, DRAFTCHECK_SCHEMA)


def test_f21_the_prompt_file_is_the_prototypes_byte_for_byte():
    assert PROMPT.read_bytes() == PROTOTYPE_PROMPT.read_bytes()


# --- a try_again note ------------------------------------------------------------------------


def test_f21_a_try_again_note_becomes_an_extra_criterion():
    from portraits.models.draft_check import DRAFTCHECK_SCHEMA, draft_check

    ctx, stub = _stub_ctx([H.canned("draft_pass_with_try_again")])
    verdict = draft_check(ctx, H.draft(), H.viewing(), _opts(note=NOTE))

    (request,) = stub.requests
    assert request.note == NOTE
    assert NOTE in request.text
    schema = request.schema
    assert "try_again" in schema["required"]
    assert schema["properties"]["try_again"] == DRAFTCHECK_SCHEMA["properties"]["outline"]
    for name in H.CRITERIA:
        assert name in schema["required"]
    jsonschema.validate(H.canned("draft_pass_with_try_again"), schema)
    without = H.canned("draft_pass_with_try_again")
    del without["try_again"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(without, schema)
    assert "try_again" not in DRAFTCHECK_SCHEMA["properties"]  # the base schema is unchanged

    assert verdict.passed is True
    assert set(verdict.criteria) == {*H.CRITERIA, "try_again"}
    assert verdict.criteria["try_again"].note == "the line no longer cuts off the left ear"
    assert "try_again" in verdict.record["criteria"]

    # the five passing and the note's criterion failing fails the draft
    ctx, _ = _stub_ctx([H.canned("draft_fail_try_again_only")])
    verdict = draft_check(ctx, H.draft(), H.viewing(), _opts(note=NOTE))
    assert verdict.passed is False
    assert verdict.failed == ["try_again"]
    assert verdict.record["criteria"]["try_again"]["pass"] is False


# --- the alternate check model for a copy made by the check model's family --------------------


def test_f21_an_edit_fallback_copy_is_checked_by_the_alternate_model_of_another_family():
    from portraits.context import make_test_ctx
    from portraits.models.draft_check import draft_check

    settings = make_test_ctx().settings
    families = settings.value("models.families")
    edit_model = settings.value("restore.edit_fallback.model")
    check_model = settings.value("models.local.model")
    alternate = settings.value("models.steps.draft_check.alternate")
    assert families[edit_model] == families[check_model]  # Qwen-Image-Edit against a Qwen checker
    assert families[alternate] != families[edit_model]

    ctx, stub = _stub_ctx([H.canned("draft_pass")])
    verdict = draft_check(ctx, H.draft(), H.viewing(), _opts(copy_model=edit_model, attempt=1))
    (request,) = stub.requests
    assert request.model == alternate
    assert request.image_family == families[edit_model]
    assert verdict.model == alternate
    assert verdict.record["model"] == alternate

    # a copy from the local chain (no image model) uses the step's own model
    ctx, stub = _stub_ctx([H.canned("draft_pass")])
    draft_check(ctx, H.draft(), H.viewing(), _opts(copy_model=None))
    (request,) = stub.requests
    assert request.model is None
    assert request.image_family is None

    # a copy from an image model of another family keeps the step's own model, but says so
    cloud_image = settings.value("models.cloud.image_model")
    assert families[cloud_image] != families[check_model]
    ctx, stub = _stub_ctx([H.canned("draft_pass")])
    draft_check(ctx, H.draft(), H.viewing(), _opts(copy_model=cloud_image))
    (request,) = stub.requests
    assert request.model is None
    assert request.image_family == families[cloud_image]


def test_f21_the_record_names_the_model_used_on_the_wire(tmp_path, monkeypatch):
    from portraits.models.draft_check import draft_check

    ctx, http = _real_ctx(tmp_path, monkeypatch, [H.canned("draft_pass")])
    s = ctx.settings
    edit_model = s.value("restore.edit_fallback.model")
    alternate = s.value("models.steps.draft_check.alternate")
    check_model = s.value("models.local.model")

    verdict = draft_check(ctx, H.draft(), H.viewing(), _opts(copy_model=edit_model))
    assert len(http.posts) == 1
    assert http.posts[0]["body"]["model"] == alternate
    assert verdict.model == alternate
    assert verdict.record["model"] == alternate
    assert len(H.f17().image_parts(http.posts[0]["body"])) == 5

    verdict = draft_check(ctx, H.draft("ernest-holmes"), H.viewing("ernest-holmes"), _opts())
    assert len(http.posts) == 2
    assert http.posts[1]["body"]["model"] == check_model
    assert verdict.model == check_model
    assert verdict.record["model"] == check_model


# --- a malformed answer is asked again once (F-17) --------------------------------------------


def test_f21_a_malformed_answer_is_asked_again_once(tmp_path, monkeypatch):
    from portraits.models.draft_check import draft_check

    no_crop = H.canned("draft_pass")
    del no_crop["crop"]  # parses, but fails the schema
    ctx, http = _real_ctx(tmp_path, monkeypatch, [no_crop, H.canned("draft_pass")])

    verdict = draft_check(ctx, H.draft(), H.viewing(), _opts())
    assert len(http.posts) == 2
    assert verdict.passed is True
    assert set(verdict.criteria) == set(H.CRITERIA)


def test_f21_a_second_malformed_answer_stops_without_a_verdict(tmp_path, monkeypatch):
    from portraits.models.client import ModelAnswerInvalid
    from portraits.models.draft_check import draft_check

    ctx, http = _real_ctx(tmp_path, monkeypatch, ["the draft looks fine to me", "{not json"])
    before = H.f17().count(ctx.db, "step_cache")

    with pytest.raises(ModelAnswerInvalid):
        draft_check(ctx, H.draft(), H.viewing(), _opts())
    assert len(http.posts) == 2  # asked again once, and no more
    assert H.f17().count(ctx.db, "step_cache") == before  # nothing kept from the bad answers
