"""F-18 acceptance tests: the pre-check (PIP-02, PIP-22, PIP-24).

The local vision model is asked whether an original can be used, from its preview; code decides
first where it can. Covers the card's main example (a canned pass comes back parsed, the face box
in the original's pixels, the printed screen from code), its failure example (a caption naming
someone else fails) and its ten checks, one test each (named with the check's words).

Shapes these tests fix (the card names the functions; where it is silent, the plainest choice):

`portraits.models.precheck`:
- `precheck(ctx, candidate) -> PrecheckVerdict`.
- A *candidate* is any object with these attributes, read by name; nothing else is read:
  - `candidate_id` (str, for logs);
  - `teacher_id` (str): the teacher in F-04's `teachers` table (`ctx.db`), whose `name` and
    `aliases` (a JSON list) the caption is matched against;
  - `preview` (bytes): the preview file as fetched from the source (PIP-21), any format F-39's
    `decode_image` reads (JPEG, PNG, TIFF, WebP);
  - `width`, `height` (int or None): the original's full size from the source's metadata
    (Commons `imageinfo`, IIIF `info.json`); None when the source gave none;
  - `run_id` (int or None): the run making the portrait (a `runs` row), passed into the
    `ModelRequest`, since F-17 refuses a regular cloud call without one (conductor's ruling,
    2026-12-10). A candidate without the attribute counts as None.
- `PRECHECK_SCHEMA`: the JSON schema (a dict, valid Draft 2020-12) of `precheck.md` v2's answer:
  an object requiring all twelve fields (`one_person`, `face_fully_visible`, `face_box` (four
  numbers), `caption_text` (string or null), `caption_names` (string or null), `damage` (`none`,
  `light`, `heavy`), `medium` (`photograph`, `engraving`, `drawing`, `painting`, `other`),
  `printed_dot_pattern`, `estimated_age` (integer or null), `age_range` (two integers, or
  null), `verdict` (`pass`, `fail`), `reasons` (list of strings)).
- `PrecheckVerdict`, with attributes:
  - `verdict` (`"pass"` or `"fail"`) and `passed` (bool, `verdict == "pass"`);
  - `reasons` (list of str): the model's reasons, then code's own; `[]` on a pass;
  - `face_box_fraction`: the model's `face_box`, four floats 0..1 (`[x0, y0, x1, y1]`);
  - `face_box_px`: that box in the ORIGINAL's pixels, `[x0 * width, y0 * height, x1 * width,
    y1 * height]` with the width and height the source gave (never the preview's), or None
    when the source gave no size;
  - `size_check_pending` (bool): True when the source gave no size, so `min_face_px` must be
    checked again on the downloaded original before the enhance step (F-23 does it);
  - `one_person`, `face_fully_visible`, `damage`, `medium`, `estimated_age`, `age_range`,
    `caption_text`, `caption_names`: the answer's fields as parsed;
  - `printed_screen` (bool): code's finding, F-13's `detect_screen` on the decoded preview's
    grey with the recipe's settings (`ctx.settings.recipe`), non-empty peaks meaning a screen;
  - `model_printed_dot_pattern` (bool): the model's `printed_dot_pattern`, recorded beside it
    and never used in its place;
  - `answer` (dict): the model's parsed answer as it came;
  - `as_dict()`: a JSON-serialisable dict holding every attribute above but `answer` (for the
    candidate's `precheck` column).
- **The verdict** is `pass` only when the model's `verdict` is `pass` and `one_person` and
  `face_fully_visible` are true and `damage` isn't `heavy` (PIP-02's confirmations), and code's
  checks pass:
  - the face is at least `ctx.settings.recipe["min_face_px"]` (90) of the original's pixels
    wide, `(x1 - x0) * width`, whatever the model said; a reason naming `min_face_px` otherwise.
    With no size from the source this check isn't made (`size_check_pending`);
  - a `caption_names` that names someone other than the teacher fails, with a reason holding the
    name the caption gives. It names the teacher when, compared case-insensitively and ignoring
    punctuation and extra spaces, it is the teacher's `name` or one of the `aliases`. These tests
    use only exact names, aliases, a case and punctuation variant, and other people's full
    names (one sharing the teacher's surname). A null `caption_names` fails nothing;
  - the `medium` is in the setting `allowed_media`; otherwise a reason naming `allowed_media`
    and the medium. By default every medium passes (D-47).
  A printed screen fails nothing.

How it works (fixed here):
- The model is reached only through `ctx.models.call_json(request)` (F-17's `ModelClient`; the
  stub in tests), with one F-17 `ModelRequest`: `step="precheck"`, `prompt_name="precheck.md"`,
  `prompt_version="2"`, `schema=PRECHECK_SCHEMA`, `images` = one image, `teacher_id` and
  `run_id` = the candidate's, `note=None`, `attempt=0`, no `image_family`, no `model` (so the
  step's route in `models.steps.precheck.route` picks the backend: local by default), and `text`
  holding the prompt's text below its `---` line, as its *Send:* line says (the header isn't
  sent).
- **The image (PIP-22):** the preview decoded (F-39's `decode_image`) and re-encoded by F-39's
  `model_image(picture, max_model_image_px)`: an 8-bit PNG at most 1,600 px on its long side,
  aspect kept, never enlarged; never a TIFF, never the original.
- **The cache:** F-17's client's step cache (it keys on the image, step, model, prompt version,
  note and attempt), so the same candidate pre-checked again makes no call; the request must be
  the same each time.
- Model errors (`ModelUnavailable`, `ModelAnswerInvalid`, `CapReached`, ...) are not caught.
- The prompt `src/portraits/models/prompts/precheck.md` is byte-for-byte
  `prototype/prompts/precheck.md` (v2), apart from a line holding *Model:* (v2 has none).

Fixtures: `tests/fixtures/f18/canned_verdicts.json` (hand-made answers in the prompt's shape)
and `tests/fixtures/f18/f18_helpers.py` (candidates, previews made in memory, teachers,
contexts); F-13's and F-17's helpers, read-only; the owner's originals read in place from
`prototype/parity/inputs/`. No model is called and no socket is opened.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "f18"
PROMPT = ROOT / "src" / "portraits" / "models" / "prompts" / "precheck.md"
PROTOTYPE_PROMPT = ROOT / "prototype" / "prompts" / "precheck.md"


def _helpers():
    name = "f18_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "f18_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


H = _helpers()


def _prompt_body() -> str:
    return PROTOTYPE_PROMPT.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip()


def _approx_box(got, want, tol=1.0):
    assert got is not None, "no face box in pixels"
    assert len(got) == 4
    for g, w in zip(got, want, strict=True):
        assert abs(float(g) - w) <= tol, (got, want)


# --- the main example -----------------------------------------------------------------------


def test_f18_main_example_a_canned_pass_comes_back_parsed_box_in_pixels_screen_from_code():
    from portraits.models.precheck import PrecheckVerdict, precheck

    answer = H.canned("pass")  # the model says: no printed dot pattern
    ctx, stub = H.stub_ctx([answer])
    cand = H.candidate(H.example_preview("charles-fillmore"), width=1000, height=1400)

    v = precheck(ctx, cand)

    assert isinstance(v, PrecheckVerdict)
    assert v.verdict == "pass" and v.passed is True
    assert v.reasons == []
    _approx_box(v.face_box_px, [300, 224, 620, 728])
    assert v.size_check_pending is False
    assert v.printed_screen is True  # Fillmore's original is a printed screen (F-13)
    assert v.model_printed_dot_pattern is False
    assert len(stub.requests) == 1


# --- check 1: canned verdicts drive pass and fail ---------------------------------------------


def test_f18_canned_verdicts_drive_pass_and_fail_and_a_fail_comes_back_with_its_reasons():
    from portraits.models.precheck import precheck

    preview = H.example_preview("ernest-holmes")

    ctx, _ = H.stub_ctx([H.canned("pass", caption_text=None, caption_names=None)])
    good = precheck(ctx, H.candidate(preview, teacher_id="ernest-holmes"))
    assert good.verdict == "pass" and good.passed is True
    assert good.reasons == []

    bad_answer = H.canned("fail_two_people")
    ctx, _ = H.stub_ctx([bad_answer])
    bad = precheck(ctx, H.candidate(preview, teacher_id="ernest-holmes"))
    assert bad.verdict == "fail" and bad.passed is False
    for reason in bad_answer["reasons"]:
        assert reason in bad.reasons
    assert bad.one_person is False


def test_f18_a_pass_contradicted_by_its_own_fields_fails():
    """PIP-02's confirmations are checked by code too: a `pass` with heavy damage fails."""
    from portraits.models.precheck import precheck

    ctx, _ = H.stub_ctx([H.canned("pass_but_heavy_damage")])
    v = precheck(ctx, H.candidate(H.clean_preview()))
    assert v.verdict == "fail" and v.passed is False
    assert v.reasons, "a fail comes back with its reasons"
    assert v.damage == "heavy"


