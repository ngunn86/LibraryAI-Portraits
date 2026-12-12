"""F-05 acceptance tests: the library stand-in's intake of packages and answers (OUT-10, AC-03).

Shapes fixed here (from the card, and where the card is silent, the plainest choice):

- The tool is `tools/library_standin.py` (not a package; the tests load it by file path as the
  module `library_standin`). It defines `LibraryStandin(key, intake_dir, *, port=0)` and
  `IntakeReport`. Building one starts nothing and writes nothing.
- `standin.intake(outgoing_dir) -> IntakeReport` takes from `outgoing_dir` (laid out as the tool's
  `Outgoing/`: `<teacher_id>/<package>/` folders and `_answers/<item_id>.json`), packages first,
  then answers. It never changes `outgoing_dir`.
  - **Packages:** a folder without `manifest.json` is skipped as unfinished (taken on a later pass
    once its manifest is there). A package is taken only when its manifest passes the contract
    and every listed file matches its size and SHA-256 (`portraits.delivery.contract`); otherwise
    it is refused, naming it, and nothing of it is kept. A package is taken once: on a later pass
    the same folder is neither taken again nor refused. A taken package is copied, byte for
    byte, to `<intake_dir>/portraits/<teacher_id>/<package>/` (the intake bucket's layout).
    A package's `request_id` that the stand-in never sent doesn't stop it being taken (the
    contract's second sample names `lib-out-000187`). What happens to a package naming a portrait
    the stand-in doesn't hold (`replaces`, `replaces_waiting`) is the builder's choice; these
    tests always take the named portrait first.
  - **Answers:** each `_answers/<name>.json` must pass "nexus portraits answer 1" and name an item
    the stand-in served in its outbox (added by `add_decision` or `add_request`); otherwise it is
    refused, naming it, and not kept. A taken answer is kept in `standin.answers[item_id]` (the
    document as read) and taken once. A `done` answer is matched to the package whose `request_id`
    is the same item: `standin.closed_by[item_id]` is that package's name. (A `done` answer whose
    package hasn't been taken yet waits for a later pass, as the contract says; not tested.)
- `IntakeReport` attributes, each about this pass only except `queue`:
  - `taken: list[str]`: the package names taken (oldest `made` first; tests compare as sets);
  - `skipped: list[str]`: unfinished folders, as `"<teacher_dir>/<folder>"`;
  - `refused: dict[str, list[str]]`: by `"<teacher_dir>/<folder>"` for a package and
    `"_answers/<file name>"` for an answer, the problems in words (naming the file at fault);
  - `answers: list[str]`: the item ids of the answers taken;
  - `queue: list[dict]`: what the library's queue holds after the pass, one entry per waiting
    portrait, each with `teacher_id`, `portrait_id`, `package` (its latest package),
    `replaces` and `request_id` (from that package's manifest).
- `standin.status(portrait_id) -> str | None`: the stand-in's own state of a portrait it took:
  `"waiting"`, `"approved"`, `"turned_down"` or `"replaced"`; None for one it never took.
  - `replaces_waiting` takes the place of the waiting portrait it names: that one becomes
    `replaced` and leaves the queue.
  - `replaces` waits in the queue beside the approved portrait it would replace, which stays
    `approved`; approving the new one (`add_decision("approve", ...)`) is the swap: the old one
    becomes `replaced`.
  - `supersedes` (a re-issue, `<portrait_id>-v<N>`) replaces the same portrait's earlier
    package: the portrait keeps one queue entry, naming the new package.
- `add_decision(kind, teacher_id, portrait_id, *, item_id=None, **fields) -> dict` and
  `add_request(...)` (same signature) are in `test_f05_outbox.py`'s docstring; `add_decision`
  applies the decision to the stand-in's own records at once, as the library does when its admin
  decides (`approve` makes a waiting portrait `approved`, with the swap; `turn_down` makes it
  `turned_down`), and doesn't require the stand-in to hold the portrait.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f05" / "f05_helpers.py"
if "f05_helpers" not in sys.modules:
    _spec = importlib.util.spec_from_file_location("f05_helpers", _HELPERS)
    sys.modules["f05_helpers"] = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(sys.modules["f05_helpers"])
H = sys.modules["f05_helpers"]

TID = H.TID


def _cf(n: int) -> str:
    return f"{TID}-{n}"


@pytest.fixture
def world(tmp_path):
    """(standin, outgoing, intake_dir, samples): a stand-in not started, an empty Outgoing/."""
    outgoing = tmp_path / "archive" / "portraits" / "Outgoing"
    outgoing.mkdir(parents=True)
    intake_dir = tmp_path / "standin-intake"
    standin = H.load_tool().LibraryStandin(H.standin_key(), intake_dir)
    return standin, outgoing, intake_dir, H.samples()


def _waiting_two(samples) -> dict:
    """charles-fillmore-2, the waiting portrait the contract's second sample replaces_waiting."""
    return H.variant(samples["packages"][0], 2, made="2026-12-20T09:00:00Z")


