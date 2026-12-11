"""F-54 (Phase 2 gate), check 1: a recorded teacher goes from a fixture `authors.csv`, through every
registered source, to candidates and refusals in the rights log, offline.

The chain, as Phase 2's cards fixed it:

1. `portraits sync --json` (F-31) reads `authors.csv` as GitHub's contents answer (served from
   `tests/fixtures/f54/recorded/github-authors.json`, made from `authors_f54.csv`) and checks the
   list's Wikidata id (F-08);
2. the teachers on the list are read as the sources read them (F-38's `survey_teachers`);
3. every source in F-09's registry (`load_sources()`, the tree's own `registered/` folder) is
   asked `find(client, teacher)`;
4. each file found is recorded with F-32's `record_original`, through the gate's glue
   (`tests/fixtures/f54/f54_helpers.py`, `to_entry`), since Phase 2 has no gatherer (F-11).

Everything runs through F-06's client in **replay** mode with no transport, so nothing can leave
the process. The responses are hand-made (see `tests/fixtures/f54/README.md`): one teacher,
Charles Fillmore (`Q9900005401`, `n80005401`, 1854-1948), with on each source a candidate and a
refusal, plus a near miss on the LoC and an unrelated work on Wellcome that must not be found.

A source that is parked (not in the registry) is simply left out: the expectations are per
source, and only the registered ones are checked.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "f54"
TEACHER = "charles-fillmore"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load("f54_helpers", FIXTURES / "f54_helpers.py")

# What each source finds for the teacher: source_id -> (verdict, matched_by).
EXPECTED = {
    "commons": {
        "File:Charles Fillmore (f54).jpg": ("tier1", "wikidata_p18"),
        "File:Charles Fillmore CC BY (f54).jpg": ("tier2", "commons_p180"),
        "File:Charles Fillmore NC (f54).jpg": ("refused", "commons_p180"),
        "File:Charles Fillmore BY-SA 1.0 (f54).jpg": ("held", "commons_p180"),
    },
    "loc": {
        "9990054001": ("tier1", "lcnaf_id"),
        "9990054002": ("refused", "name_dates"),
    },
    "wellcome": {
        "f54wel01": ("tier1", "lcnaf_id"),
        "f54wel02": ("refused", "name_dates"),
    },
}
NEVER_FOUND = {"loc": "9990054003", "wellcome": "f54wel03"}  # near miss; unrelated subject

# The hosts each fixture source's responses are on (Wikidata also serves the sync).
SOURCE_HOSTS = {
    "commons": {"commons.wikimedia.org"},
    "loc": {"www.loc.gov", "tile.loc.gov"},
    "wellcome": {"api.wellcomecollection.org", "iiif.wellcomecollection.org"},
}


def _gather(world, sources, seen_at) -> dict[str, list]:
    """Ask every source about every teacher on the list and log what each finds."""
    from portraits.pipeline.survey import survey_teachers
    from portraits.sources.rights_log import record_original

    found: dict[str, list] = {}
    for teacher in survey_teachers(world.conn):
        for source in sources:
            files = source.find(world.client, teacher)
            found.setdefault(source.name, []).extend(files)
            for f in files:
                record_original(world.conn, helpers.to_entry(teacher.teacher_id, f, seen_at))
    return found


def _rows(conn) -> dict[str, dict]:
    return {
        r["candidate_id"]: dict(r)
        for r in conn.execute("SELECT * FROM candidates ORDER BY candidate_id").fetchall()
    }


def _norm(url: str):
    from portraits.net.client import normalise_url

    return normalise_url(url)


def test_f54_the_fixture_authors_csv_is_what_github_serves():
    import base64

    doc = json.loads((FIXTURES / "recorded" / "github-authors.json").read_text(encoding="utf-8"))
    served = base64.b64decode("".join(doc["json"]["content"].split()))
    assert served == (FIXTURES / "authors_f54.csv").read_bytes()
    assert urlsplit(doc["url"]).path == (
        f"/repos/{helpers.OWNER}/library-pipeline/contents/collection/authors.csv"
    )


def test_f54_a_recorded_teacher_goes_from_authors_csv_through_every_registered_source_to_the_rights_log(  # noqa: E501
    tmp_path, monkeypatch, capsys
):
    from portraits.net.client import HttpClient
    from portraits.sources.registry import load_sources
    from portraits.sources.rights_log import export_rights_csv, find_refusal

    world = helpers.make_world(tmp_path, monkeypatch)
    assert isinstance(world.client, HttpClient) and world.client.mode == "replay"

    # 1. The sync, through GitHub's contents answer.
    code, answer = helpers.run_command(world, capsys, "sync")
    assert code == 0, answer
    assert answer["result"]["added"] == [TEACHER]  # the excluded row isn't synced
    assert answer["result"]["refused_ids"] == []
    teacher = world.conn.execute(
        "SELECT * FROM teachers WHERE teacher_id = ?", (TEACHER,)
    ).fetchone()
    assert (teacher["wikidata_qid"], teacher["lcnaf_id"]) == ("Q9900005401", "n80005401")
    assert (teacher["born"], teacher["died"], teacher["on_list"]) == (1854, 1948, 1)

    # 2-4. Every registered source, then the rights log.
    sources = load_sources()
    names = [s.name for s in sources]
    assert "commons" in names  # F-09 isn't parkable
    found = _gather(world, sources, helpers.NOW)

    for name in names:
        got = {f.source_id: (f.verdict, f.matched_by) for f in found.get(name, [])}
        assert got == EXPECTED[name], name
        if name in NEVER_FOUND:
            assert NEVER_FOUND[name] not in got

    rows = _rows(world.conn)
    expected_ids = {f"{n}:{sid}" for n in names for sid in EXPECTED[n]}
    assert set(rows) == expected_ids  # one row per original considered, refusals included
    assert {r["teacher_id"] for r in rows.values()} == {TEACHER}

    candidates = [r for r in rows.values() if r["verdict"] in ("tier1", "tier2")]
    refusals = [r for r in rows.values() if r["verdict"] == "refused"]
    assert {(r["source"], r["source_id"]) for r in candidates} == {
        (n, sid) for n in names for sid, (v, _) in EXPECTED[n].items() if v in ("tier1", "tier2")
    }
    for r in candidates:  # SRC-08: a candidate keeps its link, licence, credit and match
        assert r["item_url"] and r["licence"] and r["credit"], r["candidate_id"]
        assert r["licence_tier"] == (1 if r["verdict"] == "tier1" else 2)
        assert r["matched_by"] and r["match_evidence"] and r["rights_evidence"]
        assert json.loads(r["raw_record"]), r["candidate_id"]
    refused_ids = {(n, sid) for n in names for sid, (v, _) in EXPECTED[n].items()
                   if v == "refused"}
    assert refused_ids <= {(r["source"], r["source_id"]) for r in refusals}
    for source, source_id in refused_ids:
        row = find_refusal(world.conn, source, source_id)
        assert row is not None and row.verdict_reason, (source, source_id)
        assert row.rights_evidence  # the raw rights text that was refused is kept

    # The CSV export has one line per original.
    exported = list(csv.DictReader(io.StringIO(export_rights_csv(world.conn))))
    assert {line["candidate_id"] for line in exported} == expected_ids

    # Every request was answered from the fixtures, and every response for a registered
    # source was asked for (no request a card didn't fix, no stale fixture).
    unused_hosts = set().union(*(SOURCE_HOSTS[n] for n in SOURCE_HOSTS if n not in names))
    wanted = {_norm(u) for u in helpers.recorded_urls()
              if urlsplit(u).hostname not in unused_hosts}
    assert {_norm(u) for u in world.requests} == wanted


def test_f54_a_second_pass_adds_no_rows_to_the_rights_log(tmp_path, monkeypatch, capsys):
    from portraits.sources.registry import load_sources

    world = helpers.make_world(tmp_path, monkeypatch)
    code, answer = helpers.run_command(world, capsys, "sync")
    assert code == 0, answer
    sources = load_sources()
    _gather(world, sources, helpers.NOW)
    first = _rows(world.conn)

    code, answer = helpers.run_command(world, capsys, "sync")
    assert code == 0 and answer["result"]["added"] == [], answer
    _gather(world, sources, helpers.LATER)
    second = _rows(world.conn)

    assert set(second) == set(first)
    for cid, row in second.items():
        assert row["first_seen"] == first[cid]["first_seen"]
        assert row["verdict"] == first[cid]["verdict"]
        assert row["last_checked"] > first[cid]["last_checked"]


def test_f54_the_survey_counts_agree_with_the_rights_log(tmp_path, monkeypatch, capsys):
    from portraits.sources.registry import load_sources

    world = helpers.make_world(tmp_path, monkeypatch)
    code, answer = helpers.run_command(world, capsys, "sync")
    assert code == 0, answer
    _gather(world, load_sources(), helpers.NOW)
    rows = list(_rows(world.conn).values())

    code, answer = helpers.run_command(world, capsys, "survey")
    assert code == 0, answer
    report = answer["result"]
    assert report["sources"] == [s.name for s in load_sources()]
    assert report["counts"]["teachers"] == 1
    assert report["counts"]["candidates"] == sum(
        r["verdict"] in ("tier1", "tier2") for r in rows
    )
    for name, tally in report["by_source"].items():
        mine = [r for r in rows if r["source"] == name]
        assert tally["candidates"] == sum(r["verdict"] in ("tier1", "tier2") for r in mine), name
        assert tally["by_tier"]["tier1"] == sum(r["verdict"] == "tier1" for r in mine), name
        assert tally["by_tier"]["tier2"] == sum(r["verdict"] == "tier2" for r in mine), name
    assert report["no_candidate"] == []
