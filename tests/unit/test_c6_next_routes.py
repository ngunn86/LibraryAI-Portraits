"""C6 builder unit tests: which generative routes a remake may take (Neon R2-15, part 2)."""

from __future__ import annotations

from types import SimpleNamespace

from portraits.restore import route


def _settings(cloud: bool):
    return SimpleNamespace(value=lambda k: cloud if k == "models.cloud.enabled" else None)


def _opts(**kw):
    return route.CopyOptions(attempt=1, previous_route="edit_fallback", **kw)


def test_c6_a_noted_remake_after_the_edit_fallback_with_the_cloud_off_may_use_it_again():
    assert route._next_routes(_opts(note="the cheek"), _settings(False)) == ("edit_fallback",)


def test_c6_a_noted_remake_after_the_edit_fallback_with_the_cloud_on_moves_on():
    assert route._next_routes(_opts(note="the cheek"), _settings(True)) == ("cloud_edit",)


def test_c6_a_remake_without_a_note_moves_on_whatever_the_cloud():
    assert route._next_routes(_opts(), _settings(False)) == ("cloud_edit",)
    assert route._next_routes(_opts(note=""), _settings(False)) == ("cloud_edit",)
    assert route._next_routes(_opts(), _settings(True)) == ("cloud_edit",)