# ---- check 1 ----------------------------------------------------------------------------------


def test_f05_on_f03s_sample_packages_the_intake_takes_each_finished_package_once_checks_every_files_sha256_and_size_and_skips_a_folder_without_manifest(world):  # noqa: E501
    standin, outgoing, intake_dir, samples = world
    first, second = samples["packages"]
    H.put_package(outgoing, _waiting_two(samples))
    H.put_package(outgoing, first)
    H.put_package(outgoing, second)
    unfinished = H.put_package(
        outgoing, H.variant(first, 6, made="2026-12-23T09:00:00Z"))
    manifest_text = (unfinished / "manifest.json").read_text(encoding="utf-8")
    (unfinished / "manifest.json").unlink()
    before = H.tree(outgoing)

    report = standin.intake(outgoing)

    assert sorted(report.taken) == sorted(
        ["charles-fillmore-1-v1", "charles-fillmore-2-v1", "charles-fillmore-4-v1"])
    assert report.skipped == [f"{TID}/charles-fillmore-6-v1"]
    assert report.refused == {}
    # each taken package is copied byte for byte, in the intake bucket's layout
    for name in report.taken:
        copied = intake_dir / "portraits" / TID / name
        assert H.tree(copied) == H.tree(outgoing / TID / name), name
    assert not (intake_dir / "portraits" / TID / "charles-fillmore-6-v1").exists()
    # the queue: the two waiting portraits; charles-fillmore-2 was replaced by -4 (replaces_waiting)
    queue = H.queue_by_id(report)
    assert set(queue) == {_cf(1), _cf(4)}
    assert queue[_cf(1)]["package"] == "charles-fillmore-1-v1"
    assert queue[_cf(4)]["request_id"] == "lib-out-000187"
    assert queue[_cf(4)]["teacher_id"] == TID
    assert standin.status(_cf(6)) is None
    # Outgoing/ is only read
    assert H.tree(outgoing) == before

    # a second pass takes nothing again; the unfinished folder is taken once its manifest is there
    copies = H.tree(intake_dir)
    again = standin.intake(outgoing)
    assert again.taken == []
    assert again.refused == {}
    assert again.skipped == [f"{TID}/charles-fillmore-6-v1"]
    assert H.tree(intake_dir) == copies

    (unfinished / "manifest.json").write_text(manifest_text, encoding="utf-8")
    third = standin.intake(outgoing)
    assert third.taken == ["charles-fillmore-6-v1"]
    assert third.skipped == []
    assert set(H.queue_by_id(third)) == {_cf(1), _cf(4), _cf(6)}


# ---- check 2 ----------------------------------------------------------------------------------


