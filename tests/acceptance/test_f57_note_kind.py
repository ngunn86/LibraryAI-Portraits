"""F-57 acceptance tests: the kind of a library `try_again` note, judged by the local check model
(IN-06, the note's kind; PIP-24).

Shapes these tests fix (where the card is silent, the plainest choice, fixed here):

`portraits.models.note_kind`:
- `classify_note(ctx, note) -> NoteKind`. `note` is the library's text; `None`, `""` or only
  whitespace is an empty note.
- `NoteKind`, with `kind` (one of the strings `"restoration"`, `"crop"`, `"outline"`,
  `"other"`; a `StrEnum` comparing equal to them is fine) and `summary` (a str, the model's
  short summary; for an empty note any str).
- `NOTE_KIND_SCHEMA`: the JSON schema (a dict) of `note_kind.md`'s answer: an object whose
  required `kind` is one of the four kinds and whose required `summary` is a string.

How it works (fixed here):
- The model is reached only through `ctx.models.call_json(request)` (F-17's `ModelClient` on
  the workstation; `stub_model_client` in tests), with one F-17 `ModelRequest`:
  `step="note_kind"`, `prompt_name="note_kind.md"`, `prompt_version="2"`,
  `schema=NOTE_KIND_SCHEMA`, no `images`, `note` set to the note (so F-17's step cache keys
  on it), and `text` holding the note followed by the prompt's text below its `---` line, as
  the prompt's *Send:* line says (the header above the line is not sent).
- The step cache is F-17's: the same note twice reaches the model once, because the request is
  the same. A different note makes a new call.
- An empty note makes no call (and writes nothing) and is `restoration`: a plain try again.
- Model errors (`ModelUnavailable`, `ModelAnswerInvalid`, ...) are not caught here.
- The prompt `src/portraits/models/prompts/note_kind.md` is byte-for-byte
  `prototype/prompts/note_kind.md` (v2), apart from the line holding its *Model:* (which may
  name the settings' role instead of a model), as F-18's prompt rule says.

The step-cache test uses F-17's real client over F-17's `RecordingHttp`, answering in
llama-server's shape (F-17's fixtures, read-only): the cache lives in that client, and the stub
has none. No socket is opened and no model is called.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "f57"
PROMPT = ROOT / "src" / "portraits" / "models" / "prompts" / "note_kind.md"
PROTOTYPE_PROMPT = ROOT / "prototype" / "prompts" / "note_kind.md"

EAR = "the line cuts off the left ear"
ZOOM = "zoom in on the face"


def _f17_helpers():
    name = "f17_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "tests" / "fixtures" / "f17" / "f17_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _cases() -> list[dict]:
    data = json.loads((FIXTURES / "canned_answers.json").read_text(encoding="utf-8"))
    return data["cases"]


def _answer_for(text: str) -> dict:
    """The canned answer whose note is in the request's text."""
    for case in _cases():
        if case["note"] in (text or ""):
            return case["answer"]
    raise AssertionError(f"no canned answer for a request with text {text!r}")


def _stub_ctx(answers=None):
    from portraits.context import make_test_ctx
    from portraits.models.stub import stub_model_client

    if answers is None:
        answers = {"note_kind": lambda request: _answer_for(request.text)}
    stub = stub_model_client(answers)
    return make_test_ctx(models=stub), stub


def _count(db, table: str) -> int:
    return int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


# --- canned answers come back parsed, with the schema forced -------------------------------


def test_f57_canned_answers_for_each_kind_come_back_parsed_with_note_kind_schema_forced():
    from portraits.models.note_kind import NOTE_KIND_SCHEMA, NoteKind, classify_note

    ctx, stub = _stub_ctx()
    cases = _cases()
    assert sorted(c["answer"]["kind"] for c in cases) == ["crop", "other", "outline", "restoration"]

    for case in cases:
        result = classify_note(ctx, case["note"])
        assert isinstance(result, NoteKind)
        assert result.kind == case["answer"]["kind"], case["note"]
        assert result.summary == case["answer"]["summary"]

    assert len(stub.requests) == len(cases)
    for request in stub.requests:
        assert request.step == "note_kind"
        assert request.prompt_name == "note_kind.md"
        assert str(request.prompt_version) == "2"
        assert request.schema == NOTE_KIND_SCHEMA


