"""B2E regression tests, part 2: a list Q-id the name search misses (Neon 2.6, part 3).

Shape (F-35's `enrich_teacher(conn, client, teacher_id) -> EnrichResult`, unchanged): when the
teacher's row has a `wikidata_qid` from the list (already accepted by SRC-06a at sync) and F-08's
name search doesn't return it, enrichment fetches that Q-id directly and goes on with it as the
person (P244 to a LoC record named like the teacher, years agreeing), instead of calling it
`"list_id_differs"` (namesakes found) or `"loc_only"` (nothing found).

Responses: `tests/fixtures/b2e/recorded/` (hand-made; see its README).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "b2e"


def _helpers():
    name = "b2e_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "b2e_helpers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()


@pytest.mark.parametrize(
    ("teacher_id", "name", "qid", "lcnaf", "years"),
    [
        # The search finds only a namesake (Q9900002699): today "list_id_differs".
        ("ernest-holmes", "Ernest Holmes", "Q9900002601", "n80002601", (1887, 1960)),
        # The search finds nobody: today "loc_only".
        ("harriet-emilie-cady", "Harriet Emilie Cady", "Q9900002602", "n80002602",
         (1848, 1941)),
    ],
    ids=["namesake_found", "nobody_found"],
)
def test_b2e_a_valid_list_qid_missing_from_the_name_search_is_fetched_directly(
    tmp_path, teacher_id, name, qid, lcnaf, years
):
    """Neon 2.6 (part 3): the owner's Q-id isn't replaced because the search missed it."""
    from portraits.teachers.enrich import enrich_teacher

    conn = h.open_db(tmp_path / "b2e.db")
    h.insert_teacher(conn, teacher_id, name, wikidata_qid=qid)  # undated: needs enrichment
    transport = h.Transport()

    result = enrich_teacher(conn, h.make_client(tmp_path, transport), teacher_id)

    assert result.reason != "list_id_differs"
    assert (result.outcome, result.reason) == ("accepted", None)
    row = h.teacher(conn, teacher_id)
    assert (row["wikidata_qid"], row["lcnaf_id"]) == (qid, lcnaf)
    assert row["ids_from"] == "resolved_by_tool"
    assert (row["born"], row["died"], row["dates_from"]) == (*years, "resolved_by_tool")
    assert row["suggestion"] is None
    # The list's Q-id itself was asked for.
    assert any(p.get("action") == "wbgetentities" and p.get("ids") == qid
               for p in transport.params())
    assert transport.unexpected == []