def test_f05_a_package_whose_file_doesnt_match_its_sha256_or_whose_manifest_fails_the_contract_is_refused_naming_it(world):  # noqa: E501
    standin, outgoing, intake_dir, samples = world
    first, second = samples["packages"]

    # a file changed after the manifest was written: same size, other bytes (SHA-256 only)
    bad_sha = H.put_package(outgoing, first)
    data = (bad_sha / "white-500.png").read_bytes()
    (bad_sha / "white-500.png").write_bytes(bytes([data[0] ^ 0xFF]) + data[1:])

    # a manifest whose listed size is wrong (still valid by the contract)
    bad_size = H.put_package(outgoing, _waiting_two(samples))
    manifest = json.loads((bad_size / "manifest.json").read_text(encoding="utf-8"))
    entry = next(f for f in manifest["files"] if f["name"] == "bw-500.png")
    entry["bytes"] += 1
    assert H.check("manifest", manifest) == []
    H.cases().write_manifest(bad_size, manifest)

    # a manifest that fails the contract
    bad_contract = H.put_package(outgoing, second)
    manifest = json.loads(
        (bad_contract / "manifest.json").read_text(encoding="utf-8"))
    manifest["contract"] = "nexus portraits package 2"
    assert H.check("manifest", manifest) != []
    H.cases().write_manifest(bad_contract, manifest)

    # and one good package beside them
    H.put_package(outgoing, H.variant(first, 3, made="2026-12-21T10:00:00Z"))
    before = H.tree(outgoing)

    report = standin.intake(outgoing)

    assert report.taken == ["charles-fillmore-3-v1"]
    assert set(report.refused) == {
        f"{TID}/charles-fillmore-1-v1",
        f"{TID}/charles-fillmore-2-v1",
        f"{TID}/charles-fillmore-4-v1",
    }
    assert any("white-500.png" in p for p in report.refused[f"{TID}/charles-fillmore-1-v1"])
    assert any("bw-500.png" in p for p in report.refused[f"{TID}/charles-fillmore-2-v1"])
    assert report.refused[f"{TID}/charles-fillmore-4-v1"], "a refusal says why"
    # nothing of a refused package is kept
    assert set(H.queue_by_id(report)) == {_cf(3)}
    for pid in (_cf(1), _cf(2), _cf(4)):
        assert standin.status(pid) is None
        assert not (intake_dir / "portraits" / TID / f"{pid}-v1").exists()
    assert H.tree(outgoing) == before


# ---- check 3 ----------------------------------------------------------------------------------


def test_f05_replaces_waiting_takes_the_place_of_the_waiting_portrait(world):
    standin, outgoing, _intake, samples = world
    H.put_package(outgoing, _waiting_two(samples))
    first = standin.intake(outgoing)
    assert set(H.queue_by_id(first)) == {_cf(2)}
    assert standin.status(_cf(2)) == "waiting"

    H.put_package(outgoing, samples["packages"][1])  # charles-fillmore-4, replaces_waiting -2
    report = standin.intake(outgoing)

    assert report.taken == ["charles-fillmore-4-v1"]
    assert standin.status(_cf(2)) == "replaced"
    assert standin.status(_cf(4)) == "waiting"
    queue = H.queue_by_id(report)
    assert set(queue) == {_cf(4)}
    assert queue[_cf(4)]["replaces"] is None


def test_f05_replaces_waits_beside_the_approved_portrait_it_would_replace(world):
    standin, outgoing, _intake, samples = world
    first = samples["packages"][0]
    H.put_package(outgoing, first)
    standin.intake(outgoing)
    standin.add_decision("approve", TID, _cf(1), package="charles-fillmore-1-v1")
    assert standin.status(_cf(1)) == "approved"

    H.put_package(outgoing, H.variant(first, 5, made="2026-12-23T09:00:00Z", replaces=_cf(1)))
    report = standin.intake(outgoing)

    assert report.taken == ["charles-fillmore-5-v1"]
    queue = H.queue_by_id(report)
    assert set(queue) == {_cf(5)}
    assert queue[_cf(5)]["replaces"] == _cf(1)
    assert standin.status(_cf(1)) == "approved"
    assert standin.status(_cf(5)) == "waiting"

    # approving the new one is the swap
    standin.add_decision("approve", TID, _cf(5), package="charles-fillmore-5-v1")
    assert standin.status(_cf(5)) == "approved"
    assert standin.status(_cf(1)) == "replaced"


