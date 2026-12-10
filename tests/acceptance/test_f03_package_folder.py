"""F-03 acceptance tests: a whole package folder checked against its manifest (OUT-10, AC-02).

Shapes fixed here (from the card, and where the card is silent, the plainest choice):

- `portraits.delivery.contract.validate_package_folder(path) -> list[str]`, `path` a
  `pathlib.Path` (or a str) to `<anywhere>/<teacher_id>/<package>/`. It returns problem
  strings; `[]` means the folder is a good package:
  - it holds `manifest.json`, which parses as JSON and is valid as a "manifest"
    (`check_against_contract`);
  - the folder's name equals the manifest's `package`, and its parent folder's name is the
    manifest's `teacher.teacher_id`;
  - every file the manifest lists is present, with the listed `bytes` and `sha256`;
  - there are no other files (manifest.json itself is not listed and is not "other").
- Problems with the folder's content are returned, never raised (chosen here: the card is
  silent), and each names what is wrong: the file's name for a missing, extra, wrong-size
  or wrong-SHA-256 file; "manifest.json" when it is missing or not JSON; "package" or the
  folder's name when the name differs; "teacher" or the parent's name when the parent
  folder isn't the teacher's id.
- It only reads: the folder is unchanged afterwards.

Folders are built from the contract's own samples (`tests/fixtures/f03/cases.py`), with
each listed file's `sha256` and `bytes` rewritten to fit the small files written.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_CASES_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "f03" / "cases.py"
_spec = importlib.util.spec_from_file_location("f03_cases", _CASES_PATH)
cases = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cases)

CC = cases.load_check_contracts()
FIRST = CC["PACKAGE_SAMPLE"]["packages"][0]


def _validate():
    from portraits.delivery.contract import validate_package_folder

    return validate_package_folder


def _entry(manifest, role):
    return next(f for f in manifest["files"] if f["role"] == role)


def _mentions(problems, *words):
    return any(any(w in p for w in words) for p in problems)


@pytest.fixture
def good(tmp_path):
    folder, manifest = cases.build_package_folder(tmp_path / "Outgoing", FIRST)
    return folder, manifest


@pytest.mark.parametrize("index", [0, 1])
def test_f03_a_package_folder_built_from_a_sample_passes(tmp_path, index):
    validate = _validate()
    sample = CC["PACKAGE_SAMPLE"]["packages"][index]
    folder, _ = cases.build_package_folder(tmp_path / "Outgoing", sample)
    assert folder.name == sample["package"]
    assert folder.parent.name == sample["teacher"]["teacher_id"]
    before = cases.tree(tmp_path)
    assert validate(folder) == []
    assert validate(str(folder)) == []
    assert cases.tree(tmp_path) == before, "validate_package_folder changed the folder"


def test_f03_a_missing_file_fails_naming_it(good):
    folder, _ = good
    (folder / "white-500.png").unlink()
    found = _validate()(folder)
    assert found and _mentions(found, "white-500.png"), found


def test_f03_a_wrong_sha256_fails_naming_the_file(good):
    folder, _ = good
    path = folder / "bw-1000.png"
    data = path.read_bytes()
    path.write_bytes(data[:-1] + (b"X" if data[-1:] != b"X" else b"Y"))  # same size, other bytes
    found = _validate()(folder)
    assert found and _mentions(found, "bw-1000.png"), found


def test_f03_a_wrong_size_fails_naming_the_file(good):
    folder, manifest = good
    # the file and its SHA-256 still match; only the size is off
    _entry(manifest, "mask")["bytes"] += 1
    cases.write_manifest(folder, manifest)
    assert CC["problems"]("manifest", manifest) == []
    found = _validate()(folder)
    assert found and _mentions(found, "mask.png"), found


def test_f03_an_extra_file_fails_naming_it(good):
    folder, _ = good
    (folder / "notes.txt").write_text("not part of the package")
    found = _validate()(folder)
    assert found and _mentions(found, "notes.txt"), found


def test_f03_a_folder_name_that_differs_from_package_fails(tmp_path):
    folder, _ = cases.build_package_folder(
        tmp_path / "Outgoing", FIRST, folder_name="charles-fillmore-1-v2"
    )
    found = _validate()(folder)
    assert found and _mentions(found, "package", "charles-fillmore-1-v2"), found


def test_f03_a_parent_folder_that_isnt_the_teachers_id_fails(tmp_path):
    folder, _ = cases.build_package_folder(
        tmp_path / "Outgoing", FIRST, teacher_dir="emma-curtis-hopkins"
    )
    found = _validate()(folder)
    assert found and _mentions(found, "teacher", "emma-curtis-hopkins"), found


def test_f03_a_missing_manifest_fails_naming_it(good):
    folder, _ = good
    (folder / "manifest.json").unlink()
    found = _validate()(folder)
    assert found and _mentions(found, "manifest.json"), found


def test_f03_a_manifest_that_is_not_json_fails_naming_it(good):
    folder, _ = good
    (folder / "manifest.json").write_text("{not json", encoding="utf-8")
    found = _validate()(folder)
    assert found and _mentions(found, "manifest.json"), found


def test_f03_an_invalid_manifest_in_the_folder_fails_naming_the_field(good):
    folder, manifest = good
    manifest["contract"] = "nexus portraits package 2"
    cases.write_manifest(folder, manifest)
    found = _validate()(folder)
    assert found and _mentions(found, "contract"), found
