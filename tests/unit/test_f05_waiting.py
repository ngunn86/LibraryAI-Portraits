"""F-05 builder's unit tests: what waits for the next pass in the library stand-in's intake."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f05" / "f05_helpers.py"
if "f05_helpers" not in sys.modules:
    _spec = importlib.util.spec_from_file_location("f05_helpers", _HELPERS)
    sys.modules["f05_helpers"] = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(sys.modules["f05_helpers"])
H = sys.modules["f05_helpers"]


def _world(tmp_path):
    outgoing = tmp_path / "Outgoing"
    outgoing.mkdir()
    return H.load_tool().LibraryStandin(H.standin_key(), tmp_path / "intake"), outgoing


def test_f05_a_package_naming_a_portrait_not_yet_taken_waits_for_the_next_pass(tmp_path):
    standin, outgoing = _world(tmp_path)
    first, second = H.samples()["packages"]
    H.put_package(outgoing, second)  # charles-fillmore-4, replaces_waiting -2 (not there yet)

    report = standin.intake(outgoing)
    assert report.taken == [] and report.refused == {}
    assert report.waiting == ["charles-fillmore/charles-fillmore-4-v1"]
    assert standin.status("charles-fillmore-4") is None

    H.put_package(outgoing, H.variant(first, 2, made="2026-12-20T09:00:00Z"))
    report = standin.intake(outgoing)
    assert report.taken == ["charles-fillmore-2-v1", "charles-fillmore-4-v1"]
    assert standin.status("charles-fillmore-2") == "replaced"
    assert standin.status("charles-fillmore-4") == "waiting"


def test_f05_a_done_answer_waits_for_its_package(tmp_path):
    standin, outgoing = _world(tmp_path)
    samples = H.samples()
    standin.add_request("try_again", H.TID, "charles-fillmore-2", note="Again.",
                        item_id="lib-out-000187")
    H.put_answer(outgoing, samples["answers"][0])  # done, result charles-fillmore-4

    report = standin.intake(outgoing)
    assert report.answers == [] and report.refused == {}
    assert "lib-out-000187" not in standin.closed_by

    H.put_package(outgoing, H.variant(samples["packages"][0], 2, made="2026-12-20T09:00:00Z"))
    H.put_package(outgoing, samples["packages"][1])
    report = standin.intake(outgoing)
    assert report.answers == ["lib-out-000187"]
    assert standin.closed_by["lib-out-000187"] == "charles-fillmore-4-v1"