def test_f05_supersedes_replaces_the_same_portraits_earlier_package(world):
    standin, outgoing, _intake, samples = world
    H.put_package(outgoing, samples["packages"][0])
    first = standin.intake(outgoing)
    assert H.queue_by_id(first)[_cf(1)]["package"] == "charles-fillmore-1-v1"

    H.put_package(outgoing, samples["reissue"])  # charles-fillmore-1-v2, supersedes -v1
    report = standin.intake(outgoing)

    assert report.taken == ["charles-fillmore-1-v2"]
    entries = [e for e in report.queue if e["portrait_id"] == _cf(1)]
    assert len(entries) == 1
    assert entries[0]["package"] == "charles-fillmore-1-v2"
    assert standin.status(_cf(1)) == "waiting"


# ---- check 4 ----------------------------------------------------------------------------------


@pytest.mark.loopback
def test_f05_an_answer_that_fails_the_answer_contract_or_names_an_item_the_standin_never_sent_is_refused_naming_it(world):  # noqa: E501
    standin, outgoing, _intake, samples = world
    standin.add_request("try_again", TID, _cf(2), note="The line cuts off the left ear.",
                        item_id="lib-out-000187")
    standin.add_request("try_again", "emma-curtis-hopkins", "emma-curtis-hopkins-1",
                        note="Crop closer, the face is too small.", item_id="lib-out-000188")
    standin.add_request("another_original", "emma-curtis-hopkins", "emma-curtis-hopkins-2",
                        note="Too damaged; find another photograph.", item_id="lib-out-000189")
    standin.add_decision("approve", TID, _cf(2), package="charles-fillmore-2-v1",
                         item_id="lib-out-000190")
    standin.start()
    try:
        page = H.get_outbox(standin)
        assert page.status_code == 200
        assert [i["id"] for i in page.json()["items"]] == [
            "lib-out-000187", "lib-out-000188", "lib-out-000189", "lib-out-000190"]
    finally:
        standin.stop()

    # the packages: -2 waiting, then -4 (the sample: replaces_waiting -2, request lib-out-000187)
    H.put_package(outgoing, _waiting_two(samples))
    H.put_package(outgoing, samples["packages"][1])
    # the contract sample's three answers (done, refused, conflict), all to items it sent
    for doc in samples["answers"]:
        H.put_answer(outgoing, doc)
    # an answer to an item it never sent
    never_sent = dict(samples["answers"][1], item_id="lib-out-000199")
    assert H.check("answer", never_sent) == []
    H.put_answer(outgoing, never_sent)
    # an answer that fails the contract: done without the new portrait
    invalid = dict(samples["answers"][1], item_id="lib-out-000189",
                   item_kind="another_original", portrait_id="emma-curtis-hopkins-2",
                   outcome="done", result_portrait_id=None, refused_reason=None)
    assert H.check("answer", invalid) != []
    H.put_answer(outgoing, invalid)
    before = H.tree(outgoing)

    report = standin.intake(outgoing)

    assert sorted(report.taken) == ["charles-fillmore-2-v1", "charles-fillmore-4-v1"]
    assert report.skipped == []
    assert sorted(report.answers) == ["lib-out-000187", "lib-out-000188", "lib-out-000190"]
    assert set(report.refused) == {"_answers/lib-out-000199.json",
                                   "_answers/lib-out-000189.json"}
    assert all(report.refused.values())
    assert set(standin.answers) == {"lib-out-000187", "lib-out-000188", "lib-out-000190"}
    assert standin.answers["lib-out-000188"]["refused_reason"] == "crop_note"
    # the done answer is matched to the package carrying the same request_id
    assert standin.closed_by["lib-out-000187"] == "charles-fillmore-4-v1"
    assert standin.answers["lib-out-000187"]["result_portrait_id"] == _cf(4)
    assert H.tree(outgoing) == before

    # answers are taken once
    again = standin.intake(outgoing)
    assert again.answers == []
    assert again.taken == []
    assert set(standin.answers) == {"lib-out-000187", "lib-out-000188", "lib-out-000190"}
