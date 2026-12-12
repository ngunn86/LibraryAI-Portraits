"""F-17 acceptance tests, part 4: the stub model client every later card's tests use (RUN-06).

Shapes these tests fix (in `src/portraits/models/stub.py`; where the card is silent, the
plainest choice, fixed here):

- `stub_model_client(answers) -> StubModelClient`. `answers` maps a step name to either
    - a list: each call for that step takes the next item, and once the list runs out its last
      item repeats; or
    - a function `fn(request) -> answer`.
  An answer is a dict (returned as the `ModelAnswer`'s `parsed`), bytes (returned by
  `call_image` as the `ImageAnswer`'s `image`), or an exception instance, which is raised (so a
  test can stub `ModelUnavailable`).
- `StubModelClient.call_json(request) -> ModelAnswer` (`backend` `"stub"`, `cache_hit` False,
  `cost_usd` 0, `raw_text` the answer's JSON text) and `call_image(request) -> ImageAnswer`,
  the same methods as F-17's `ModelClient`.
- `StubModelClient.requests`: every `ModelRequest` it was given, in order (the refused ones
  too).
- A step with no answer raises `KeyError` naming the step.
- No network, no key, no database: it is built from `answers` alone.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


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


def _request(step="precheck", **changes):
    from portraits.models.client import ModelRequest

    args = {
        "step": step,
        "prompt_name": f"{step}.md",
        "prompt_version": "2",
        "text": "canned",
        "schema": h.SCHEMA,
        "images": [h.png(32, 32, seed=1)],
    }
    args.update(changes)
    return ModelRequest(**args)


def test_f17_stub_model_client_gives_canned_answers_per_step_with_no_network_and_no_key():
    from portraits.models.stub import stub_model_client

    fail = {"verdict": "fail", "face_box": [0, 0, 0.1, 0.1]}
    seen_by_fn = []

    def note_kind(request):
        seen_by_fn.append(request.note)
        return {"kind": "crop" if "zoom" in (request.note or "") else "restoration"}

    stub = stub_model_client({"precheck": [h.GOOD, fail], "note_kind": note_kind})

    first = stub.call_json(_request())
    assert first.parsed == h.GOOD
    assert first.backend == "stub"
    assert first.cache_hit is False
    assert first.cost_usd == 0
    assert stub.call_json(_request(attempt=1)).parsed == fail
    assert stub.call_json(_request(attempt=2)).parsed == fail  # the last one repeats

    kind = stub.call_json(_request("note_kind", note="zoom in on the face", schema=None))
    assert kind.parsed == {"kind": "crop"}
    assert seen_by_fn == ["zoom in on the face"]


def test_f17_stub_model_client_records_every_request():
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"precheck": [h.GOOD], "draft_check": [h.GOOD]})
    a = _request(teacher_id="charles-fillmore")
    b = _request("draft_check", image_family="qwen", attempt=1)
    stub.call_json(a)
    stub.call_json(b)
    assert list(stub.requests) == [a, b]
    assert stub.requests[1].image_family == "qwen"
    assert stub.requests[1].attempt == 1


def test_f17_stub_model_client_refuses_a_step_it_has_no_answer_for():
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"precheck": [h.GOOD]})
    with pytest.raises(KeyError) as caught:
        stub.call_json(_request("same_photo"))
    assert "same_photo" in str(caught.value)
    assert len(stub.requests) == 1  # recorded, though refused


def test_f17_stub_model_client_raises_a_canned_exception_and_returns_canned_image_bytes():
    from portraits.models.client import ModelUnavailable
    from portraits.models.stub import stub_model_client

    made = h.png(40, 40, seed=7)
    stub = stub_model_client(
        {"precheck": [ModelUnavailable("stand-in: not answering"), h.GOOD], "enhance": [made]}
    )
    with pytest.raises(ModelUnavailable):
        stub.call_json(_request())
    assert stub.call_json(_request()).parsed == h.GOOD

    image = stub.call_image(_request("enhance", schema=None))
    assert image.image == made
    assert len(stub.requests) == 3
