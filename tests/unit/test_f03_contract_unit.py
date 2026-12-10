"""F-03 builder's unit tests: edge cases of the contract checks."""

from __future__ import annotations

import json

from portraits.delivery.contract import check_against_contract, validate_package_folder


def _sample_manifest() -> dict:
    import importlib.resources

    text = importlib.resources.files("portraits.contracts").joinpath(
        "portraits-package.sample.json"
    ).read_text()
    return json.loads(text)["packages"][0]


def test_f03_a_short_date_is_refused_not_raised():
    m = _sample_manifest()
    m["made"] = "T1"
    found = check_against_contract("manifest", m)
    assert any(p.startswith("made:") for p in found), found


def test_f03_an_extra_subfolder_counts_as_an_extra_file(tmp_path):
    m = _sample_manifest()
    folder = tmp_path / m["teacher"]["teacher_id"] / m["package"]
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    (folder / "stray").mkdir()
    found = validate_package_folder(folder)
    assert any(p.startswith("stray:") for p in found), found
