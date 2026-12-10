"""A stub model client for tests: canned answers per step, every request recorded, no network."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

from portraits.models.client import ImageAnswer, ModelAnswer, ModelRequest

Answer = Any  # a dict (JSON answer), bytes (an image) or an exception instance (raised)


class StubModelClient:
    """The same methods as `ModelClient`, answered from `answers` by step."""

    def __init__(self, answers: Mapping[str, list | Callable[[ModelRequest], Answer]]) -> None:
        self._answers = dict(answers)
        self._next: dict[str, int] = {}
        self.requests: list[ModelRequest] = []

    def _answer(self, request: ModelRequest) -> Answer:
        self.requests.append(request)
        if request.step not in self._answers:
            raise KeyError(f"the stub model client has no answer for step {request.step}")
        source = self._answers[request.step]
        if callable(source):
            answer = source(request)
        else:
            if not source:
                raise KeyError(f"the stub model client's list for step {request.step} is empty")
            i = self._next.get(request.step, 0)
            answer = source[min(i, len(source) - 1)]
            self._next[request.step] = i + 1
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def call_json(self, request: ModelRequest) -> ModelAnswer:
        answer = self._answer(request)
        if isinstance(answer, (bytes, bytearray)):
            raise TypeError(f"the stub's answer for {request.step} is an image, not JSON")
        return ModelAnswer(
            parsed=answer,
            raw_text=json.dumps(answer),
            backend="stub",
            model=request.model or "stub",
        )

    def call_image(self, request: ModelRequest) -> ImageAnswer:
        answer = self._answer(request)
        if not isinstance(answer, (bytes, bytearray)):
            raise TypeError(f"the stub's answer for {request.step} is not image bytes")
        return ImageAnswer(image=bytes(answer), backend="stub", model=request.model or "stub")


def stub_model_client(answers: Mapping[str, list | Callable[[ModelRequest], Answer]]):
    """A `StubModelClient`: per step, a list (the last item repeats) or `fn(request)`."""
    return StubModelClient(answers)
