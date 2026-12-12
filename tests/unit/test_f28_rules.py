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


def _s(route, blend, total, cost=0.0, seconds=100.0):
    return {"route": route, "blend": blend, "total_score": total, "cost_usd": cost,
            "worker_seconds": seconds}


def test_f28_a_cached_cloud_route_never_beats_a_local_one_at_equal_cost():
    from portraits.pipeline.trial import choose_winner

    # a resumed trial: the cloud's calls came from the cache and booked $0, and took less time
    w = choose_winner([_s("cloud_edit", 0.5, 100.0, cost=0.0, seconds=10.0),
                       _s("local_chain", 0.5, 97.0, seconds=500.0)])
    assert w.route == "local_chain"


def test_f28_one_routes_blend_and_no_blend_are_told_apart_by_score_before_time():
    from portraits.pipeline.trial import choose_winner

    w = choose_winner([_s("local_chain", 0.5, 99.0, seconds=300.0),
                       _s("local_chain", 0.0, 98.0, seconds=200.0)])
    assert (w.route, w.blend) == ("local_chain", 0.5)


def test_f28_a_stopped_side_by_side_gives_no_verdicts():
    from portraits.pipeline.side_by_side import STEPS, _summaries

    stopped = _summaries({"precheck": _checks(1, 1)}, stopped=True)
    assert set(stopped) == set(STEPS)
    assert all(s["verdict"] is None for s in stopped.values())
    assert stopped["precheck"]["compared"] == 1
    assert all(s["verdict"] == "local" for s in _summaries({}).values())
