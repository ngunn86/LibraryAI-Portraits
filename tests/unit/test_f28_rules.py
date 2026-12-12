"""F-28 builder's unit tests: AC-07's rule at its edges, and the trial set's coverage fill."""

from __future__ import annotations

from portraits.pipeline.side_by_side import _check_summary, _enhance_summary
from portraits.pipeline.trial_set import pick_trial_set


def _checks(agreed: int, total: int) -> list[dict]:
    return [{"input": str(i), "local": {}, "cloud": {}, "agree": i < agreed}
            for i in range(total)]


def test_f28_a_check_stays_local_at_27_of_30_and_goes_to_the_cloud_at_26():
    assert _check_summary(_checks(27, 30))["verdict"] == "local"
    assert _check_summary(_checks(26, 30))["verdict"] == "cloud"
    empty = _check_summary([])
    assert empty["verdict"] == "local" and empty["agreement"] is None


def _enhance(pairs: list[tuple[int, bool, int, bool]]) -> list[dict]:
    return [{"input": str(n), "local": {"score": ls, "passed": lp},
             "cloud": {"score": cs, "passed": cp}, "agree": None}
            for n, (ls, lp, cs, cp) in enumerate(pairs)]


def test_f28_the_enhance_goes_to_the_cloud_only_when_clearly_better():
    assert _enhance_summary(_enhance([(20, True, 22, True)] * 5))["verdict"] == "local"  # +10%
    assert _enhance_summary(_enhance([(20, True, 23, True)] * 5))["verdict"] == "cloud"
    two = [(20, False, 20, True)] * 2 + [(20, True, 20, True)] * 3
    assert _enhance_summary(_enhance(two))["verdict"] == "local"
    three = [(20, False, 20, True)] * 3
    out = _enhance_summary(_enhance(three))
    assert out["cloud_only_passes"] == 3 and out["verdict"] == "cloud"
    assert _enhance_summary([])["verdict"] == "local"


def test_f28_the_fill_takes_one_file_per_teacher_before_a_second():
    teachers = [
        {"teacher_id": t, "found": [
            {"source": "loc", "source_id": f"{t}-{n}", "verdict": "tier1"} for n in range(3)]}
        for t in ("a", "b", "c")
    ]
    items = pick_trial_set({"teachers": teachers}, [], size=4)
    assert [i.source_id for i in items] == ["a-0", "b-0", "c-0", "a-1"]
