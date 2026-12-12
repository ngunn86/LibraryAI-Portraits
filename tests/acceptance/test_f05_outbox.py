"""F-05 acceptance tests: the library stand-in's outbox on loopback, and what the tool imports
(OUT-10, OUT-16, AC-03).

Shapes fixed here (from the card, and where the card is silent, the plainest choice; the intake's
shapes are in `test_f05_intake.py`):

- `LibraryStandin(key, intake_dir, *, port=0)`; `start()` serves the outbox on `127.0.0.1`, on
  `port` (0: a free port the system gives); `url` is then `http://127.0.0.1:<port>`, the base the
  tool's `library.api_base` would be set to. `stop()` stops serving; calling it again is harmless.
- `GET <url>/api/v2/portraits/outbox?after=<cursor>&limit=<n>` answers by "nexus portraits outbox
  1" (`brain/contracts/portraits-outbox.schema.json`):
  - 200 `{contract, items, next_cursor, more}`: the items after `after` (from the oldest without
    it), oldest first, at most `limit` (default 100); `next_cursor` is the last item's cursor, or
    the `after` sent when the page is empty (`""` when none was sent); `more` is true when more
    items wait;
  - 401 `{"kind": "key_off", "message"}` without `Authorization: Bearer <key>` (no header, another
    key, or another scheme), with no items;
  - 410 `{"kind": "cursor_too_old", "message"}` for an `after` in `standin.too_old` (a set of
    cursors the test fills: "on demand");
  - 400 `{"kind": "invalid", "message", "field": "limit"}` for a limit outside 1..500.
  Every error body passes the contract's `error` shape.
- `add_decision(kind, teacher_id, portrait_id, *, item_id=None, **fields) -> dict` adds one
  decision (`approve`, `turn_down`, `set_main`, `correct`); `add_request(...)`, same signature,
  one request (`try_again`, `another_original`, `try_link`). `fields` are the kind's own
  (`package`, `reason`, `field`, `value`, `note`, `link`, and optionally `at`, `by`). Each returns
  the item exactly as the outbox serves it: `id` (`item_id` when given, else one the stand-in
  makes), a `cursor` the stand-in makes so that items sort in the order they were added, `at`,
  `kind`, `teacher_id`, `portrait_id`, `by` and the fields. A kind of the other group, or an
  `item_id` already used, raises `ValueError` and adds nothing. Items can be added before or
  after `start()`.
- `tools/library_standin.py` imports nothing from `portraits` except `portraits.delivery.contract`
  (loading it brings in only `portraits`, `portraits.contracts`, `portraits.delivery` and
  `portraits.delivery.contract`), and importing it starts nothing.
- Run as `python tools/library_standin.py --outgoing <dir> [--port N] --key <key>`; `--help`
  names those three options and exits 0.
"""

from __future__ import annotations

import ast
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f05" / "f05_helpers.py"
if "f05_helpers" not in sys.modules:
    _spec = importlib.util.spec_from_file_location("f05_helpers", _HELPERS)
    sys.modules["f05_helpers"] = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(sys.modules["f05_helpers"])
H = sys.modules["f05_helpers"]

TID = H.TID
EMMA = "emma-curtis-hopkins"


@pytest.fixture
def standin(tmp_path):
    s = H.load_tool().LibraryStandin(H.standin_key(), tmp_path / "standin-intake")
    s.start()
    try:
        yield s
    finally:
        s.stop()


def _one_of_each(s) -> list[dict]:
    """One decision and one request of each kind, in the contract sample's spirit."""
    return [
        s.add_decision("approve", TID, f"{TID}-1", package=f"{TID}-1-v1"),
        s.add_decision("turn_down", TID, f"{TID}-3", reason="not_this_teacher",
                       note="This is his brother."),
        s.add_decision("set_main", TID, f"{TID}-1"),
        s.add_decision("correct", TID, f"{TID}-2", field="approx_date", value=1920),
        s.add_request("try_again", TID, f"{TID}-2", note="The line cuts off the left ear."),
        s.add_request("another_original", EMMA, f"{EMMA}-2",
                      note="Too damaged; find another photograph."),
        s.add_request("try_link", "phineas-quimby", None,
                      link="https://commons.wikimedia.org/wiki/File:Phineas_Quimby_(example).jpg"),
    ]


