"""C5's own unit tests (Neon R2-11): a header that doesn't encode fails before sending."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "c5" / "c5_helpers.py"


def _load():
    name = "c5_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


C = _load()
h = C.h


def _header_error() -> UnicodeEncodeError:
    """httpx's own error for a header that isn't ASCII (a key with an accented letter)."""
    try:
        httpx.Request("POST", "https://openrouter.ai/api/v1", headers={"X-Key": "clé"})
    except UnicodeEncodeError as e:
        return e
    raise AssertionError("httpx accepted a non-ASCII header")


@pytest.mark.parametrize("kind", ["json", "image"])
def test_c5_a_non_ascii_header_is_neither_booked_nor_retried(tmp_path, monkeypatch, kind):
    from portraits.models.client import ModelUnavailable, make_model_client

    error = _header_error()

    def respond(url, body, headers):
        raise error

    ctx, http, clock = C.cloud_ctx(tmp_path, monkeypatch, respond)
    run_id = h.add_run(ctx.db)
    client = make_model_client(ctx)
    with pytest.raises((UnicodeEncodeError, ModelUnavailable)):
        if kind == "json":
            client.call_json(C.json_request(run_id))
        else:
            client.call_image(C.image_request(run_id))
    assert len(http.posts) == 1
    assert h.count(ctx.db, "spend") == 0
    assert clock.sleeps == []
