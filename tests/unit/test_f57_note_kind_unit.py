"""F-57 builder's unit tests: the note is trimmed, and model errors pass through."""

from __future__ import annotations

import pytest


def test_f57_note_is_trimmed_before_it_is_sent_and_keyed():
    from portraits.context import make_test_ctx
    from portraits.models.note_kind import classify_note
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"note_kind": [{"kind": "crop", "summary": "closer"}]})
    ctx = make_test_ctx(models=stub)
    assert classify_note(ctx, "  zoom in \n").kind == "crop"
    assert stub.requests[0].note == "zoom in"
    assert stub.requests[0].text.startswith("zoom in\n\n")


def test_f57_model_errors_are_not_caught():
    from portraits.context import make_test_ctx
    from portraits.models.client import ModelUnavailable
    from portraits.models.note_kind import classify_note
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"note_kind": [ModelUnavailable("down")]})
    with pytest.raises(ModelUnavailable):
        classify_note(make_test_ctx(models=stub), "make it clearer")
