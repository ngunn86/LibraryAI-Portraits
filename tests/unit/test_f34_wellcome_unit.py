"""F-34 builder's unit tests: name normalising, heading matching and preview sizes."""

from __future__ import annotations

from portraits.sources import wellcome


def _work(*labels_ids):
    return {
        "id": "w1",
        "subjects": [
            {
                "label": label,
                "identifiers": [{"identifierType": {"id": "lc-names"}, "value": i} for i in ids],
                "concepts": [],
            }
            for label, ids in labels_ids
        ],
    }


def test_f34_normalise_ignores_case_accents_and_punctuation():
    assert wellcome._normalise("  Émile   COUÉ. ") == "emile coue"
    assert wellcome._normalise("P. P. Quimby") == "p p quimby"


def test_f34_match_by_name_needs_both_years_and_the_name():
    wanted = {"phineas quimby"}
    assert wellcome._match(_work(("Quimby, Phineas, 1802-1866.", [])), None, wanted, (1802, 1866))
    assert (
        wellcome._match(_work(("Quimby, Phineas, 1802-", [])), None, wanted, (1802, 1866)) is None
    )
    assert (
        wellcome._match(_work(("Quimby, Phineas, 1802-1867", [])), None, wanted, (1802, 1866))
        is None
    )
    assert (
        wellcome._match(_work(("Quimby, George, 1802-1866", [])), None, wanted, (1802, 1866))
        is None
    )


def test_f34_the_id_wins_and_another_id_never_matches():
    work = _work(("Quimby, Phineas, 1802-1866", ["n1"]))
    by, to, _ = wellcome._match(work, "n1", {"phineas quimby"}, (1802, 1866))
    assert (by, to) == ("lcnaf_id", "n1")
    assert wellcome._match(_work(("Quimby, P.", ["n2"])), "n1", {"phineas quimby"}, None) is None


def test_f34_preview_size_fits_1600_and_never_enlarges():
    assert wellcome.preview_size(3000, 4500) == (1067, 1600)
    assert wellcome.preview_size(800, 600) == (800, 600)
    assert wellcome.preview_size(10000, 10) == (1600, 2)