def _error(response: httpx.Response, status: int, kind: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    assert H.check("error", body) == [], body
    assert body["kind"] == kind
    assert "items" not in body
    return body


# ---- the main example: one decision and one request of each kind -------------------------------


@pytest.mark.loopback
def test_f05_the_outbox_serves_one_decision_and_one_request_of_each_kind(standin):
    assert standin.url.startswith("http://127.0.0.1:")
    assert int(standin.url.rsplit(":", 1)[1]) > 0

    added = _one_of_each(standin)
    assert [i["kind"] for i in added] == [
        "approve", "turn_down", "set_main", "correct", "try_again", "another_original",
        "try_link"]
    for item in added:
        assert H.check("outbox", H.page_of(item)) == [], item
    assert len({i["id"] for i in added}) == len(added)

    response = H.get_outbox(standin)
    assert response.status_code == 200
    page = response.json()
    assert H.check("outbox", page) == [], page
    assert page["items"] == added
    assert page["next_cursor"] == added[-1]["cursor"]
    assert page["more"] is False

    # a kind of the other group, or an id already used, adds nothing
    with pytest.raises(ValueError):
        standin.add_decision("try_again", TID, f"{TID}-2", note="Again.")
    with pytest.raises(ValueError):
        standin.add_request("approve", TID, f"{TID}-1", package=f"{TID}-1-v1")
    with pytest.raises(ValueError):
        standin.add_request("try_again", TID, f"{TID}-2", note="Again.",
                            item_id=added[0]["id"])
    assert H.get_outbox(standin).json()["items"] == added

    # a library-made id can be given, as the contract sample's
    given = standin.add_request("try_again", EMMA, f"{EMMA}-1",
                                note="Crop closer, the face is too small.",
                                item_id="lib-out-000188")
    assert given["id"] == "lib-out-000188"
    assert H.get_outbox(standin, after=added[-1]["cursor"]).json()["items"] == [given]


# ---- check 5 ----------------------------------------------------------------------------------


@pytest.mark.loopback
def test_f05_the_outbox_pages_its_items_oldest_first_with_next_cursor_and_more_by_the_outbox_contract_and_answers_401_without_the_key(standin):  # noqa: E501
    added = _one_of_each(standin)
    cursors = [i["cursor"] for i in added]
    assert cursors == sorted(cursors), "items added later sort later"

    seen, after, pages = [], None, []
    while True:
        response = H.get_outbox(standin, after=after, limit=3)
        assert response.status_code == 200
        page = response.json()
        assert H.check("outbox", page) == [], page
        pages.append(page)
        seen += page["items"]
        after = page["next_cursor"]
        if not page["more"]:
            break
        assert len(pages) < 10, "the pages never end"
    assert [len(p["items"]) for p in pages] == [3, 3, 1]
    assert [p["more"] for p in pages] == [True, True, False]
    assert [p["next_cursor"] for p in pages] == [cursors[2], cursors[5], cursors[6]]
    assert seen == added

    # after the last cursor: an empty page that keeps the cursor
    empty = H.get_outbox(standin, after=cursors[-1]).json()
    assert H.check("outbox", empty) == []
    assert empty["items"] == [] and empty["more"] is False
    assert empty["next_cursor"] == cursors[-1]
    # from the middle; and without after, from the oldest
    assert H.get_outbox(standin, after=cursors[3]).json()["items"] == added[4:]
    assert H.get_outbox(standin).json()["items"] == added

    # 401 without the key: no header, another key, another scheme
    _error(H.get_outbox(standin, key=None), 401, "key_off")
    _error(H.get_outbox(standin, key="-".join(["f05", "other", "key"])), 401, "key_off")
    _error(H.get_outbox(standin, key=None,
                       headers={"Authorization": f"Token {H.standin_key()}"}), 401, "key_off")

    # 410 on demand, for that cursor only
    standin.too_old.add(cursors[1])
    _error(H.get_outbox(standin, after=cursors[1]), 410, "cursor_too_old")
    assert H.get_outbox(standin).json()["items"] == added

    # a limit outside 1..500
    for bad in (0, 501):
        body = _error(H.get_outbox(standin, limit=bad), 400, "invalid")
        assert body.get("field") == "limit"

    # stopped: nobody answers; stopping again is harmless
    standin.stop()
    with pytest.raises(httpx.TransportError):
        H.get_outbox(standin)
    standin.stop()


# ---- check 6 ----------------------------------------------------------------------------------


def _child_env() -> dict[str, str]:
    import portraits

    env = {k: v for k, v in os.environ.items()
           if k.upper() not in {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
                                "FTP_PROXY"}}
    env["PYTHONPATH"] = str(Path(portraits.__file__).resolve().parents[1])
    return env


def test_f05_tools_library_standin_imports_nothing_from_src_portraits_except_the_contract_validator():  # noqa: E501
    assert H.TOOL.is_file(), "tools/library_standin.py is missing"
    tree = ast.parse(H.TOOL.read_text(encoding="utf-8"))
    named = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            named += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                named.append("." * node.level + (node.module or ""))
            elif node.module == "portraits.delivery":
                named += [f"portraits.delivery.{a.name}" for a in node.names]
            elif node.module == "portraits":
                named += [f"portraits.{a.name}" for a in node.names]
            else:
                named.append(node.module or "")
    from_portraits = {n for n in named if n == "portraits" or n.startswith(("portraits.", "."))}
    assert from_portraits <= {"portraits.delivery.contract"}, from_portraits

    # what loading it really brings in, in a fresh interpreter
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('library_standin', sys.argv[1])\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "sys.modules['library_standin'] = module\n"
        "spec.loader.exec_module(module)\n"
        "print('\\n'.join(sorted(m for m in sys.modules\n"
        "                        if m == 'portraits' or m.startswith('portraits.'))))\n"
    )
    done = subprocess.run([sys.executable, "-c", code, str(H.TOOL)], capture_output=True,
                          text=True, timeout=120, env=_child_env(), cwd=str(H.REPO))
    assert done.returncode == 0, done.stderr
    loaded = set(done.stdout.split())
    assert loaded <= {"portraits", "portraits.contracts", "portraits.delivery",
                      "portraits.delivery.contract"}, loaded


def test_f05_the_standin_runs_as_a_script_with_outgoing_port_and_key():
    done = subprocess.run([sys.executable, str(H.TOOL), "--help"], capture_output=True,
                          text=True, timeout=120, env=_child_env(), cwd=str(H.REPO))
    assert done.returncode == 0, done.stderr
    for option in ("--outgoing", "--port", "--key"):
        assert option in done.stdout
