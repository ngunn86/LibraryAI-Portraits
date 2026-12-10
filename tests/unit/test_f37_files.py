"""F-37 builder's unit tests: edge cases of the archive store beyond the locked tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from portraits.files import (
    ArchiveStore,
    LayoutError,
    WriteOnceError,
    answer_path,
    outgoing_path,
    system_path,
    temp_archive_store,
    trial_path,
)

T = "charles-fillmore"


def test_f37_unit_trial_ids_refuse_negatives_bools_and_non_ids():
    for bad in (-1, True, False, 1.5, None):
        with pytest.raises(LayoutError):
            trial_path(bad, "board.json")
    assert trial_path(0, "board.json") == "trial/0/board.json"


def test_f37_unit_file_names_refuse_control_characters():
    for bad in ("a\nb.png", "a\tb.png", "a\x7fb.png"):
        with pytest.raises(LayoutError):
            system_path(bad)


def test_f37_unit_a_root_that_is_a_file_raises_naming_it(tmp_path: Path):
    f = tmp_path / "not-a-folder"
    f.write_bytes(b"x")
    with pytest.raises(NotADirectoryError, match="not-a-folder"):
        ArchiveStore(f)


def test_f37_unit_a_link_inside_the_root_pointing_inside_it_is_refused_too(tmp_path: Path):
    store = temp_archive_store(tmp_path)
    (store.root / "System").mkdir()
    (store.root / "portraits").mkdir()
    (store.root / "portraits" / T).symlink_to(store.root / "System", target_is_directory=True)
    with pytest.raises(LayoutError):
        store.put(f"portraits/{T}/{T}-1/white-1000.png", b"x")
    assert list((store.root / "System").iterdir()) == []


def test_f37_unit_answers_are_written_once_and_never_sealed_by_a_manifest_name(tmp_path: Path):
    store = temp_archive_store(tmp_path)
    store.put(answer_path("manifest"), b"{}")
    store.put(answer_path("lib-out-2"), b"{}")
    with pytest.raises(WriteOnceError):
        store.put(answer_path("lib-out-2"), b"{}")


def test_f37_unit_check_returns_true_and_package_files_stay_open_before_the_manifest(
    tmp_path: Path,
):
    store = temp_archive_store(tmp_path)
    assert store.check() is True
    pkg = f"{T}-1-v1"
    store.put(outgoing_path(T, pkg, "white-1000.png"), b"w")
    store.put(outgoing_path(T, pkg, "bw-1000.png"), b"b")
    assert store.exists(outgoing_path(T, pkg, "bw-1000.png"))


def test_f37_unit_a_portrait_id_or_package_must_be_its_teachers(tmp_path: Path):
    from portraits.files import portrait_path, record_path

    for bad in ("emma-curtis-hopkins-1", "charles-1", "charles-fillmore-x-1"):
        with pytest.raises(LayoutError):
            portrait_path(T, bad, "white-1000.png")
        with pytest.raises(LayoutError):
            record_path(T, bad)
    for bad in ("emma-curtis-hopkins-1-v1", "charles-1-v1", "charles-fillmore-x-1-v2"):
        with pytest.raises(LayoutError):
            outgoing_path(T, bad, "manifest.json")
    store = temp_archive_store(tmp_path)
    for rel in (
        "portraits/charles-fillmore/emma-curtis-hopkins-1/white-1000.png",
        "Outgoing/charles-fillmore/emma-curtis-hopkins-1-v1/white-1000.png",
    ):
        with pytest.raises(LayoutError):
            store.put(rel, b"x")
    assert list(store.root.iterdir()) == []
    assert portrait_path(T, f"{T}-12", "mask.png") == f"portraits/{T}/{T}-12/mask.png"
    assert outgoing_path(T, f"{T}-12-v3", "mask.png") == f"Outgoing/{T}/{T}-12-v3/mask.png"
