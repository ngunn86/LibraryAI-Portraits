"""F-45 acceptance, part 3: the library's requests (IN-06, SRC-04, OUT-07, PIP-14).

What it covers, one test per card check (decisions are in `test_f45_decisions.py`, the poll in
`test_f45_poll.py`):
- a `try_link` in each of SRC-04's forms is read without fetching the page, and queued; a link
  outside SRC-04's forms is refused `bad_link`; a link to a source that isn't registered is
  refused `no_candidates`;
- a `try_again` whose note the stubbed model judges `crop` or `outline` is refused with that
  code; a `restoration` note is passed on to the draft, and "the line cuts off the left ear"
  counts as restoration;
- a `try_again` on a waiting portrait replaces it when done; on an approved one, the new draft is
  offered with `replaces`, and the approved one (and `main`) stays until the library approves
  the new one;
- `another_original` makes the portrait `turned_down` (reason `other`) and queues the teacher; a
  request on a turned-down or replaced portrait, or naming an unknown teacher, is answered
  `conflict`, changing nothing;
- each request ends `done` with a new portrait or `refused` with one of the nine codes, and each
  answer is a `changes` entry that F-58 writes; each refusal code has a fixture here.

Shapes fixed here (with those in `test_f45_decisions.py` and `test_f45_poll.py`; where the card
is silent, the plainest form):

- `apply_item(ctx, item)` on a request: stores it in `requests` (`request_id` = the item's id,
  its `kind`, `teacher_id`, `portrait_id`, `note`, `link`), checks it at once, and either
  - turns it back: `bad_link` (outcome `refused`, `requests.status` `refused`,
    `refused_reason` `bad_link`) or `conflict` (outcome `conflict`, `status` `conflict`), each
    with its answer (a `changes` row of kind `answered`) and no job; or
  - queues it: outcome `queued`, `status` `queued`, and one F-04 job of kind `request` with
    params `{"request_id": <the item's id>}` and a priority above a teacher job's (0).
  A `try_link`'s link is read in SRC-04's forms without any request: the Commons file page or
  file link (also a thumbnail link, and with its title percent-encoded) gives `File:<title>`;
  the LoC's `item`, `pictures/item` and `resource` links give `<id>`; Wellcome's work links give
  the work `<id>`. A link in no form is `bad_link`.
- `handle_request(ctx, request_id) -> RequestOutcome` (`src/portraits/pipeline/requests.py`) does
  the work of one queued request, through `ctx` (its `models`, `http`, `db`, `store`); here it's
  called directly, once, after `apply_item` queued the request. It ends with the `requests` row
  `done` (`result_portrait_id` the new portrait) or `refused` (`refused_reason` one of IN-06's
  codes), and its answer, a `changes` row of kind `answered`, which F-58's `make_packages` writes
  as `Outgoing/_answers/<item_id>.json`.
  - `try_again`: the note's kind from F-57's `classify_note` (step `note_kind`); `crop` and
    `outline` are refused `crop_note` and `outline_note` with no draft made; otherwise a fresh
    draft of the portrait's own original with the note (each `draft_check` request of that draft
    carries the note in `ModelRequest.note`), a new portrait with a higher `attempt` and
    `request_id` = the item's id, published with `replaces_waiting` (the old one becomes
    `replaced`, `replaced_by` the new one, at once) when the old one was waiting, or with
    `replaces` (the old one unchanged) when it was approved.
  - `another_original`: the portrait `turned_down`, a history row of it (`actor` `library`)
    naming the reason `other`, its photograph set aside, and the teacher queued (a queued job,
    of kind `teacher` or `request`, whose params name the teacher or the request).
  - `try_link`: the link's source looked up in F-09's registry (`load_sources()`); a source
    that isn't registered is refused `no_candidates`, as is an id its `fetch_by_id(ctx.http,
    id)` doesn't find; a candidate whose verdict is `refused` or `held` is refused
    `licence_refused` or `licence_held`; one that fails the pre-check, `precheck_failed`; one
    whose draft fails twice, `draft_failed`; a cap reached while drafting, `cap_reached`;
    otherwise a new portrait from it, `done`.
- `RequestOutcome`'s fields aren't read here: the records are.

The worlds: decisions-only cases use F-24's fixtures (as in `test_f45_decisions.py`); drafting
cases use F-23's stub world (`tests/fixtures/f23/world.py`, read-only), whose check model
answers `precheck` and `draft_check`, with F-45's `NoteModels` answering `note_kind` from F-57's
canned answers. The registered sources are fakes written by `install_sources` (F-11's way), whose
`fetch_by_id` answers from `f45_helpers.LINKS`. No test reaches the network.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f45" / "f45_helpers.py"


def _load_helpers():
    if "f45_helpers" in sys.modules:
        return sys.modules["f45_helpers"]
    spec = importlib.util.spec_from_file_location("f45_helpers", _HELPERS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["f45_helpers"] = module
    spec.loader.exec_module(module)
    return module


H = _load_helpers()
TID = H.TID
QUIMBY = "phineas-quimby"
NINE = {"crop_note", "outline_note", "licence_refused", "licence_held", "precheck_failed",
        "draft_failed", "no_candidates", "cap_reached", "bad_link"}


@pytest.fixture(autouse=True)
def _forget_fakes():
    yield
    H.forget_fakes()


def apply(ctx, item):
    from portraits.delivery.outbox import apply_item

    return apply_item(ctx, item)


def check_refused(ctx, the_item, code):
    """The request ended `refused` with `code`, answered as F-58 writes it."""
    row = H.request_row(ctx.db, the_item["id"])
    assert row["status"] == "refused", row
    assert row["refused_reason"] == code, row
    assert row["result_portrait_id"] is None
    assert the_item["id"] in H.answered(ctx.db)
    answer = H.answer_file(ctx, the_item["id"])
    assert answer["outcome"] == "refused"
    assert answer["refused_reason"] == code
    assert answer["result_portrait_id"] is None


def check_done(ctx, the_item):
    """The request ended `done` with a new portrait, answered as F-58 writes it; returns it."""
    row = H.request_row(ctx.db, the_item["id"])
    assert row["status"] == "done", row
    new = row["result_portrait_id"]
    assert new, row
    assert H.portrait(ctx.db, new)["request_id"] == the_item["id"]
    assert the_item["id"] in H.answered(ctx.db)
    answer = H.answer_file(ctx, the_item["id"])
    assert answer["outcome"] == "done"
    assert answer["result_portrait_id"] == new
    assert answer["refused_reason"] is None
    manifest = Path(ctx.store.root) / "Outgoing" / the_item["teacher_id"] / f"{new}-v1"
    import json

    assert json.loads((manifest / "manifest.json").read_text())["request_id"] == the_item["id"]
    return new


# --- a plain context (F-24's fixtures), for what's settled before any draft -----------------


@pytest.fixture()
def ctx(tmp_path, monkeypatch):
    from portraits.context import RefusingPort

    transport = H.LibraryTransport(H.FakeOutbox(H.portraits_key()))  # never started
    c = H.make_ctx(tmp_path, transport, H.portraits_key(),
                   models=H.NoteModels(RefusingPort("models")))
    c.transport = transport
    with c.db:
        c.db.execute("INSERT INTO teachers (teacher_id, name, born, died) VALUES (?, ?, ?, ?)",
                     (QUIMBY, "Phineas Quimby", 1802, 1866))
    H.f24().add_teacher(c.db, TID)
    return c


LINK_FORMS = [
    ("https://commons.wikimedia.org/wiki/File:Phineas_Quimby_(example).jpg",
     "commons", "File:Phineas Quimby (example).jpg"),
    ("https://commons.wikimedia.org/wiki/File:Phineas_Quimby_%28example%29.jpg",
     "commons", "File:Phineas Quimby (example).jpg"),
    ("https://upload.wikimedia.org/wikipedia/commons/a/ab/Phineas_Quimby_1860.jpg",
     "commons", "File:Phineas Quimby 1860.jpg"),
    ("https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Phineas_Quimby_1860.jpg/"
     "800px-Phineas_Quimby_1860.jpg", "commons", "File:Phineas Quimby 1860.jpg"),
    ("https://www.loc.gov/item/2004672143/", "loc", "2004672143"),
    ("https://loc.gov/pictures/item/2004672143/", "loc", "2004672143"),
    ("https://www.loc.gov/resource/cph.3c12345/", "loc", "cph.3c12345"),
    ("https://wellcomecollection.org/works/a2b3c4d5", "wellcome", "a2b3c4d5"),
    ("https://api.wellcomecollection.org/catalogue/v2/works/a2b3c4d5", "wellcome", "a2b3c4d5"),
]


@pytest.mark.parametrize(("link", "source", "source_id"), LINK_FORMS)
def test_f45_a_try_link_in_each_src04_form_is_read_without_fetching_and_queued(
        ctx, tmp_path, monkeypatch, link, source, source_id):
    links = H.install_sources(monkeypatch, tmp_path / "sources", ["commons", "loc", "wellcome"])
    the_item = H.item(41, "try_link", QUIMBY, None, link=link)

    result = apply(ctx, the_item)

    assert result.outcome == "queued"
    assert ctx.transport.seen == [], "the page is never fetched"
    assert links.calls == [], "nothing is fetched while the item is applied"
    row = H.request_row(ctx.db, the_item["id"])
    assert row["status"] == "queued" and row["link"] == link and row["kind"] == "try_link"
    jobs = H.request_jobs(ctx.db, the_item["id"])
    assert len(jobs) == 1 and jobs[0]["priority"] > 0, "a priority job, ahead of teachers"

    from portraits.pipeline.requests import handle_request

    handle_request(ctx, the_item["id"])

    assert links.calls == [(source, source_id)], "fetched by its id from its own source"
    assert ctx.transport.seen == []
    check_refused(ctx, the_item, "no_candidates")  # the fake finds nothing for that id


@pytest.mark.parametrize("link", [
    "https://example.org/Phineas_Quimby.jpg",
    "https://en.wikipedia.org/wiki/File:Phineas_Quimby.jpg",
    "https://commons.wikimedia.org/wiki/Category:Phineas_Quimby",
    "https://www.loc.gov/search/?q=quimby",
    "https://wellcomecollection.org/search/works?query=quimby",
])
def test_f45_a_link_outside_src04s_forms_is_refused_bad_link_at_once(ctx, tmp_path, monkeypatch,
                                                                      link):
    links = H.install_sources(monkeypatch, tmp_path / "sources", ["commons", "loc", "wellcome"])
    the_item = H.item(42, "try_link", QUIMBY, None, link=link)
    before = H.state(ctx.db)

    result = apply(ctx, the_item)

    assert result.outcome == "refused"
    assert H.request_jobs(ctx.db, the_item["id"]) == []
    assert H.state(ctx.db) == before, "nothing queued, nothing changed"
    assert ctx.transport.seen == [] and links.calls == []
    check_refused(ctx, the_item, "bad_link")


def test_f45_a_link_to_a_source_that_isnt_registered_is_refused_no_candidates(ctx, tmp_path,
                                                                             monkeypatch):
    links = H.install_sources(monkeypatch, tmp_path / "sources", ["commons", "loc"])
    links.found[("wellcome", "a2b3c4d5")] = object()  # never asked: Wellcome is parked
    the_item = H.item(43, "try_link", QUIMBY, None,
                      link="https://wellcomecollection.org/works/a2b3c4d5")

    H.settle(ctx, the_item)

    assert links.calls == []
    assert ctx.transport.seen == []
    check_refused(ctx, the_item, "no_candidates")


NOTE_CASES = [
    ("Crop closer, the face is too small.", "crop_note"),
    ("zoom in on the face", "crop_note"),
    ("Make the white line thicker.", "outline_note"),
    ("make the white line thinner", "outline_note"),
]


@pytest.mark.parametrize(("note", "code"), NOTE_CASES)
def test_f45_a_try_again_whose_note_is_crop_or_outline_is_refused_with_that_code(ctx, note,
                                                                                code):
    pid = H.publish(ctx)
    before, files = H.state(ctx.db), H.store_files(ctx)
    the_item = H.item(44, "try_again", TID, pid, note=note)

    H.settle(ctx, the_item)

    assert ctx.models.notes == [note], "the note's kind is judged by the note-kind step"
    check_refused(ctx, the_item, code)
    after = H.state(ctx.db)
    for table in ("portraits", "files", "photographs", "candidates", "portrait_events"):
        assert after[table] == before[table], f"{table}: no draft is made"
    assert H.store_files(ctx) == files


# --- F-23's stub world, for drafting ----------------------------------------------------------


def one_photo_teacher(drafts, **copy):
    W = H.f23()
    return W.TeacherSpec(
        TID, "Charles Fillmore", 1854, 1948, wikidata_qid="Q9900002301",
        photos=[W.PhotoSpec("f45-cf", [W.CopySpec("f45-cf", date="1900", drafts=drafts,
                                                  **copy)])],
    )


def link_teacher(*copies):
    W = H.f23()
    return W.TeacherSpec(QUIMBY, "Phineas Quimby", 1802, 1866, wikidata_qid="Q9900004501",
                         photos=[W.PhotoSpec(c.key, [c]) for c in copies])


def build(tmp_path, monkeypatch, teachers):
    W = H.f23()
    world = W.build(tmp_path, monkeypatch, teachers)
    world.ctx.models = H.NoteModels(world.models)
    H.install_sources(monkeypatch, tmp_path / "f45_sources", ["commons", "loc", "wellcome"])
    return world


def first_portrait(world):
    from portraits.delivery.package import make_packages
    from portraits.pipeline.teacher import process_teacher

    result = process_teacher(world.ctx, TID, run_id=H.f23().RUN_ID)
    assert len(result.published) == 1, result
    make_packages(world.ctx)
    return result.published[0]


def remake_drafts():
    W = H.f23()
    return ["pass", W.draft_answer(note_criterion=True)]


def draft_notes(world):
    return [r.note for r in world.models.requests if r.step == "draft_check"]


def test_f45_a_restoration_note_on_a_waiting_portrait_is_drafted_and_replaces_it(
        tmp_path, monkeypatch):
    world = build(tmp_path, monkeypatch, [one_photo_teacher(remake_drafts())])
    ctx = world.ctx
    old = first_portrait(world)
    note = "The line cuts off the left ear."
    the_item = H.item(51, "try_again", TID, old, note=note)

    assert H.settle(ctx, the_item).outcome == "queued"

    assert ctx.models.notes == [note]
    assert note in draft_notes(world), "the restoration note is passed on to the draft"
    new = check_done(ctx, the_item)
    assert new != old
    n, o = H.portrait(ctx.db, new), H.portrait(ctx.db, old)
    assert n["status"] == "waiting" and n["replaces_waiting"] == old and n["replaces"] is None
    assert n["attempt"] > o["attempt"]
    assert o["status"] == "replaced" and o["replaced_by"] == new
    assert H.store_files(ctx), "the replaced portrait keeps its files"
    assert any(k.startswith(f"{TID}/{old}/") for k in H.store_files(ctx))


def test_f45_a_try_again_on_an_approved_portrait_is_offered_with_replaces_until_approved(
        tmp_path, monkeypatch):
    world = build(tmp_path, monkeypatch, [one_photo_teacher(remake_drafts())])
    ctx = world.ctx
    old = first_portrait(world)
    assert apply(ctx, H.approve_item(52, old)).outcome == "applied"
    assert apply(ctx, H.item(53, "set_main", TID, old)).outcome == "applied"
    the_item = H.item(54, "try_again", TID, old, note="the line cuts off the left ear")

    H.settle(ctx, the_item)

    new = check_done(ctx, the_item)
    n = H.portrait(ctx.db, new)
    assert n["status"] == "waiting" and n["replaces"] == old and n["replaces_waiting"] is None
    assert H.status(ctx.db, old) == "approved", "the approved one stays"
    assert H.mains(ctx.db) == [old], "and so does main"

    assert apply(ctx, H.approve_item(55, new)).outcome == "applied"  # the swap
    assert H.status(ctx.db, old) == "replaced"
    assert H.portrait(ctx.db, old)["replaced_by"] == new
    assert H.mains(ctx.db) == [new]


def test_f45_another_original_turns_the_portrait_down_and_queues_the_teacher(tmp_path,
                                                                            monkeypatch):
    W = H.f23()
    teacher = W.TeacherSpec(TID, "Charles Fillmore", 1854, 1948, wikidata_qid="Q9900002301",
                            photos=[W.PhotoSpec("f45-a", [W.CopySpec("f45-a", date="1900")])])
    world = build(tmp_path, monkeypatch, [teacher])
    ctx = world.ctx
    pid = first_portrait(world)
    photo = H.photograph_of(ctx.db, pid)
    the_item = H.item(56, "another_original", TID, pid, note="Too damaged.")

    result = apply(ctx, the_item)
    assert result.outcome in ("queued", "applied")
    for _job in H.request_jobs(ctx.db, the_item["id"]):
        from portraits.pipeline.requests import handle_request

        handle_request(ctx, the_item["id"])

    assert H.status(ctx.db, pid) == "turned_down"
    assert H.mains(ctx.db) == []
    assert any("other" in (e["detail"] or "") for e in H.library_events(ctx.db, pid))
    aside = ctx.db.execute("SELECT set_aside_reason FROM photographs WHERE photograph_id = ?",
                           (photo,)).fetchone()[0]
    assert aside, "its photograph is set aside"
    queued = [j for j in H.queued_jobs(ctx.db) if j["kind"] in ("teacher", "request")]
    teacher_queued = any(TID in str(j["params"]) or the_item["id"] in str(j["params"])
                         for j in queued)
    row = H.request_row(ctx.db, the_item["id"])
    # the teacher waits in the queue for the next photograph, or was already worked: then the
    # request has ended (its only photograph is set aside, so nothing is left to draft)
    assert teacher_queued or row["status"] in ("done", "refused"), (queued, row)
    if row["status"] == "refused":
        assert row["refused_reason"] in NINE


def test_f45_a_request_on_a_turned_down_or_replaced_portrait_or_unknown_teacher_is_a_conflict(
        ctx):
    down, old = H.publish(ctx), H.publish(ctx)
    assert apply(ctx, H.item(61, "turn_down", TID, down, reason="quality")).outcome == "applied"
    assert apply(ctx, H.approve_item(62, old)).outcome == "applied"
    new = H.publish(ctx, candidate_id=H.candidate_of(ctx.db, old), replaces=old)
    assert apply(ctx, H.approve_item(63, new)).outcome == "applied"
    cases = [
        H.item(64, "try_again", TID, down, note="the line cuts off the left ear"),
        H.item(65, "another_original", TID, old),
        H.item(66, "try_again", "nobody-here", "nobody-here-1", note="again"),
        H.item(67, "try_link", "nobody-here", None,
               link="https://www.loc.gov/item/2004672143/"),
    ]
    for the_item in cases:
        before, files = H.state(ctx.db), H.store_files(ctx)

        result = apply(ctx, the_item)

        assert result.outcome == "conflict", the_item
        assert H.state(ctx.db) == before, the_item
        assert H.store_files(ctx) == files
        row = H.request_row(ctx.db, the_item["id"])
        assert row["status"] == "conflict"
        answer = H.answer_file(ctx, the_item["id"])
        assert answer["outcome"] == "conflict" and answer["item_kind"] == the_item["kind"]
    assert ctx.models.notes == [] and ctx.transport.seen == []


# --- try_link through to the end: done, and each refusal --------------------------------------


def link_world(tmp_path, monkeypatch, copy):
    world = build(tmp_path, monkeypatch, [link_teacher(copy)])
    return world, world.ctx


def test_f45_a_try_link_to_a_good_copy_ends_done_with_a_new_portrait(tmp_path, monkeypatch):
    W = H.f23()
    world, ctx = link_world(tmp_path, monkeypatch, W.CopySpec("pq-good", date="1860"))
    H.LINKS.found[("loc", world.copies["pq-good"].source_id)] = H.linked_candidate(world,
                                                                                    "pq-good")
    the_item = H.item(71, "try_link", QUIMBY, None, link=H.link_to(world, "pq-good"))

    H.settle(ctx, the_item)

    new = check_done(ctx, the_item)
    assert H.portrait(ctx.db, new)["teacher_id"] == QUIMBY
    assert H.record_json(ctx, QUIMBY, new)["source"]["matched_by"] == "owner_link"


REFUSAL_CASES = [
    ("licence_refused", {}, {"verdict": "refused", "verdict_reason": "in copyright",
                             "licence": None, "licence_kind": None, "licence_tier": None,
                             "licence_url": None, "credit": None}),
    ("licence_held", {}, {"verdict": "held", "verdict_reason": "a CC BY-SA 1.0 dual licence",
                          "licence_tier": None}),
    ("precheck_failed", {"precheck": {"verdict": "fail", "one_person": False,
                                      "reasons": ["two people"]}}, {}),
    ("draft_failed", {"drafts": [("likeness",), ("likeness",)]}, {}),
    ("cap_reached", {"drafts": ["cap"]}, {}),
]


@pytest.mark.parametrize(("code", "copy", "changes"), REFUSAL_CASES)
def test_f45_a_try_link_ends_refused_with_its_code(tmp_path, monkeypatch, code, copy, changes):
    from portraits.models.ledger import CapReached

    W = H.f23()
    if copy.get("drafts") == ["cap"]:
        copy = {"drafts": [CapReached("teacher_run", "F-45 fixture: the teacher's cap")]}
    world, ctx = link_world(tmp_path, monkeypatch, W.CopySpec("pq-bad", date="1860", **copy))
    H.LINKS.found[("loc", world.copies["pq-bad"].source_id)] = H.linked_candidate(
        world, "pq-bad", **changes)
    the_item = H.item(72, "try_link", QUIMBY, None, link=H.link_to(world, "pq-bad"))

    H.settle(ctx, the_item)

    check_refused(ctx, the_item, code)
    assert ctx.db.execute("SELECT COUNT(*) FROM portraits WHERE status IN ('waiting', "
                          "'approved')").fetchone()[0] == 0, "nothing is published"


def test_f45_every_refusal_code_has_a_fixture():
    """The nine codes (the answer contract's enum) each have a fixture in this file."""
    import json
    from importlib.resources import files

    schema = json.loads(files("portraits.contracts").joinpath(
        "portraits-package.schema.json").read_text())
    reason = schema["$defs"]["answer"]["properties"]["refused_reason"]["oneOf"][0]["enum"]
    assert set(reason) == NINE
    covered = {"bad_link", "no_candidates"} | {code for _, code in NOTE_CASES} | {
        code for code, _, _ in REFUSAL_CASES}
    assert covered == NINE
