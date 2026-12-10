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


class _FailingClient:
    """Answers every request with one status, as F-06's client would."""

    def __init__(self, status):
        self.status = status

    def get(self, url, **_):
        from types import SimpleNamespace

        return SimpleNamespace(url=url, status=self.status, ok=False, json=lambda: {})

    def get_json(self, url, **_):
        from portraits.net.client import HttpStatusError

        raise HttpStatusError(url, self.status)


def test_f34_a_failed_search_or_work_answer_raises_rather_than_finding_nothing():
    import pytest

    from portraits.net.client import HttpStatusError

    teacher = type("T", (), {"name": "Émile Coué", "aliases": [], "born": 1857, "died": 1926})
    for status in (429, 503):
        with pytest.raises(HttpStatusError):
            wellcome.wellcome_candidates(_FailingClient(status), teacher)
        with pytest.raises(HttpStatusError):
            wellcome.fetch_by_id(_FailingClient(status), "w1")
    assert wellcome.fetch_by_id(_FailingClient(404), "w1") is None


def test_f34_a_heading_with_another_loc_id_doesnt_match_by_name_and_dates():
    work = _work(("Quimby, Phineas, 1802-1866", ["n2"]))
    wanted, dates = {"phineas quimby"}, (1802, 1866)
    assert wellcome._match(work, "n1", wanted, dates) is None
    # a teacher with no id of their own can't tell, so the name and dates still decide
    assert wellcome._match(work, None, wanted, dates)[0] == "name_dates"