def test_f18_a_model_that_does_not_answer_is_not_caught_and_nothing_is_cached():
    from portraits.models.client import ModelUnavailable
    from portraits.models.precheck import precheck

    ctx, _ = H.stub_ctx([ModelUnavailable("stand-in: not answering")])
    before = H.count(ctx.db, "step_cache")
    with pytest.raises(ModelUnavailable):
        precheck(ctx, H.candidate(H.clean_preview()))
    assert H.count(ctx.db, "step_cache") == before


# --- check 2: the step's backend, the schema forced, every field parsed -----------------------


def test_f18_the_request_goes_to_the_steps_backend_with_precheck_schema_forced_every_field_parsed(
    tmp_path, monkeypatch
):
    from portraits.models.precheck import PRECHECK_SCHEMA, precheck

    h17 = H.f17()
    answer = H.canned("pass")
    ctx, http = H.client_ctx(tmp_path, monkeypatch, lambda u, b, hd: h17.llama_answer(answer))

    v = precheck(ctx, H.candidate(H.example_preview("charles-fillmore")))

    # local by default: the settings' endpoint, the schema forced
    (post,) = http.posts
    endpoint = str(ctx.settings.value("models.local.endpoint")).rstrip("/")
    assert post["url"] == endpoint + "/chat/completions"
    fmt = post["body"]["response_format"]
    assert fmt["type"] == "json_schema"
    assert fmt["json_schema"]["schema"] == json.loads(json.dumps(PRECHECK_SCHEMA))
    assert _prompt_body() in h17.text_of(post["body"])
    assert "Send:" not in h17.text_of(post["body"])

    # every field of the answer, parsed
    assert v.answer == answer
    assert v.one_person is True
    assert v.face_fully_visible is True
    assert [float(x) for x in v.face_box_fraction] == pytest.approx(answer["face_box"])
    assert v.caption_text == "Charles Fillmore"
    assert v.caption_names == "Charles Fillmore"
    assert v.damage == "light"
    assert v.medium == "photograph"
    assert v.model_printed_dot_pattern is False
    assert v.estimated_age == 55
    assert list(v.age_range) == [50, 62]
    assert v.verdict == "pass"
    assert v.reasons == []

    # the verdict can be recorded as JSON
    record = json.loads(json.dumps(v.as_dict()))
    for key in (
        "verdict",
        "passed",
        "reasons",
        "face_box_fraction",
        "face_box_px",
        "size_check_pending",
        "one_person",
        "face_fully_visible",
        "damage",
        "medium",
        "estimated_age",
        "age_range",
        "caption_text",
        "caption_names",
        "printed_screen",
        "model_printed_dot_pattern",
    ):
        assert key in record, key
    assert record["printed_screen"] is True
    assert record["model_printed_dot_pattern"] is False