def test_f57_main_example_the_ear_is_restoration_and_the_failure_example_zoom_is_crop():
    from portraits.models.note_kind import classify_note

    ctx, _ = _stub_ctx()
    assert classify_note(ctx, EAR).kind == "restoration"
    assert classify_note(ctx, ZOOM).kind == "crop"


def test_f57_note_kind_schema_takes_the_four_kinds_with_a_summary_and_nothing_else():
    import jsonschema

    from portraits.models.note_kind import NOTE_KIND_SCHEMA

    jsonschema.Draft202012Validator.check_schema(NOTE_KIND_SCHEMA)
    validator = jsonschema.Draft202012Validator(NOTE_KIND_SCHEMA)
    for case in _cases():
        assert validator.is_valid(case["answer"]), case["answer"]
    assert not validator.is_valid({"kind": "zoom", "summary": "closer"})
    assert not validator.is_valid({"kind": "crop"})  # no summary
    assert not validator.is_valid({"summary": "closer"})  # no kind
    assert not validator.is_valid({"kind": "crop", "summary": 3})


# --- text only -----------------------------------------------------------------------------


def test_f57_the_note_is_sent_as_text_only_with_no_image():
    from portraits.models.note_kind import classify_note

    ctx, stub = _stub_ctx()
    classify_note(ctx, EAR)

    assert len(stub.requests) == 1
    request = stub.requests[0]
    assert list(request.images or []) == []
    assert request.note == EAR  # so the step cache keys on the note
    assert EAR in request.text

    # the note, then the prompt's text below its `---` line; the header isn't sent
    assert "Decide what the note asks for." in request.text
    assert request.text.index(EAR) < request.text.index("Decide what the note asks for.")
    assert "Stubbed in tests" not in request.text


# --- the step cache ------------------------------------------------------------------------


def test_f57_the_same_note_twice_makes_one_call_the_step_cache(tmp_path, monkeypatch):
    from portraits.context import make_test_ctx
    from portraits.models.client import make_model_client
    from portraits.models.note_kind import NOTE_KIND_SCHEMA, classify_note

    h17 = _f17_helpers()
    settings, env = h17.settings_and_env(tmp_path, monkeypatch)
    clock = h17.FakeClock()
    http = h17.RecordingHttp(
        lambda url, body, headers: h17.llama_answer(_answer_for(h17.text_of(body))), clock=clock
    )
    ctx = make_test_ctx(settings=settings, env=env, http=http, clock=clock)
    ctx.models = make_model_client(ctx)

    first = classify_note(ctx, EAR)
    second = classify_note(ctx, EAR)
    assert len(http.posts) == 1
    assert first.kind == second.kind == "restoration"
    assert first.summary == second.summary

    # what went out: the schema forced, the note as text, no image
    body = http.posts[0]["body"]
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == NOTE_KIND_SCHEMA
    assert h17.image_parts(body) == []
    assert EAR in h17.text_of(body)

    # a different note is a new call
    assert classify_note(ctx, ZOOM).kind == "crop"
    assert len(http.posts) == 2


# --- an empty note -------------------------------------------------------------------------


@pytest.mark.parametrize("note", ["", "   \n\t", None], ids=["empty", "whitespace", "none"])
def test_f57_an_empty_note_makes_no_call_and_counts_as_restoration(note):
    from portraits.models.note_kind import classify_note

    ctx, stub = _stub_ctx(answers={})  # any call would raise KeyError
    cached_before = _count(ctx.db, "step_cache")

    result = classify_note(ctx, note)

    assert result.kind == "restoration"
    assert isinstance(result.summary, str)
    assert list(stub.requests) == []
    assert _count(ctx.db, "step_cache") == cached_before  # nothing written


# --- the prompt ----------------------------------------------------------------------------


def test_f57_the_prompt_is_the_prototypes_note_kind_v2_apart_from_its_model_line():
    assert PROMPT.is_file(), f"missing {PROMPT.relative_to(ROOT)}"
    ours = PROMPT.read_bytes().split(b"\n")
    theirs = PROTOTYPE_PROMPT.read_bytes().split(b"\n")
    assert len(ours) == len(theirs)
    for i, (a, b) in enumerate(zip(ours, theirs, strict=True)):
        if b"Model:" in b:
            assert b"Model:" in a, f"line {i + 1} lost its Model: part"
            continue
        assert a == b, f"line {i + 1} differs from prototype/prompts/note_kind.md"
    assert theirs[0].startswith(b"# note_kind v2")
