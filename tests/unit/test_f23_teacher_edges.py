"""F-23 builder's unit tests: the approximate date and which failures set aside at once."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from portraits.pipeline.teacher import DraftFailed, _sets_aside_at_once, approx_date


@pytest.mark.parametrize(
    "text, expected",
    [
        ("1900", {"value": 1900, "precision": "year", "from": "source"}),
        ("c. 1890", {"value": 1890, "precision": "circa", "from": "source"}),
        ("circa 1885", {"value": 1885, "precision": "circa", "from": "source"}),
        ("1890s", {"value": 1890, "precision": "decade", "from": "source"}),
        ("1901-1905", {"value": 1901, "precision": "circa", "from": "source"}),
        ("1920-05-12", {"value": 1920, "precision": "year", "from": "source"}),
    ],
)
def test_f23_a_source_date_is_read(text, expected):
    assert approx_date(text, 40, 1850) == expected


def test_f23_no_source_date_uses_the_estimate_then_unknown():
    assert approx_date(None, 40, 1850) == {"value": 1890, "precision": "circa",
                                           "from": "estimate"}
    assert approx_date("undated", None, 1850)["value"] is None
    assert approx_date(None, 40, None)["precision"] == "unknown"


def _check(*failed):
    return DraftFailed("check", "x", verdict=SimpleNamespace(failed=list(failed)),
                       copy=SimpleNamespace(used=True, route="local_chain"))


def test_f23_which_failures_set_aside_at_once():
    assert _sets_aside_at_once(_check("crop"))
    assert _sets_aside_at_once(_check("crop", "likeness"))
    assert not _sets_aside_at_once(_check("likeness"))
    assert _sets_aside_at_once(DraftFailed("face_too_small", "x"))
    assert _sets_aside_at_once(DraftFailed("no_copy", "x"))
    assert _sets_aside_at_once(DraftFailed("cutout", "x", copy=SimpleNamespace(used=False)))
    assert not _sets_aside_at_once(DraftFailed("cutout", "x", copy=SimpleNamespace(used=True)))