_REFUSED = ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf")
_REFUSED += ("minLength", "maxLength", "maxItems")


def _wire_copy(schema):
    """`schema` without the keywords Anthropic's strict schemas refuse (and `minItems` above
    1), as the cloud request carries it (Neon 4.5)."""
    if isinstance(schema, list):
        return [_wire_copy(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {}
    for key, value in schema.items():
        if key in _REFUSED or (key == "minItems" and isinstance(value, int) and value > 1):
            continue
        if key == "properties":
            out[key] = {name: _wire_copy(sub) for name, sub in value.items()}
        else:
            out[key] = _wire_copy(value)
    return out


def test_f18_with_the_step_routed_to_the_cloud_the_request_goes_to_openrouter(
    tmp_path, monkeypatch
):
    from portraits.models.precheck import PRECHECK_SCHEMA, precheck

    h17 = H.f17()
    answer = H.canned("pass", caption_text=None, caption_names=None)
    ctx, http = H.client_ctx(
        tmp_path,
        monkeypatch,
        lambda u, b, hd: h17.openrouter_answer(answer),
        cloud=True,
        overrides={"models.steps.precheck.route": "cloud"},
    )
    run_id = H.start_run(ctx.db)

    v = precheck(ctx, H.candidate(H.clean_preview(), run_id=run_id))

    (post,) = http.posts
    assert post["url"].startswith("https://openrouter.ai/")
    assert post["body"]["model"] == ctx.settings.value("models.steps.precheck.cloud_model")
    schema = post["body"]["response_format"]["json_schema"]["schema"]
    # the wire copy drops the bounds Anthropic's strict schemas refuse (ruling 2026-12-10,
    # Neon 4.5): PRECHECK_SCHEMA without them; the answer is still checked against the full one
    assert schema == _wire_copy(json.loads(json.dumps(PRECHECK_SCHEMA)))
    assert v.verdict == "pass"

    # the request carried the candidate's run: the spend is booked to it, for the caps
    booked = ctx.db.execute("SELECT run_id, teacher_id, step FROM spend").fetchall()
    assert [tuple(r) for r in booked] == [(run_id, "charles-fillmore", "precheck")]


def test_f18_the_request_is_the_precheck_step_with_its_prompt_and_nothing_that_changes_the_route():
    from portraits.models.precheck import PRECHECK_SCHEMA, precheck

    ctx, stub = H.stub_ctx([H.canned("pass")])
    run_id = H.start_run(ctx.db)
    precheck(ctx, H.candidate(H.example_preview("charles-fillmore"), run_id=run_id))
    precheck(ctx, H.candidate(H.example_preview("charles-fillmore")))  # no run

    request, without_run = stub.requests
    assert request.run_id == run_id
    assert without_run.run_id is None
    assert request.step == "precheck"
    assert request.prompt_name == "precheck.md"
    assert str(request.prompt_version) == "2"
    assert request.schema == PRECHECK_SCHEMA
    assert len(request.images) == 1
    assert request.teacher_id == "charles-fillmore"
    assert request.note is None
    assert request.attempt == 0
    assert request.image_family is None
    assert request.model is None
    assert _prompt_body() in request.text
    assert "Send:" not in request.text  # the header above the line is not sent


def test_f18_precheck_schema_takes_the_prompts_answers_and_refuses_anything_else():
    from portraits.models.precheck import PRECHECK_SCHEMA

    jsonschema.Draft202012Validator.check_schema(PRECHECK_SCHEMA)
    validator = jsonschema.Draft202012Validator(PRECHECK_SCHEMA)
    for name, answer in H.all_canned().items():
        assert validator.is_valid(answer), name

    good = H.canned("pass")
    bad = [
        {**good, "verdict": "maybe"},
        {**good, "damage": "severe"},
        {**good, "medium": "photo"},
        {**good, "face_box": [0.1, 0.2, 0.3]},
        {**good, "reasons": "none"},
        {**good, "estimated_age": "fifty"},
    ]
    for field in good:
        bad.append({k: v for k, v in good.items() if k != field})  # each field is required
    for answer in bad:
        assert not validator.is_valid(answer), answer


# --- check 3: the face box in the original's pixels; a small face fails in code --------------


def test_f18_the_face_box_is_turned_into_the_originals_pixels_with_the_sources_width_and_height():
    from portraits.models.precheck import precheck

    # the preview is 250 x 350; the source says the original is 2,000 x 2,800
    answer = H.canned("pass", face_box=[0.4, 0.2, 0.46, 0.3], caption_names=None)
    ctx, _ = H.stub_ctx([answer])
    cand = H.candidate(H.example_preview("charles-fillmore"), width=2000, height=2800)

    v = precheck(ctx, cand)

    _approx_box(v.face_box_px, [800, 560, 920, 840])
    # 120 px wide in the original (15 px in the preview): it passes min_face_px
    assert v.verdict == "pass", v.reasons
    assert v.size_check_pending is False


def test_f18_a_face_under_min_face_px_fails_in_code_whatever_the_model_said():
    from portraits.models.precheck import precheck

    answer = H.canned("small_face")  # 0.08 of 1,000 px: 80 px, under 90; the model said pass
    assert answer["verdict"] == "pass"
    ctx, _ = H.stub_ctx([answer])

    v = precheck(ctx, H.candidate(H.clean_preview(), width=1000, height=1250))

    assert v.verdict == "fail" and v.passed is False
    _approx_box(v.face_box_px, [450, 375, 530, 500])
    assert any("min_face_px" in r for r in v.reasons), v.reasons

    # the same answer on a larger original passes: 0.08 of 2,000 px is 160 px
    ctx, _ = H.stub_ctx([answer])
    v = precheck(ctx, H.candidate(H.clean_preview(), width=2000, height=2500))
    assert v.verdict == "pass", v.reasons


# --- check 4: no size from the source --------------------------------------------------------


def test_f18_with_no_size_from_the_source_the_size_check_is_left_for_the_downloaded_original():
    from portraits.models.precheck import precheck

    ctx, _ = H.stub_ctx([H.canned("small_face")])
    v = precheck(ctx, H.candidate(H.clean_preview(), width=None, height=None))

    assert v.size_check_pending is True
    assert v.face_box_px is None
    assert [float(x) for x in v.face_box_fraction] == pytest.approx([0.45, 0.3, 0.53, 0.4])
    assert v.verdict == "pass", v.reasons  # not failed on a size it can't know
    assert json.loads(json.dumps(v.as_dict()))["size_check_pending"] is True


# --- check 5: the printed screen is decided by code ------------------------------------------


@pytest.mark.parametrize(
    ("preview", "screened"),
    [
        ("charles-fillmore", True),
        ("emilie-cady", True),
        ("ernest-holmes", False),
        ("synthetic-screen", True),
        ("synthetic-clean", False),
    ],
)
def test_f18_the_printed_screen_is_decided_by_code_and_the_models_answer_never_overrides_it(
    preview, screened
):
    from portraits.models.precheck import precheck

    if preview == "synthetic-screen":
        data = H.screened_print_preview()
    elif preview == "synthetic-clean":
        data = H.clean_preview()
    else:
        data = H.example_preview(preview)

    # the model says the opposite of the truth; code's finding stands, the model's is recorded
    answer = H.canned("pass", printed_dot_pattern=not screened, caption_names=None)
    ctx, _ = H.stub_ctx([answer])
    v = precheck(ctx, H.candidate(data))

    assert v.printed_screen is screened
    assert v.model_printed_dot_pattern is (not screened)
    assert v.verdict == "pass", v.reasons  # a printed screen fails nothing


# --- check 6: the image sent ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "size"),
    [("tiff16", (900, 1200)), ("big-jpeg", (1600, 1200)), ("example", (250, 350))],
)
def test_f18_the_request_carries_the_preview_as_an_8_bit_png_at_most_1600_px_never_a_tiff(
    kind, size
):
    from portraits.models.precheck import precheck

    preview = {
        "tiff16": H.tiff16_preview,
        "big-jpeg": H.big_jpeg_preview,
        "example": lambda: H.example_preview("charles-fillmore"),
    }[kind]()
    ctx, stub = H.stub_ctx([H.canned("pass", caption_names=None)])
    # the original is far larger: it is never what is sent
    precheck(ctx, H.candidate(preview, width=4000, height=5300))

    (request,) = stub.requests
    (png,) = request.images
    png = bytes(png)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert not png.startswith((b"II*\x00", b"MM\x00*"))
    img = H.decode(png)
    assert img.format == "PNG"
    assert img.mode in ("L", "RGB"), img.mode  # 8 bits per channel
    assert max(img.size) <= 1600
    assert abs(img.width - size[0]) <= 1 and abs(img.height - size[1]) <= 1, img.size
    assert len(png) < 5_000_000


def test_f18_the_image_goes_out_as_a_png_data_url_through_the_real_client(tmp_path, monkeypatch):
    from portraits.models.precheck import precheck

    h17 = H.f17()
    ctx, http = H.client_ctx(
        tmp_path, monkeypatch, lambda u, b, hd: h17.llama_answer(H.canned("pass"))
    )
    precheck(ctx, H.candidate(H.tiff16_preview()))

    (post,) = http.posts
    (url,) = h17.image_parts(post["body"])
    assert url.startswith("data:image/png;base64,")
    assert "image/tiff" not in json.dumps(post["body"])
    img = H.decode(base64.b64decode(url.split(",", 1)[1]))
    assert img.format == "PNG" and img.mode in ("L", "RGB")
    assert img.size == (900, 1200)


# --- check 7: a caption naming someone else fails (the failure example) ----------------------


def test_f18_failure_example_a_caption_naming_someone_else_fails():
    from portraits.models.precheck import precheck

    answer = H.canned("caption_someone_else")  # Myrtle Fillmore; the model said pass
    ctx, _ = H.stub_ctx([answer])

    v = precheck(ctx, H.candidate(H.example_preview("charles-fillmore")))

    assert v.verdict == "fail" and v.passed is False
    assert v.caption_names == "Myrtle Fillmore"
    assert v.caption_text == answer["caption_text"]
    assert any("Myrtle Fillmore" in r for r in v.reasons), v.reasons


@pytest.mark.parametrize(
    ("names", "passes"),
    [
        ("Charles Fillmore", True),
        ("Charles Sherlock Fillmore", True),  # an alias
        ("CHARLES  FILLMORE.", True),
        (None, True),
        ("Myrtle Fillmore", False),  # shares the surname
        ("H. Emilie Cady", False),
    ],
)
def test_f18_a_caption_is_matched_on_the_teachers_name_and_aliases(names, passes):
    from portraits.models.precheck import precheck

    ctx, _ = H.stub_ctx([H.canned("pass", caption_text=names, caption_names=names)])
    v = precheck(ctx, H.candidate(H.clean_preview(), teacher_id="charles-fillmore"))
    assert (v.verdict == "pass") is passes, (names, v.reasons)


# --- check 8: allowed_media ---------------------------------------------------------------------


def test_f18_allowed_media_excludes_engravings_when_set():
    from portraits.config import load_settings
    from portraits.models.precheck import precheck

    preview = H.example_preview("emilie-cady")

    # by default every medium passes (D-47)
    ctx, _ = H.stub_ctx([H.canned("engraving")])
    v = precheck(ctx, H.candidate(preview, teacher_id="emilie-cady"))
    assert v.verdict == "pass", v.reasons
    assert v.medium == "engraving"

    # with engravings turned off
    settings = load_settings(
        overrides={"allowed_media": ["photograph", "drawing", "painting", "other"]}
    )
    ctx, _ = H.stub_ctx([H.canned("engraving")], settings=settings)
    v = precheck(ctx, H.candidate(preview, teacher_id="emilie-cady"))
    assert v.verdict == "fail" and v.passed is False
    assert any("allowed_media" in r and "engraving" in r for r in v.reasons), v.reasons

    # a photograph still passes under the same setting
    ctx, _ = H.stub_ctx([H.canned("pass", caption_names=None)], settings=settings)
    assert precheck(ctx, H.candidate(preview, teacher_id="emilie-cady")).verdict == "pass"


# --- check 9: the step cache ---------------------------------------------------------------------


def test_f18_a_second_precheck_of_the_same_original_makes_no_call_the_step_cache(
    tmp_path, monkeypatch
):
    from portraits.models.precheck import precheck

    h17 = H.f17()
    answer = H.canned("pass")
    ctx, http = H.client_ctx(tmp_path, monkeypatch, lambda u, b, hd: h17.llama_answer(answer))
    cand = H.candidate(H.example_preview("charles-fillmore"), width=1000, height=1400)

    first = precheck(ctx, cand)
    cached = H.count(ctx.db, "step_cache")
    second = precheck(ctx, cand)

    assert len(http.posts) == 1, "the same original was asked again"
    assert H.count(ctx.db, "step_cache") == cached
    assert second.as_dict() == first.as_dict()

    # another preview is a new question
    precheck(ctx, H.candidate(H.example_preview("ernest-holmes"), teacher_id="ernest-holmes"))
    assert len(http.posts) == 2


# --- check 10: the prompt file -------------------------------------------------------------------


def test_f18_the_prompt_file_is_byte_for_byte_prototype_precheck_md_apart_from_its_model_line():
    assert PROMPT.is_file(), f"missing {PROMPT.relative_to(ROOT)}"
    ours = PROMPT.read_bytes().split(b"\n")
    theirs = PROTOTYPE_PROMPT.read_bytes().split(b"\n")
    assert theirs[0].startswith(b"# precheck v2")
    assert len(ours) == len(theirs)
    for i, (a, b) in enumerate(zip(ours, theirs, strict=True)):
        if b"Model:" in b:
            assert b"Model:" in a, f"line {i + 1} lost its Model: part"
            continue
        assert a == b, f"line {i + 1} differs from prototype/prompts/precheck.md"
