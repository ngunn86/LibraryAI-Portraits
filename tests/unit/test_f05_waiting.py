"""F-05 builder's unit tests: what waits for the next pass in the library stand-in's intake."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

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


# ---- the review's findings (2026-12-12) ---------------------------------------------------------


def test_f05_a_restarted_standin_takes_nothing_twice_and_keeps_its_answers(tmp_path):
    standin, outgoing = _world(tmp_path)
    samples = H.samples()
    standin.add_request("try_again", H.TID, "charles-fillmore-2", note="Again.",
                        item_id="lib-out-000187")
    H.put_package(outgoing, H.variant(samples["packages"][0], 2, made="2026-12-20T09:00:00Z"))
    H.put_package(outgoing, samples["packages"][1])
    H.put_answer(outgoing, samples["answers"][0])
    first = standin.intake(outgoing)
    assert first.answers == ["lib-out-000187"]

    again = H.load_tool().LibraryStandin(H.standin_key(), tmp_path / "intake")
    report = again.intake(outgoing)
    assert (report.taken, report.refused, report.answers, report.waiting) == ([], {}, [], [])
    assert again.status("charles-fillmore-2") == "replaced"
    assert [e["portrait_id"] for e in report.queue] == ["charles-fillmore-4"]
    assert again.closed_by["lib-out-000187"] == "charles-fillmore-4-v1"


def test_f05_a_request_id_naming_a_decision_is_refused_naming_it(tmp_path):
    standin, outgoing = _world(tmp_path)
    samples = H.samples()
    standin.add_decision("approve", H.TID, "charles-fillmore-2", package="charles-fillmore-2-v1",
                         item_id="lib-out-000187")
    H.put_package(outgoing, H.variant(samples["packages"][0], 2, made="2026-12-20T09:00:00Z"))
    H.put_package(outgoing, samples["packages"][1])  # request_id lib-out-000187

    report = standin.intake(outgoing)
    assert report.taken == ["charles-fillmore-2-v1"]
    problems = report.refused["charles-fillmore/charles-fillmore-4-v1"]
    assert any("lib-out-000187" in p for p in problems)
    assert standin.status("charles-fillmore-4") is None


def test_f05_a_reissue_of_an_approved_portrait_waits_until_it_is_approved_itself(tmp_path):
    standin, outgoing = _world(tmp_path)
    samples = H.samples()
    H.put_package(outgoing, samples["packages"][0])
    standin.intake(outgoing)
    standin.add_decision("approve", H.TID, "charles-fillmore-1", package="charles-fillmore-1-v1")
    standin.add_decision("set_main", H.TID, "charles-fillmore-1")

    H.put_package(outgoing, samples["reissue"])
    report = standin.intake(outgoing)
    assert report.taken == ["charles-fillmore-1-v2"]
    assert standin.status("charles-fillmore-1") == "approved"
    assert standin.main[H.TID] == "charles-fillmore-1"
    assert [e["package"] for e in report.queue] == ["charles-fillmore-1-v2"]

    standin.add_decision("approve", H.TID, "charles-fillmore-1", package="charles-fillmore-1-v1")
    assert len(standin.queue()) == 1, "an approval of the old version doesn't take the re-issue"
    standin.add_decision("approve", H.TID, "charles-fillmore-1", package="charles-fillmore-1-v2")
    assert standin.queue() == []
    assert standin.status("charles-fillmore-1") == "approved"
    assert standin.main[H.TID] == "charles-fillmore-1"


def test_f05_replaces_naming_a_portrait_that_isnt_approved_is_refused(tmp_path):
    standin, outgoing = _world(tmp_path)
    first = H.samples()["packages"][0]
    H.put_package(outgoing, first)
    H.put_package(outgoing, H.variant(first, 5, made="2026-12-23T09:00:00Z",
                                      replaces="charles-fillmore-1"))
    report = standin.intake(outgoing)
    assert report.taken == ["charles-fillmore-1-v1"]
    assert any("charles-fillmore-1" in p
               for p in report.refused["charles-fillmore/charles-fillmore-5-v1"])


def test_f05_a_done_answer_waiting_for_its_package_is_listed_as_waiting(tmp_path):
    standin, outgoing = _world(tmp_path)
    standin.add_request("try_again", H.TID, "charles-fillmore-2", note="Again.",
                        item_id="lib-out-000187")
    H.put_answer(outgoing, H.samples()["answers"][0])
    assert standin.intake(outgoing).waiting == ["_answers/lib-out-000187.json"]


@pytest.mark.loopback
def test_f05_an_unknown_path_answers_404_not_found(tmp_path):
    standin, _outgoing = _world(tmp_path)
    standin.start()
    try:
        response = httpx.get(standin.url + "/api/v2/other",
                             headers={"Authorization": f"Bearer {H.standin_key()}"},
                             timeout=10, trust_env=False)
    finally:
        standin.stop()
    assert response.status_code == 404
    assert response.json()["kind"] == "not_found"
